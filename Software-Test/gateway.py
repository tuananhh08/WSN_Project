"""EE4552 - PC Gateway receiver for ESP32-C6 Zigbee Coordinator (JSON v1 over USB Serial)."""
import argparse
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "wsn.db"
LOG_DIR = ROOT / "logs"

PROTOCOL_VERSION = 1
NODE_IDS = (1, 2, 3, 4)
NODE_LABELS = {1: "N1", 2: "N2", 3: "N3", 4: "N4"}
NODE_ROLES = {
    1: "Router",
    2: "Router",
    3: "End Device",
    4: "End Device",
}
OFFLINE_TIMEOUT_S = 40.0

UINT16_MAX = 0xFFFF
UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF
MAX_SAFE_TIMESTAMP_MS = 9007199254740991


def _u32_newer(a: int, b: int) -> bool:
    """RFC1982-style uint32 comparison matching Firmware network_manager.c."""
    distance = (a - b) & UINT32_MAX
    return distance != 0 and distance < 0x80000000


def _parse_iso_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _loads_no_duplicate_keys(raw: str):
    def hook(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError(f"JSON chua key trung lap: {k}")
            obj[k] = v
        return obj

    return json.loads(raw, object_pairs_hook=hook)


def init_db(db: sqlite3.Connection):
    db.execute("PRAGMA journal_mode=WAL")

    # Migrate legacy v0 table cleanly if an older wsn.db exists on disk
    cols = {row[1] for row in db.execute("PRAGMA table_info(packets)").fetchall()}
    if cols and "seq_num" not in cols:
        db.execute("DROP TABLE IF EXISTS packets_legacy_v0")
        db.execute("ALTER TABLE packets RENAME TO packets_legacy_v0")

    db.execute("""
        CREATE TABLE IF NOT EXISTS packets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            received_at TEXT NOT NULL,
            run_id TEXT NOT NULL,
            v INTEGER NOT NULL,
            node_id INTEGER NOT NULL,
            boot_id INTEGER NOT NULL,
            seq_num INTEGER NOT NULL,
            timestamp_ms INTEGER NOT NULL,
            temperature REAL,
            status TEXT NOT NULL,
            hop_count INTEGER,
            source_id INTEGER NOT NULL,
            destination_id INTEGER NOT NULL,
            online INTEGER NOT NULL,
            source_addr INTEGER,
            received_ms INTEGER,
            rssi INTEGER,
            lqi INTEGER,
            rx_unique INTEGER,
            rx_duplicate INTEGER,
            rx_stale INTEGER,
            demo INTEGER NOT NULL,
            UNIQUE (run_id, node_id, boot_id, seq_num)
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS status_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            received_at TEXT NOT NULL,
            run_id TEXT NOT NULL,
            node_id INTEGER NOT NULL,
            online INTEGER NOT NULL,
            received_ms INTEGER,
            source TEXT NOT NULL,
            demo INTEGER NOT NULL
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS node_states (
            run_id TEXT NOT NULL,
            node_id INTEGER NOT NULL,
            online INTEGER NOT NULL,
            last_seen_at TEXT,
            updated_at TEXT NOT NULL,
            boot_id INTEGER,
            last_seq_num INTEGER,
            last_timestamp_ms INTEGER,
            temperature REAL,
            sensor_status TEXT,
            source_addr INTEGER,
            received_ms INTEGER,
            rx_unique INTEGER,
            rx_duplicate INTEGER,
            rx_stale INTEGER,
            offline_reason TEXT,
            demo INTEGER NOT NULL,
            PRIMARY KEY (run_id, node_id)
        )
    """)
    db.commit()


def _is_int(value) -> bool:
    """Strict integer check excluding bool (since isinstance(True, int) is True)."""
    return type(value) is int


def validate(obj) -> dict:
    """Validate Firmware JSON v1 Serial record (type='data' or type='status')."""
    if not isinstance(obj, dict):
        raise ValueError("Goi tin phai la JSON object")

    rec_type = obj.get("type")
    if rec_type not in ("data", "status"):
        raise ValueError("Truong type phai la 'data' hoac 'status'")

    node_id = obj.get("node_id")
    if not _is_int(node_id) or not (1 <= node_id <= 4):
        raise ValueError("node_id phai la so nguyen 1..4")

    if rec_type == "status":
        online = obj.get("online")
        if type(online) is not bool:
            raise ValueError("online trong ban tin status phai la boolean")
        received_ms = obj.get("received_ms")
        if not _is_int(received_ms) or not (0 <= received_ms <= UINT64_MAX):
            raise ValueError("received_ms trong ban tin status khong hop le")
        return {
            "type": "status",
            "node_id": node_id,
            "online": online,
            "received_ms": received_ms,
        }

    # rec_type == "data"
    v = obj.get("v")
    if not _is_int(v) or v != PROTOCOL_VERSION:
        raise ValueError(f"Phien ban giao thuc v phai bang {PROTOCOL_VERSION}")

    boot_id = obj.get("boot_id")
    if not _is_int(boot_id) or not (1 <= boot_id <= UINT32_MAX):
        raise ValueError("boot_id phai la uint32 khac 0")

    seq_num = obj.get("seq_num")
    if not _is_int(seq_num) or not (0 <= seq_num <= UINT32_MAX):
        raise ValueError("seq_num phai la uint32 (>= 0)")

    timestamp_ms = obj.get("timestamp")
    if not _is_int(timestamp_ms) or not (0 <= timestamp_ms <= MAX_SAFE_TIMESTAMP_MS):
        raise ValueError("timestamp khong hop le")

    status = obj.get("status")
    if status not in ("ok", "sensor_error"):
        raise ValueError("status phai la 'ok' hoac 'sensor_error'")

    if "temperature" not in obj:
        raise ValueError("Thieu truong temperature")
    raw_temp = obj["temperature"]
    if status == "ok":
        if type(raw_temp) not in (int, float) or not math.isfinite(raw_temp) or not (-40.0 <= float(raw_temp) <= 125.0):
            raise ValueError("temperature khi status='ok' phai nam trong [-40, 125]")
        temperature = float(raw_temp)
    else:
        if raw_temp is not None:
            raise ValueError("temperature khi status='sensor_error' phai la null")
        temperature = None

    source_id = obj.get("source_id", node_id)
    if not _is_int(source_id) or source_id != node_id:
        raise ValueError("source_id phai bang node_id")

    destination_id = obj.get("destination_id", 0)
    if not _is_int(destination_id) or destination_id != 0:
        raise ValueError("destination_id phai bang 0")

    hop_count = obj.get("hop_count", None)
    if hop_count is not None and (not _is_int(hop_count) or hop_count < 1):
        raise ValueError("hop_count phai la null hoac so nguyen >= 1")

    online = obj.get("online", True)
    if type(online) is not bool or not online:
        raise ValueError("online trong ban tin data phai la true")

    source_addr = obj.get("source_addr", None)
    if source_addr is not None and (not _is_int(source_addr) or not (0 <= source_addr <= UINT16_MAX)):
        raise ValueError("source_addr khong hop le")

    received_ms = obj.get("received_ms", None)
    if received_ms is not None and (not _is_int(received_ms) or not (0 <= received_ms <= UINT64_MAX)):
        raise ValueError("received_ms khong hop le")

    rssi = obj.get("rssi", None)
    if rssi is not None:
        if type(rssi) not in (int, float) or not math.isfinite(rssi) or not (-128 <= rssi <= 0):
            raise ValueError("rssi khong hop le")
        rssi = int(rssi)

    lqi = obj.get("lqi", None)
    if lqi is not None and (not _is_int(lqi) or not (0 <= lqi <= 255)):
        raise ValueError("lqi khong hop le")

    counters = {}
    for key in ("rx_unique", "rx_duplicate", "rx_stale"):
        val = obj.get(key, None)
        if val is not None and (not _is_int(val) or not (0 <= val <= UINT64_MAX)):
            raise ValueError(f"{key} khong hop le")
        counters[key] = val

    return {
        "type": "data",
        "v": v,
        "node_id": node_id,
        "boot_id": boot_id,
        "seq_num": seq_num,
        "timestamp_ms": timestamp_ms,
        "temperature": temperature,
        "status": status,
        "hop_count": hop_count,
        "source_id": source_id,
        "destination_id": destination_id,
        "online": online,
        "source_addr": source_addr,
        "received_ms": received_ms,
        "rssi": rssi,
        "lqi": lqi,
        "rx_unique": counters["rx_unique"],
        "rx_duplicate": counters["rx_duplicate"],
        "rx_stale": counters["rx_stale"],
    }


def check_offline_timeouts(
    db: sqlite3.Connection,
    run_id: str,
    demo: bool = False,
    now: datetime | str | None = None,
    timeout_s: float = OFFLINE_TIMEOUT_S,
) -> list[int]:
    """Mark online nodes as Offline if no valid report/heartbeat arrived for > timeout_s (default 40s)."""
    if now is None:
        now_dt = datetime.now(timezone.utc)
    elif isinstance(now, str):
        now_dt = _parse_iso_utc(now)
    else:
        now_dt = now if now.tzinfo else now.replace(tzinfo=timezone.utc)

    rows = db.execute(
        "SELECT node_id, last_seen_at FROM node_states WHERE run_id = ? AND online = 1",
        (run_id,),
    ).fetchall()

    expired_nodes = []
    for node_id, last_seen_at in rows:
        if not last_seen_at:
            continue
        last_seen_dt = _parse_iso_utc(last_seen_at)
        elapsed_s = (now_dt - last_seen_dt).total_seconds()
        if elapsed_s > timeout_s:
            stamp = now_dt.isoformat(timespec="milliseconds")
            db.execute(
                """
                UPDATE node_states
                SET online = 0, updated_at = ?, offline_reason = 'timeout_40s'
                WHERE run_id = ? AND node_id = ?
                """,
                (stamp, run_id, node_id),
            )
            db.execute(
                """
                INSERT INTO status_events
                (received_at, run_id, node_id, online, received_ms, source, demo)
                VALUES (?, ?, ?, 0, NULL, 'timeout_40s', ?)
                """,
                (stamp, run_id, node_id, int(demo)),
            )
            expired_nodes.append(node_id)
            label = NODE_LABELS[node_id]
            role = NODE_ROLES[node_id]
            print(f"OFFLINE (TIMEOUT >{timeout_s:.0f}s) {label} ({role}) | mat ket noi {elapsed_s:.1f}s")

    if expired_nodes:
        db.commit()
    return expired_nodes


def _apply_status_record(db: sqlite3.Connection, rec: dict, run_id: str, stamp: str, demo: bool):
    node_id = rec["node_id"]
    is_online = int(rec["online"])
    received_ms = rec["received_ms"]

    prev = db.execute(
        "SELECT online, last_seen_at FROM node_states WHERE run_id = ? AND node_id = ?",
        (run_id, node_id),
    ).fetchone()

    db.execute(
        """
        INSERT INTO status_events
        (received_at, run_id, node_id, online, received_ms, source, demo)
        VALUES (?, ?, ?, ?, ?, 'gateway', ?)
        """,
        (stamp, run_id, node_id, is_online, received_ms, int(demo)),
    )

    last_seen_at = stamp if is_online else (prev[1] if prev else None)
    offline_reason = None if is_online else ("gateway_status" if (prev and prev[1]) else "init")

    if prev is None:
        db.execute(
            """
            INSERT INTO node_states
            (run_id, node_id, online, last_seen_at, updated_at, received_ms, offline_reason, demo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, node_id, is_online, last_seen_at, stamp, received_ms, offline_reason, int(demo)),
        )
    else:
        db.execute(
            """
            UPDATE node_states
            SET online = ?, last_seen_at = ?, updated_at = ?, received_ms = ?, offline_reason = ?, demo = ?
            WHERE run_id = ? AND node_id = ?
            """,
            (is_online, last_seen_at, stamp, received_ms, offline_reason, int(demo), run_id, node_id),
        )
    db.commit()

    label = NODE_LABELS[node_id]
    role = NODE_ROLES[node_id]
    state_txt = "ONLINE" if is_online else "OFFLINE"
    print(f"STATUS {label} ({role}) | {state_txt} | gw_ms={received_ms}")


def _apply_data_record(db: sqlite3.Connection, rec: dict, run_id: str, stamp: str, demo: bool):
    node_id = rec["node_id"]
    cur = db.execute(
        """
        INSERT OR IGNORE INTO packets (
            received_at, run_id, v, node_id, boot_id, seq_num, timestamp_ms,
            temperature, status, hop_count, source_id, destination_id, online,
            source_addr, received_ms, rssi, lqi, rx_unique, rx_duplicate, rx_stale, demo
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            stamp,
            run_id,
            rec["v"],
            node_id,
            rec["boot_id"],
            rec["seq_num"],
            rec["timestamp_ms"],
            rec["temperature"],
            rec["status"],
            rec["hop_count"],
            rec["source_id"],
            rec["destination_id"],
            int(rec["online"]),
            rec["source_addr"],
            rec["received_ms"],
            rec["rssi"],
            rec["lqi"],
            rec["rx_unique"],
            rec["rx_duplicate"],
            rec["rx_stale"],
            int(demo),
        ),
    )

    is_new = cur.rowcount > 0
    if is_new:
        prev = db.execute(
            "SELECT online, boot_id, last_seq_num FROM node_states WHERE run_id = ? AND node_id = ?",
            (run_id, node_id),
        ).fetchone()

        should_update_sample = False
        if prev is None or prev[1] is None:
            should_update_sample = True
        elif rec["boot_id"] != prev[1]:
            should_update_sample = _u32_newer(rec["boot_id"], prev[1])
        else:
            should_update_sample = prev[2] is None or _u32_newer(rec["seq_num"], prev[2])

        if prev is None:
            db.execute(
                """
                INSERT INTO node_states (
                    run_id, node_id, online, last_seen_at, updated_at,
                    boot_id, last_seq_num, last_timestamp_ms, temperature, sensor_status,
                    source_addr, received_ms, rx_unique, rx_duplicate, rx_stale, offline_reason, demo
                ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (
                    run_id,
                    node_id,
                    stamp,
                    stamp,
                    rec["boot_id"],
                    rec["seq_num"],
                    rec["timestamp_ms"],
                    rec["temperature"],
                    rec["status"],
                    rec["source_addr"],
                    rec["received_ms"],
                    rec["rx_unique"],
                    rec["rx_duplicate"],
                    rec["rx_stale"],
                    int(demo),
                ),
            )
        elif should_update_sample:
            db.execute(
                """
                UPDATE node_states
                SET online = 1,
                    last_seen_at = ?,
                    updated_at = ?,
                    boot_id = ?,
                    last_seq_num = ?,
                    last_timestamp_ms = ?,
                    temperature = ?,
                    sensor_status = ?,
                    source_addr = COALESCE(?, source_addr),
                    received_ms = COALESCE(?, received_ms),
                    rx_unique = COALESCE(?, rx_unique),
                    rx_duplicate = COALESCE(?, rx_duplicate),
                    rx_stale = COALESCE(?, rx_stale),
                    offline_reason = NULL,
                    demo = ?
                WHERE run_id = ? AND node_id = ?
                """,
                (
                    stamp,
                    stamp,
                    rec["boot_id"],
                    rec["seq_num"],
                    rec["timestamp_ms"],
                    rec["temperature"],
                    rec["status"],
                    rec["source_addr"],
                    rec["received_ms"],
                    rec["rx_unique"],
                    rec["rx_duplicate"],
                    rec["rx_stale"],
                    int(demo),
                    run_id,
                    node_id,
                ),
            )
        else:
            # Out-of-order older packet of same boot extends liveness without overwriting newer sample
            db.execute(
                """
                UPDATE node_states
                SET online = 1,
                    last_seen_at = ?,
                    updated_at = ?,
                    offline_reason = NULL,
                    demo = ?
                WHERE run_id = ? AND node_id = ?
                """,
                (stamp, stamp, int(demo), run_id, node_id),
            )

    db.commit()

    label = NODE_LABELS[node_id]
    role = NODE_ROLES[node_id]
    temp_txt = f"{rec['temperature']:.2f}C" if rec["temperature"] is not None else "NULL (sensor_error)"
    addr_txt = f"0x{rec['source_addr']:04X}" if rec["source_addr"] is not None else "N/A"
    tag = "OK" if is_new else "TRUNG"
    print(
        f"{tag} {label} ({role}) | boot={rec['boot_id']} | seq_num={rec['seq_num']} "
        f"| T={temp_txt} | status={rec['status']} | addr={addr_txt}"
    )


def process_line(
    db: sqlite3.Connection,
    line: str,
    run_id: str,
    demo: bool,
    received_at: str | None = None,
    timeout_s: float = OFFLINE_TIMEOUT_S,
):
    line = line.strip()
    if not line:
        return None

    stamp = received_at or datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    check_offline_timeouts(db, run_id, demo=demo, now=stamp, timeout_s=timeout_s)

    LOG_DIR.mkdir(exist_ok=True)
    with (LOG_DIR / f"{run_id}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"received_at": stamp, "demo": demo, "raw": line}, ensure_ascii=False) + "\n")

    # Skip non-JSON ESP-IDF console/bootloader logs cleanly while keeping them in raw log
    if not line.startswith("{"):
        return None

    try:
        rec = validate(_loads_no_duplicate_keys(line))
        if rec["type"] == "status":
            _apply_status_record(db, rec, run_id, stamp, demo)
        else:
            _apply_data_record(db, rec, run_id, stamp, demo)
        return rec
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"BO QUA: {exc}")
        return None


def _encode_serial_json(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def create_demo(db: sqlite3.Connection, run_id: str, simulate_failover: bool = False):
    """Simulate Coordinator USB Serial JSON v1 stream (type='status' + type='data').

    Roles matching Firmware:
      - node_id 1 (N1): Router
      - node_id 2 (N2): Router
      - node_id 3 (N3): End Device
      - node_id 4 (N4): End Device
    """
    total_cycles = 20
    start = datetime.now(timezone.utc) - timedelta(seconds=total_cycles * 10)
    source_addrs = {1: 0x1101, 2: 0x2202, 3: 0x3303, 4: 0x4404}
    boot_ids = {1: 1, 2: 1, 3: 1, 4: 1}
    seq_counters = {1: 0, 2: 0, 3: 0, 4: 0}
    rx_unique = {1: 0, 2: 0, 3: 0, 4: 0}
    node_online_gw = {1: False, 2: False, 3: False, 4: False}

    # 1. Gateway startup emits initial Offline status for node_id 1..4 (zigbee_init.c)
    boot_stamp = start.isoformat(timespec="milliseconds")
    for nid in NODE_IDS:
        init_status = {
            "type": "status",
            "node_id": nid,
            "online": False,
            "received_ms": 250 + nid * 5,
        }
        process_line(db, _encode_serial_json(init_status), run_id, True, boot_stamp)

    # 2. Periodic 10-second reports across 20 cycles
    for cycle in range(1, total_cycles + 1):
        cycle_dt = start + timedelta(seconds=cycle * 10)
        stamp = cycle_dt.isoformat(timespec="milliseconds")
        gw_base_ms = cycle * 10000

        for nid in NODE_IDS:
            # Failover scenario: Router N2 loses power from cycle 11 onward (>40s -> Offline)
            if simulate_failover and nid == 2 and cycle >= 11:
                continue

            # Failover scenario: End Device N4 loses parent link for 5 cycles (50s > 40s -> auto-Offline),
            # then reboots/rejoins at cycle 17 with boot_id=2 and seq_num=0
            if simulate_failover and nid == 4 and 11 <= cycle <= 15:
                if cycle == 15:
                    node_online_gw[4] = False
                continue
            if simulate_failover and nid == 4 and cycle == 16:
                boot_ids[4] = 2
                seq_counters[4] = 0
                rx_unique[4] = 0
                node_online_gw[4] = False

            seq = seq_counters[nid]
            seq_counters[nid] += 1

            # Simulate 1 dropped RF packet on End Device N3 (cycle 7) for PDR evaluation
            if nid == 3 and cycle == 7:
                continue

            # Simulate transient SHT40 I2C disconnect on End Device N3 at cycle 12 (temperature=null, online=true)
            is_sensor_err = (nid == 3 and cycle == 12)
            if is_sensor_err:
                status = "sensor_error"
                temperature = None
            else:
                status = "ok"
                temperature = round(25.8 + nid * 0.65 + 0.12 * cycle, 2)

            gw_ms = gw_base_ms + nid * 35
            node_uptime_ms = (
                (cycle - 15) * 10000
                if (simulate_failover and nid == 4 and cycle >= 16)
                else cycle * 10000
            )

            if not node_online_gw[nid]:
                node_online_gw[nid] = True
                online_msg = {
                    "type": "status",
                    "node_id": nid,
                    "online": True,
                    "received_ms": gw_ms,
                }
                process_line(db, _encode_serial_json(online_msg), run_id, True, stamp)

            rx_unique[nid] += 1
            data_msg = {
                "v": PROTOCOL_VERSION,
                "node_id": nid,
                "boot_id": boot_ids[nid],
                "seq_num": seq,
                "timestamp": node_uptime_ms,
                "temperature": temperature,
                "status": status,
                "hop_count": None,
                "source_id": nid,
                "destination_id": 0,
                "type": "data",
                "online": True,
                "source_addr": source_addrs[nid],
                "received_ms": gw_ms + 2,
                "rssi": None,
                "lqi": None,
                "rx_unique": rx_unique[nid],
                "rx_duplicate": 0,
                "rx_stale": 0,
            }
            process_line(db, _encode_serial_json(data_msg), run_id, True, stamp)

    # Final timeout sweep at end of simulation
    end_dt = start + timedelta(seconds=total_cycles * 10)
    check_offline_timeouts(db, run_id, demo=True, now=end_dt, timeout_s=OFFLINE_TIMEOUT_S)
    print(f"Da tao du lieu DEMO JSON v1 (failover={simulate_failover}), run_id={run_id}.")


def _open_serial(port: str, baud: int):
    import serial

    # Match Firmware/tools/serial_capture.py: keep DTR/RTS low to avoid resetting ESP32-C6
    conn = serial.Serial(port=None, baudrate=baud, timeout=1)
    conn.dtr = False
    conn.rts = False
    conn.port = port
    conn.open()
    return conn


def main():
    parser = argparse.ArgumentParser(description="Receive ESP32-C6 Zigbee JSON v1 packets via USB Serial")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Tao du lieu gia lap JSON v1 binh thuong")
    source.add_argument(
        "--demo-failover",
        action="store_true",
        help="Gia lap kich ban T6 mat Router N2 (>40s Offline) va End Device N4 rejoin",
    )
    source.add_argument("--port", help="Cong USB Serial cua Coordinator, vi du COM5")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--run-id", help="Ma lan thu nghiem (VD: T2_1HOP, T3_2HOP, T6_FAILOVER)")
    parser.add_argument(
        "--offline-timeout",
        type=float,
        default=OFFLINE_TIMEOUT_S,
        help=f"Nguong tu dong bao Offline khi mat ket noi (mac dinh {OFFLINE_TIMEOUT_S:.0f}s)",
    )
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
            print(
                f"Dang doc {args.port}, baud={args.baud}, run_id={run_id}, "
                f"offline_timeout={args.offline_timeout:.0f}s. Ctrl+C de dung."
            )
            with _open_serial(args.port, args.baud) as ser:
                pending = bytearray()
                while True:
                    chunk = ser.read(512)
                    if not chunk:
                        check_offline_timeouts(
                            db, run_id, demo=False, timeout_s=args.offline_timeout
                        )
                        continue
                    pending.extend(chunk)
                    while b"\n" in pending:
                        raw_line, _, rest = pending.partition(b"\n")
                        pending = bytearray(rest)
                        process_line(
                            db,
                            raw_line.decode("utf-8", errors="replace"),
                            run_id,
                            False,
                            timeout_s=args.offline_timeout,
                        )
                    if len(pending) > 4096:
                        pending.clear()
                    check_offline_timeouts(
                        db, run_id, demo=False, timeout_s=args.offline_timeout
                    )
        except KeyboardInterrupt:
            print("Da dung nhan du lieu.")
        except Exception as exc:
            print(f"LOI SERIAL: {exc}. Kiem tra COM, USB va dam bao Serial Monitor da dong.")


if __name__ == "__main__":
    main()
