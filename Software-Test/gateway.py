"""EE4552 - Gateway receiver on PC. --demo / --demo-failover is simulated, --port reads Zigbee coordinator UART."""
import argparse
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "wsn.db"
LOG_DIR = ROOT / "logs"


def init_db(db):
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""
        CREATE TABLE IF NOT EXISTS packets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            received_at TEXT NOT NULL,
            run_id TEXT NOT NULL,
            node_id TEXT NOT NULL,
            boot_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            temp_c REAL NOT NULL,
            node_uptime_ms INTEGER,
            route_hops INTEGER,
            relay_id TEXT,
            rssi INTEGER,
            rtt_ms REAL,
            demo INTEGER NOT NULL,
            UNIQUE (run_id, node_id, boot_id, seq)
        )
    """)
    db.commit()


def validate(obj):
    if not isinstance(obj, dict):
        raise ValueError("Goi tin phai la JSON object")
    node = obj.get("node_id")
    seq = obj.get("seq")
    temp = obj.get("temp_c")
    if node not in ("N1", "N2", "N3", "N4"):
        raise ValueError("node_id phai thuoc N1..N4")
    if type(seq) is not int or seq < 0:
        raise ValueError("seq phai la so nguyen khong am")
    if type(temp) not in (float, int) or not math.isfinite(temp) or not (-40 <= temp <= 125):
        raise ValueError("temp_c khong hop le")

    uptime = obj.get("node_uptime_ms")
    if uptime is not None and (type(uptime) is not int or uptime < 0):
        raise ValueError("node_uptime_ms khong hop le")

    hops = obj.get("route_hops")
    if hops is not None and (type(hops) is not int or hops < 1):
        raise ValueError("route_hops khong hop le")

    relay_id = obj.get("relay_id")
    if relay_id is not None and not isinstance(relay_id, str):
        raise ValueError("relay_id phai la chuoi hoac null")

    rssi = obj.get("rssi")
    if rssi is not None and (type(rssi) not in (int, float) or not (-120 <= rssi <= 0)):
        raise ValueError("rssi khong hop le")

    rtt_ms = obj.get("rtt_ms")
    if rtt_ms is not None and (type(rtt_ms) not in (int, float) or rtt_ms < 0):
        raise ValueError("rtt_ms khong hop le")

    return (
        node,
        str(obj.get("boot_id", "UNKNOWN")),
        seq,
        float(temp),
        uptime,
        hops,
        relay_id,
        int(rssi) if rssi is not None else None,
        float(rtt_ms) if rtt_ms is not None else None,
    )


def process_line(db, line, run_id, demo, received_at=None):
    line = line.strip()
    if not line:
        return
    stamp = received_at or datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    LOG_DIR.mkdir(exist_ok=True)
    # Luu toan bo log tho de phuc vu doi chieu va tinh toan
    with (LOG_DIR / f"{run_id}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"received_at": stamp, "demo": demo, "raw": line}, ensure_ascii=False) + "\n")
    try:
        node, boot, seq, temp, uptime, hops, relay_id, rssi, rtt_ms = validate(json.loads(line))
        cur = db.execute("""
            INSERT OR IGNORE INTO packets
            (received_at, run_id, node_id, boot_id, seq, temp_c, node_uptime_ms, route_hops, relay_id, rssi, rtt_ms, demo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (stamp, run_id, node, boot, seq, temp, uptime, hops, relay_id, rssi, rtt_ms, int(demo)))
        db.commit()
        route_info = f"hops={hops}, via={relay_id}" if hops else "hops=?"
        print(f"{'OK' if cur.rowcount else 'TRUNG'} {node} | seq={seq} | T={temp:.2f}C | {route_info} | rtt={rtt_ms}ms")
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"BO QUA: {exc}")


def create_demo(db, run_id, simulate_failover=False):
    # Gia lap 20 chu ky (moi chu ky 10s) de test PDR, 2-hop va mat Relay N2 (T6)
    start = datetime.now(timezone.utc) - timedelta(seconds=200)
    for i in range(1, 21):
        t = (start + timedelta(seconds=i * 10)).isoformat(timespec="milliseconds")
        for n in range(1, 5):
            node = f"N{n}"
            # Kich ban mat Relay N2 tu goi thu 11 den 20
            if simulate_failover and i >= 11 and node == "N2":
                continue  # N2 mat nguon, ngung gui

            # Gia lap mat 1 goi ngau nhien o N1 (seq=7) de test tinh PDR
            if node == "N1" and i == 7:
                continue

            if node == "N1":
                if simulate_failover and i >= 12:
                    # N1 mat 1 nhip (i=11) de phat hien loi va chuyen sang relay du phong N4
                    relay = "N4"
                    hops = 2
                    rtt = 48.5
                elif simulate_failover and i == 11:
                    continue  # Dang tim duong moi khi N2 vua tat
                else:
                    relay = "N2"
                    hops = 2
                    rtt = 41.2
            else:
                relay = "GW"
                hops = 1
                rtt = 18.5

            msg = {
                "node_id": node,
                "boot_id": "DEMO_B01",
                "seq": i,
                "temp_c": round(25.5 + n * 0.6 + 0.1 * i, 2),
                "node_uptime_ms": i * 10000,
                "route_hops": hops,
                "relay_id": relay,
                "rssi": -65 - hops * 7 - n,
                "rtt_ms": None if i == 1 else rtt,
            }
            process_line(db, json.dumps(msg), run_id, True, t)
    print(f"Da tao du lieu DEMO (failover={simulate_failover}), run_id={run_id}.")


def main():
    parser = argparse.ArgumentParser(description="Receive Zigbee temperature packets via USB serial")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Tao du lieu gia lap binh thuong")
    source.add_argument("--demo-failover", action="store_true", help="Gia lap kich ban T6 mat Relay N2 -> reroute N4")
    source.add_argument("--port", help="Cong Serial, vi du COM5")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--run-id", help="Ma lan thu nghiem (VD: T2_1HOP, T3_2HOP, T6_FAILOVER)")
    args = parser.parse_args()

    if args.demo_failover:
        prefix = "DEMO_T6_FAILOVER"
    elif args.demo:
        prefix = "DEMO"
    else:
        prefix = "RUN"

    run_id = args.run_id or f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    if not all(ch.isalnum() or ch in "_-" for ch in run_id):
        parser.error("--run-id chi duoc dung chu, so, dau _ va -")

    with sqlite3.connect(DB_PATH) as db:
        init_db(db)
        if args.demo or args.demo_failover:
            create_demo(db, run_id, simulate_failover=args.demo_failover)
            return
        try:
            import serial
            print(f"Dang doc {args.port}, baud={args.baud}, run_id={run_id}. Ctrl+C de dung.")
            with serial.Serial(args.port, args.baud, timeout=1) as ser:
                while True:
                    data = ser.readline()
                    if data:
                        process_line(db, data.decode("utf-8", errors="replace"), run_id, False)
        except KeyboardInterrupt:
            print("Da dung nhan du lieu.")
        except Exception as exc:
            print(f"LOI SERIAL: {exc}. Kiem tra COM, USB va dam bao Serial Monitor da dong.")


if __name__ == "__main__":
    main()