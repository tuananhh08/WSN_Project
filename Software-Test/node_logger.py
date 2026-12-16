"""EE4552 - Capture or import Sensor/Router console logs (TX, ACK RTT, LINK Parent/RSSI/LQI, ROUTE) into wsn.db."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import threading
import time

from gateway import (
    DB_PATH,
    LOG_DIR,
    NODE_LABELS,
    ZIGBEE_RELATIONSHIPS,
    _open_serial,
    init_db,
    parse_diagnostic_line,
    record_diagnostic,
    strip_ansi,
)


def ingest_node_line(
    db: sqlite3.Connection,
    line: str,
    run_id: str,
    demo: bool = False,
    logged_at: str | None = None,
    raw_log_path: Path | None = None,
) -> dict | None:
    clean = strip_ansi(line).strip()
    if not clean:
        return None
    stamp = logged_at or datetime.now(timezone.utc).isoformat(timespec="milliseconds")

    if raw_log_path is not None:
        raw_log_path.parent.mkdir(parents=True, exist_ok=True)
        with raw_log_path.open("a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {clean}\n")

    diag = parse_diagnostic_line(clean)
    if diag is None:
        return None

    record_diagnostic(db, diag, run_id, stamp, demo)
    dtype = diag["type"]
    if dtype == "diag_tx":
        lbl = NODE_LABELS.get(diag["node_id"], f"N{diag['node_id']}")
        print(f"NODE TX  {lbl} | boot={diag['boot_id']} | seq={diag['seq_num']} | attempted={diag['attempted']}")
    elif dtype == "diag_ack":
        lbl = NODE_LABELS.get(diag["node_id"], f"N{diag['node_id']}")
        print(
            f"NODE ACK {lbl} | boot={diag['boot_id']} | seq={diag['seq_num']} "
            f"| rtt={diag['rtt_ms']}ms | acked={diag['acked']}/{diag['attempted']}"
        )
    elif dtype == "diag_ack_timeout":
        lbl = NODE_LABELS.get(diag["node_id"], f"N{diag['node_id']}")
        print(
            f"NODE TIMEOUT {lbl} | boot={diag['boot_id']} | seq={diag['seq_num']} "
            f"| timeout={diag['timeout_cnt']}/{diag['attempted']}"
        )
    elif dtype == "diag_net_ready":
        print(
            f"NODE READY | addr=0x{diag['short_addr']:04X} | PAN=0x{diag['pan_id']:04X} | ch={diag['channel']}"
        )
    return diag


def import_log_file(db: sqlite3.Connection, file_path: Path, run_id: str) -> dict:
    counts = {"lines": 0, "tx": 0, "ack": 0, "ack_timeout": 0, "link": 0, "route": 0}
    base_dt = datetime.now(timezone.utc)
    with file_path.open("r", encoding="utf-8", errors="replace") as f:
        for idx, line in enumerate(f):
            counts["lines"] += 1
            stamp = base_dt.isoformat(timespec="milliseconds")
            diag = ingest_node_line(db, line, run_id, demo=False, logged_at=stamp)
            if not diag:
                continue
            key = diag["type"].replace("diag_", "")
            if key in counts:
                counts[key] += 1
    return counts


def _serial_worker(port: str, baud: int, run_id: str, stop_event: threading.Event):
    safe_port = "".join(ch for ch in port if ch.isalnum() or ch in "_-")
    raw_log = LOG_DIR / f"{run_id}_node_{safe_port}.log"
    print(f"Dang thu log node tren {port} -> {raw_log}")
    try:
        with sqlite3.connect(DB_PATH, timeout=15.0) as db, _open_serial(port, baud) as ser:
            init_db(db)
            pending = bytearray()
            while not stop_event.is_set():
                chunk = ser.read(512)
                if not chunk:
                    continue
                pending.extend(chunk)
                while b"\n" in pending:
                    raw_line, _, rest = pending.partition(b"\n")
                    pending = bytearray(rest)
                    ingest_node_line(
                        db,
                        raw_line.decode("utf-8", errors="replace"),
                        run_id,
                        demo=False,
                        raw_log_path=raw_log,
                    )
                if len(pending) > 4096:
                    pending.clear()
    except Exception as exc:
        print(f"LOI SERIAL ({port}): {exc}")


def main():
    parser = argparse.ArgumentParser(
        description="Capture live USB Serial logs or import saved console logs from Sensor/Router nodes (N1..N4)"
    )
    parser.add_argument("--run-id", required=True, help="Trung voi --run-id dang chay tren gateway.py")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--port",
        nargs="+",
        help="Mot hoac nhieu cong COM cua node nguon/router (VD: --port COM6 COM7)",
    )
    mode.add_argument(
        "--import-file",
        type=Path,
        nargs="+",
        help="Import file log .txt/.log da luu tu ESP-IDF Monitor vao wsn.db",
    )
    parser.add_argument("--baud", type=int, default=115200)
    args = parser.parse_args()

    if not all(ch.isalnum() or ch in "_-" for ch in args.run_id):
        parser.error("--run-id chi duoc dung chu, so, dau _ va -")

    if args.import_file:
        with sqlite3.connect(DB_PATH) as db:
            init_db(db)
            for path in args.import_file:
                if not path.exists():
                    parser.error(f"Khong tim thay file: {path}")
                stats = import_log_file(db, path, args.run_id)
                print(
                    f"Da import {path.name} vao run_id={args.run_id}: "
                    f"TX={stats['tx']}, ACK={stats['ack']}, TIMEOUT={stats['ack_timeout']}, "
                    f"LINK={stats['link']}, ROUTE={stats['route']}"
                )
        return

    stop_event = threading.Event()
    threads = [
        threading.Thread(target=_serial_worker, args=(p, args.baud, args.run_id, stop_event), daemon=True)
        for p in args.port
    ]
    for t in threads:
        t.start()

    print(f"Dang thu log {len(threads)} cong cho run_id={args.run_id}. Nhan Ctrl+C de dung.")
    try:
        while any(t.is_alive() for t in threads):
            time.sleep(0.5)
    except KeyboardInterrupt:
        stop_event.set()
        for t in threads:
            t.join(timeout=2.0)
        print("Da dung thu log node.")


if __name__ == "__main__":
    main()
