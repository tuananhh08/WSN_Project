"""Receive firmware Serial v1; legacy JSON requires --schema legacy explicitly."""
import argparse
from contextlib import closing
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from protocol import SerialLines, parse_record, validate

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "wsn.db"
LOG_DIR = ROOT / "logs"
DB_VERSION = 1
PACKET_COLUMNS = "received_at run_id node_id boot_id seq temp_c node_uptime_ms route_hops relay_id rssi rtt_ms demo v status source_id destination_id source_addr received_ms lqi rx_unique rx_duplicate rx_stale input_schema".split()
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
    if columns and not legacy and columns != {"id", *PACKET_COLUMNS}:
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
        if legacy:
            cols = ",".join(["id", *LEGACY_COLUMNS])
            db.execute(f"INSERT INTO packets ({cols},status,input_schema) SELECT {cols},'ok','legacy' FROM packets_legacy")
            db.execute("DROP TABLE packets_legacy")
        db.execute("""CREATE TABLE IF NOT EXISTS node_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, received_at TEXT NOT NULL,
            run_id TEXT NOT NULL, node_id TEXT NOT NULL, event_type TEXT NOT NULL,
            online INTEGER NOT NULL, status TEXT, received_ms TEXT, demo INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY, input_schema TEXT NOT NULL, demo INTEGER NOT NULL)""")
        db.execute("""INSERT OR IGNORE INTO runs
            SELECT run_id, input_schema, MAX(demo) FROM packets GROUP BY run_id, input_schema""")
        db.execute(f"PRAGMA user_version={DB_VERSION}")
        db.commit()
    except Exception:
        db.rollback()
        raise


def process_line(db, line, run_id, demo, received_at=None, schema="firmware-v1"):
    line = line.strip()
    if not line:
        return "empty"
    if not run_id or not all(ch.isalnum() or ch in "_-" for ch in run_id):
        raise ValueError("Invalid run_id")
    stamp = received_at or datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    LOG_DIR.mkdir(exist_ok=True)
    with (LOG_DIR / f"{run_id}.jsonl").open("a", encoding="utf-8") as output:
        output.write(json.dumps({"received_at": stamp, "demo": bool(demo), "schema": schema, "raw": line}, ensure_ascii=False) + "\n")
    try:
        record = parse_record(line, schema)
        with db:
            previous = db.execute("SELECT input_schema,demo FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if previous and previous != (schema, int(demo)):
                raise ValueError("Run ID belongs to another schema/source; choose a new run ID")
            db.execute("INSERT OR IGNORE INTO runs VALUES (?,?,?)", (run_id, schema, int(demo)))
            inserted = True
            if record["type"] == "data":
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
        temp = record.get("temp_c")
        detail = f" T={temp:.2f}C" if temp is not None else ""
        print(f"{outcome.upper()} {record['node_id']}{detail} {record.get('status', '')}")
        return outcome
    except (ValueError, RecursionError, OverflowError) as exc:
        print(f"BO QUA: {exc}")
        return "invalid"


def demo_report(node, seq, status="ok", boot_id=1):
    return dict(v=1, node_id=node, boot_id=boot_id, seq_num=seq,
                timestamp=seq * 10000, temperature=round(25.5 + node * .6 + seq * .1, 2) if status == "ok" else None,
                status=status, hop_count=None, source_id=node, destination_id=0,
                type="data", online=True, source_addr=0x1000 + node,
                received_ms=seq * 10000 + 500, rssi=None, lqi=None,
                rx_unique=seq + 1, rx_duplicate=0, rx_stale=0)


def create_demo(db, run_id, simulate_failover=False):
    start = datetime.now(timezone.utc) - timedelta(seconds=200)
    for i in range(1, 21):
        stamp = (start + timedelta(seconds=i * 10)).isoformat(timespec="milliseconds")
        for node in range(1, 5):
            if node == 1 and i == 7:
                continue
            if simulate_failover and i == 11 and node in (2, 4):
                process_line(db, json.dumps(dict(type="status", node_id=node, online=False, received_ms=i * 10000)), run_id, True, stamp)
            if simulate_failover and (node == 2 and i >= 11 or node == 4 and i in (11, 12)):
                continue
            report = demo_report(node, i, "sensor_error" if node == 3 and i == 20 else "ok")
            process_line(db, json.dumps(report), run_id, True, stamp)
            # PC-only scenario annotations; never fake telemetry in Serial v1.
            relay = "N1" if node == 3 or (node == 4 and simulate_failover and i >= 13) else "N2" if node == 4 else "GW"
            with db:
                db.execute("UPDATE packets SET relay_id=?,route_hops=? WHERE run_id=? AND node_id=? AND boot_id='1' AND seq=? AND demo=1",
                           (relay, 2 if node in (3, 4) else 1, run_id, f"N{node}", i))
    print("DEMO: N1/N2 Router; N3/N4 ED. N4: N2 -> N1 is simulated, not measured.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--demo-failover", action="store_true")
    source.add_argument("--port")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--schema", choices=("firmware-v1", "legacy"), default="firmware-v1")
    parser.add_argument("--run-id")
    args = parser.parse_args()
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
        import serial
        connection = serial.Serial(port=None, baudrate=args.baud, timeout=1)
        connection.dtr = connection.rts = False
        connection.port = args.port
        connection.open()
        print(f"Receiving {args.port}, schema={args.schema}, run={run_id}. Ctrl+C to stop.")
        with connection:
            lines = SerialLines()
            try:
                while True:
                    for line in lines.feed(connection.read(512)):
                        process_line(db, line, run_id, False, schema=args.schema)
            except KeyboardInterrupt:
                print("Stopped")


if __name__ == "__main__":
    main()
