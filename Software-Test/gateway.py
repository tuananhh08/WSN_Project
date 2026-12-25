"""Receive firmware Serial v1; legacy JSON requires --schema legacy explicitly."""
import argparse
from contextlib import closing
import json
import queue
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from protocol import SerialLines, parse_record, validate

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "wsn.db"
LOG_DIR = ROOT / "logs"
DB_VERSION = 2
V1_COLUMNS = "received_at run_id node_id boot_id seq temp_c node_uptime_ms route_hops relay_id rssi rtt_ms demo v status source_id destination_id source_addr received_ms lqi rx_unique rx_duplicate rx_stale input_schema".split()
# DB v2: node-side telemetry of radio JSON v2 (rtt_ms already existed, now filled).
V2_COLUMNS = {"period_ms": "INTEGER", "parent_addr": "INTEGER", "parent_id": "TEXT",
              "parent_rssi": "INTEGER", "parent_lqi": "INTEGER", "tx_retx": "INTEGER", "ack_fail": "INTEGER"}
PACKET_COLUMNS = V1_COLUMNS + list(V2_COLUMNS)
LEGACY_COLUMNS = PACKET_COLUMNS[:12]


def _create_packets(db):
    db.execute("""CREATE TABLE packets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        received_at TEXT NOT NULL, run_id TEXT NOT NULL, node_id TEXT NOT NULL,
        boot_id TEXT NOT NULL, seq INTEGER NOT NULL, temp_c REAL,
        node_uptime_ms INTEGER, route_hops INTEGER, relay_id TEXT,
        rssi INTEGER, rtt_ms REAL, demo INTEGER NOT NULL,
        v INTEGER, status TEXT NOT NULL, source_id INTEGER, destination_id INTEGER,
        source_addr INTEGER, received_ms TEXT, lqi INTEGER,
        rx_unique TEXT, rx_duplicate TEXT, rx_stale TEXT, input_schema TEXT NOT NULL,
        period_ms INTEGER, parent_addr INTEGER, parent_id TEXT, parent_rssi INTEGER,
        parent_lqi INTEGER, tx_retx INTEGER, ack_fail INTEGER,
        UNIQUE(run_id, node_id, boot_id, seq))""")


def init_db(db):
    """Migrate the known legacy DB transactionally, backing up disk DBs first."""
    db.execute("PRAGMA journal_mode=WAL")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > DB_VERSION:
        raise ValueError("Database is newer than this receiver")
    columns = {row[1] for row in db.execute("PRAGMA table_info(packets)")}
    legacy = bool(columns) and version == 0
    if legacy and columns != {"id", *LEGACY_COLUMNS}:
        raise ValueError("Unknown legacy database layout; migration stopped")
    add_v2 = bool(columns) and version == 1
    if add_v2 and columns != {"id", *V1_COLUMNS}:
        raise ValueError("Unexpected v1 database layout; migration stopped")
    if columns and not legacy and not add_v2 and columns != {"id", *PACKET_COLUMNS}:
        raise ValueError("Unexpected database layout")
    if legacy:
        filename = db.execute("PRAGMA database_list").fetchone()[2]
        if filename:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = Path(filename + f".before-v1-{stamp}.bak")
            with closing(sqlite3.connect(backup)) as saved:
                db.backup(saved)
            print(f"Database backup: {backup}")
    db.execute("BEGIN IMMEDIATE")
    try:
        if legacy:
            db.execute("ALTER TABLE packets RENAME TO packets_legacy")
        if not columns or legacy:
            _create_packets(db)
        if add_v2:  # Additive: existing rows keep NULL telemetry.
            for name, kind in V2_COLUMNS.items():
                db.execute(f"ALTER TABLE packets ADD COLUMN {name} {kind}")
        if legacy:
            cols = ",".join(["id", *LEGACY_COLUMNS])
            db.execute(f"INSERT INTO packets ({cols},status,input_schema) SELECT {cols},'ok','legacy' FROM packets_legacy")
            db.execute("DROP TABLE packets_legacy")
        db.execute("""CREATE TABLE IF NOT EXISTS node_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, received_at TEXT NOT NULL,
            run_id TEXT NOT NULL, node_id TEXT NOT NULL, event_type TEXT NOT NULL,
            online INTEGER NOT NULL, status TEXT, received_ms TEXT, demo INTEGER NOT NULL)""")
        # T6/T5 markers typed by the operator ("tat N1", "bat lai N1", "N3 sau tuong").
        db.execute("""CREATE TABLE IF NOT EXISTS annotations (
            id INTEGER PRIMARY KEY AUTOINCREMENT, received_at TEXT NOT NULL,
            run_id TEXT NOT NULL, note TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY, input_schema TEXT NOT NULL, demo INTEGER NOT NULL)""")
        db.execute("""INSERT OR IGNORE INTO runs
            SELECT run_id, input_schema, MAX(demo) FROM packets GROUP BY run_id, input_schema""")
        db.execute(f"PRAGMA user_version={DB_VERSION}")
        db.commit()
    except Exception:
        db.rollback()
        raise


def _console(message):
    """Print one receiver line with the PC's local time."""
    print(f"{datetime.now().strftime('%H:%M:%S')} {message}", flush=True)


def relay_name(db, run_id, relay_addr):
    """Name a relay short address: GW for 0, the node last seen at that address in
    this run, else hex. Addresses are per network join, hence the per-run lookup."""
    if relay_addr is None:
        return None
    if relay_addr == 0:
        return "GW"
    row = db.execute("SELECT node_id FROM packets WHERE run_id=? AND source_addr=? ORDER BY id DESC LIMIT 1",
                     (run_id, relay_addr)).fetchone()
    return row[0] if row else f"0x{relay_addr:04x}"


def process_line(db, line, run_id, demo, received_at=None, schema="firmware-v1", echo_log=False):
    line = line.strip()
    if not line:
        return "empty"
    if not run_id or not all(ch.isalnum() or ch in "_-" for ch in run_id):
        raise ValueError("Invalid run_id")
    stamp = received_at or datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    LOG_DIR.mkdir(exist_ok=True)
    with (LOG_DIR / f"{run_id}.jsonl").open("a", encoding="utf-8") as output:
        output.write(json.dumps({"received_at": stamp, "demo": bool(demo), "schema": schema, "raw": line}, ensure_ascii=False) + "\n")
    if not line.startswith(("{", "[")):
        # ESP-IDF console text shares the port with the JSON records: keep it in
        # the raw log, but it is not an invalid record and needs no warning.
        if echo_log:
            _console(f"LOG {line}")
        return "log"
    try:
        record = parse_record(line, schema)
        with db:
            previous = db.execute("SELECT input_schema,demo FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if previous and previous != (schema, int(demo)):
                raise ValueError("Run ID belongs to another schema/source; choose a new run ID")
            db.execute("INSERT OR IGNORE INTO runs VALUES (?,?,?)", (run_id, schema, int(demo)))
            inserted = True
            if record["type"] == "data":
                if record.get("relay_addr") is not None:
                    record["relay_id"] = relay_name(db, run_id, record["relay_addr"])
                if record.get("parent_addr") is not None:
                    record["parent_id"] = relay_name(db, run_id, record["parent_addr"])
                packet = dict(record, received_at=stamp, run_id=run_id, demo=int(demo))
                cur = db.execute(f"INSERT INTO packets ({','.join(PACKET_COLUMNS)}) VALUES ({','.join('?' for _ in PACKET_COLUMNS)}) ON CONFLICT(run_id,node_id,boot_id,seq) DO NOTHING",
                                 [packet.get(key) for key in PACKET_COLUMNS])
                inserted = cur.rowcount == 1
            if inserted:
                db.execute("""INSERT INTO node_events
                    (received_at,run_id,node_id,event_type,online,status,received_ms,demo)
                    VALUES (?,?,?,?,?,?,?,?)""",
                           (stamp, run_id, record["node_id"], record["type"], int(record["online"]),
                            record.get("status"), record.get("received_ms"), int(demo)))
        outcome = "duplicate" if not inserted else record["type"]
        if record["type"] == "status":
            detail = "online" if record["online"] else "OFFLINE"
        else:
            temp = record.get("temp_c")
            detail = (f"T={temp:.2f}C " if temp is not None else "") + str(record.get("status", ""))
            if "seq" in record:
                detail += f" seq={record['seq']}"
            if record.get("rssi") is not None:
                detail += f" rssi={record['rssi']}"
            if record.get("route_hops") is not None or record.get("relay_id"):
                detail += f" hops={record.get('route_hops') or '?'} via={record.get('relay_id') or '?'}"
            if record.get("parent_id"):
                detail += f" parent={record['parent_id']}"
            if record.get("rtt_ms") is not None:
                detail += f" rtt_prev={record['rtt_ms']}ms"
            if record.get("tx_retx") or record.get("ack_fail"):
                detail += f" retx={record.get('tx_retx')} ack_fail={record.get('ack_fail')}"
        _console(f"{outcome.upper()} {record['node_id']} {detail}")
        return outcome
    except (ValueError, RecursionError, OverflowError) as exc:
        _console(f"BO QUA: {exc}")
        return "invalid"


def add_mark(db, run_id, note, received_at=None):
    """Store an operator marker (fault injected, relay restored, node moved...)."""
    note = " ".join(str(note).split())
    if not note:
        return None
    if not run_id or not all(ch.isalnum() or ch in "_-" for ch in run_id):
        raise ValueError("Invalid run_id")
    stamp = received_at or datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    LOG_DIR.mkdir(exist_ok=True)
    with (LOG_DIR / f"{run_id}.jsonl").open("a", encoding="utf-8") as output:
        output.write(json.dumps({"received_at": stamp, "mark": note}, ensure_ascii=False) + "\n")
    with db:
        db.execute("INSERT INTO annotations (received_at,run_id,note) VALUES (?,?,?)", (stamp, run_id, note))
    _console(f"MARK {note}")
    return stamp


def demo_report(node, seq, status="ok", boot_id=1, parent=None, rtt=None):
    """A v2 Serial record as the GW prints it (scenario data, not RF evidence)."""
    parent = (0 if node in (1, 2) else 0x1000 + node - 2) if parent is None else parent
    return dict(v=2, node_id=node, boot_id=boot_id, seq_num=seq,
                timestamp=seq * 10000, temperature=round(25.5 + node * .6 + seq * .1, 2) if status == "ok" else None,
                status=status, hop_count=None, source_id=node, destination_id=0,
                type="data", online=True, source_addr=0x1000 + node,
                received_ms=seq * 10000 + 500, rssi=None, lqi=None,
                rx_unique=seq + 1, rx_duplicate=0, rx_stale=0,
                period_ms=10000, parent=parent, p_rssi=None, p_lqi=None,
                rtt_ms=rtt, retx=0, ack_fail=0, route_hops=None, relay_addr=None)


def create_demo(db, run_id, simulate_failover=False):
    start = datetime.now(timezone.utc) - timedelta(seconds=200)
    for i in range(1, 21):
        stamp = (start + timedelta(seconds=i * 10)).isoformat(timespec="milliseconds")
        if simulate_failover and i == 8:
            fault = (start + timedelta(seconds=i * 10 - 5)).isoformat(timespec="milliseconds")
            add_mark(db, run_id, "DEMO: tat N2 (relay cua N4)", fault)
        for node in range(1, 5):
            if node == 1 and i == 7:
                continue
            if simulate_failover and i == 11 and node in (2, 4):
                process_line(db, json.dumps(dict(type="status", node_id=node, online=False, received_ms=i * 10000)), run_id, True, stamp)
            if simulate_failover and (node == 2 and i >= 8 or node == 4 and 8 <= i <= 12):
                continue
            relay = 1 if node == 3 or (node == 4 and simulate_failover and i >= 13) else 2 if node == 4 else 0
            hops = 2 if relay else 1
            report = demo_report(node, i, "sensor_error" if node == 3 and i == 20 else "ok",
                                 parent=0x1000 + relay if relay else 0, rtt=None if i == 1 else 18 + 22 * hops + i % 5)
            report.update(route_hops=hops, relay_addr=0x1000 + relay if relay else 0,
                          rssi=-45 - 8 * node, lqi=255 - 12 * node, p_rssi=-50 - 6 * node, p_lqi=240 - 10 * node)
            process_line(db, json.dumps(report), run_id, True, stamp)
    print("DEMO: N1/N2 Router; N3/N4 ED. N4: N2 -> N1 is simulated, not measured.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--demo", action="store_true")
    source.add_argument("--demo-failover", action="store_true")
    source.add_argument("--port")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--schema", choices=("firmware-v1", "legacy"), default="firmware-v1")
    parser.add_argument("--run-id")
    parser.add_argument("--mark", metavar="TEXT",
                        help="Add one marker to --run-id (e.g. from a second terminal) and exit")
    parser.add_argument("--echo-log", action="store_true",
                        help="Also print the gateway's ESP-IDF log lines (always kept in logs/<run-id>.jsonl)")
    args = parser.parse_args()
    if args.mark is not None:
        if not args.run_id:
            parser.error("--mark needs --run-id")
        with closing(sqlite3.connect(DB_PATH)) as db:
            init_db(db)
            add_mark(db, args.run_id, args.mark)
        return
    if not (args.demo or args.demo_failover or args.port):
        parser.error("one of --port, --demo, --demo-failover (or --mark) is required")
    if args.schema == "legacy" and not args.port:
        parser.error("New demos use firmware-v1; legacy is only for explicitly selected Serial input")
    prefix = "DEMO_T6" if args.demo_failover else "DEMO" if args.demo else "RUN"
    run_id = args.run_id or f"{prefix}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}"
    if not all(ch.isalnum() or ch in "_-" for ch in run_id):
        parser.error("--run-id: letters, digits, _ and - only")
    with closing(sqlite3.connect(DB_PATH)) as db:
        init_db(db)
        if args.demo or args.demo_failover:
            create_demo(db, run_id, args.demo_failover)
            return
        try:
            receive(db, args.port, args.baud, run_id, args.schema, args.echo_log,
                    marks=_stdin_marks() if sys.stdin and sys.stdin.isatty() else None)
        except KeyboardInterrupt:
            pass


def _open_serial(port, baud):
    import serial
    connection = serial.Serial(port=None, baudrate=baud, timeout=1)
    # DTR/RTS false: opening the port must not reset the gateway board.
    connection.dtr = connection.rts = False
    connection.port = port
    connection.open()
    return connection


def _stdin_marks():
    """Lines typed in the receiver terminal become markers (T5/T6 timing)."""
    lines = queue.Queue()

    def reader():
        for line in sys.stdin:
            lines.put(line)
    threading.Thread(target=reader, daemon=True).start()
    return lines


def _drain_marks(db, run_id, marks):
    while marks is not None:
        try:
            add_mark(db, run_id, marks.get_nowait())
        except queue.Empty:
            return


def receive(db, port, baud, run_id, schema="firmware-v1", echo_log=False,
            open_serial=_open_serial, retry_seconds=2.0, max_reconnects=None, marks=None):
    """Read the gateway until Ctrl+C, reopening the port after unplug or reset.

    The USB-Serial/JTAG port disappears briefly whenever the ESP32-C6 resets,
    so a lost port is retried instead of ending the measurement run.
    """
    from serial import SerialException
    counts = {}
    failures = 0
    _console(f"Nhan tu {port}, schema={schema}, run={run_id}. Ctrl+C de dung.")
    if marks is not None:
        _console("Go mot ghi chu roi Enter de danh dau thoi diem (vd: tat N1, bat lai N1, N3 sang phong 202).")
    try:
        while True:
            try:
                connection = open_serial(port, baud)
            except (SerialException, OSError) as exc:
                failures += 1
                if max_reconnects is not None and failures > max_reconnects:
                    raise
                _drain_marks(db, run_id, marks)
                if failures == 1:
                    _console(f"Chua mo duoc {port}: {exc}. Dong idf.py monitor/chuong trinh khac "
                             f"dang giu cong; thu lai moi {retry_seconds:g} s...")
                time.sleep(retry_seconds)
                continue
            if failures:
                _console(f"Da ket noi lai {port}.")
            failures = 0
            lines = SerialLines()  # Drop any partial line from before the reset.
            try:
                with connection:
                    while True:
                        _drain_marks(db, run_id, marks)
                        for line in lines.feed(connection.read(connection.in_waiting or 1)):
                            outcome = process_line(db, line, run_id, False, schema=schema, echo_log=echo_log)
                            counts[outcome] = counts.get(outcome, 0) + 1
            except (SerialException, OSError) as exc:
                failures += 1
                if max_reconnects is not None and failures > max_reconnects:
                    raise
                _console(f"Mat ket noi {port} ({exc}); dang cho ket noi lai...")
                time.sleep(retry_seconds)
    finally:
        summary = ", ".join(f"{key}={value}" for key, value in sorted(counts.items())) or "chua co dong nao"
        _console(f"Dung. Tong ket run {run_id}: {summary}")
    return counts


if __name__ == "__main__":
    main()
