"""Receiver/DB/Serial/visualization regression tests; no hardware required."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import gateway
from protocol import parse_record, validate, SerialLines
from dashboard_logic import NODE_ROLES, node_state, sequence_span

LEGACY = '{"node_id":"N3","boot_id":"B001","seq":1,"temp_c":26.5,"node_uptime_ms":60000,"route_hops":null}'
LEGACY_SQL = """CREATE TABLE packets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    received_at TEXT NOT NULL, run_id TEXT NOT NULL, node_id TEXT NOT NULL,
    boot_id TEXT NOT NULL, seq INTEGER NOT NULL, temp_c REAL NOT NULL,
    node_uptime_ms INTEGER, route_hops INTEGER, relay_id TEXT,
    rssi INTEGER, rtt_ms REAL, demo INTEGER NOT NULL,
    UNIQUE(run_id,node_id,boot_id,seq))"""


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.logs = patch.object(gateway, "LOG_DIR", Path(self.tmp.name) / "logs")
        self.logs.start()
        self.addCleanup(self.logs.stop)
        self.quiet = contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()
        self.addCleanup(self.quiet.__exit__, None, None, None)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        gateway.init_db(self.db)

    def send(self, obj, **kwargs):
        line = obj if isinstance(obj, str) else json.dumps(obj)
        return gateway.process_line(self.db, line, kwargs.pop("run_id", "TEST"), False, **kwargs)

    def test_data_metadata_and_uint64(self):
        report = gateway.demo_report(3, 17)
        report.update(rx_unique=2**64-1, received_ms=2**64-1)
        self.assertEqual(self.send(report), "data")
        row = self.db.execute("SELECT node_id,boot_id,seq,temp_c,node_uptime_ms,status,rx_unique,received_ms,rtt_ms,relay_id FROM packets").fetchone()
        self.assertEqual(row, ("N3", "1", 17, 29.0, 170000, "ok", str(2**64-1), str(2**64-1), None, None))

    def test_sensor_error_and_status_are_distinct(self):
        self.assertEqual(self.send(gateway.demo_report(3, 1, "sensor_error")), "data")
        self.assertEqual(self.send(dict(type="status", node_id=3, online=False, received_ms=35000)), "status")
        self.assertEqual(self.db.execute("SELECT COUNT(*),temp_c,status FROM packets").fetchone(), (1, None, "sensor_error"))
        self.assertEqual(self.db.execute("SELECT event_type,online FROM node_events ORDER BY id").fetchall(), [("data",1), ("status",0)])

    def test_duplicate_reboot_wrap_and_out_of_order(self):
        for seq, boot, expected in [(2**32-1,1,"data"), (0,1,"data"), (0,1,"duplicate"), (0,2,"data"), (2,2,"data"), (1,2,"data")]:
            obj = gateway.demo_report(1, seq, boot_id=boot)
            obj["temperature"] = 25.0
            self.assertEqual(self.send(obj), expected)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM packets").fetchone()[0], 5)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM node_events").fetchone()[0], 5)

    def test_invalid_records_then_valid(self):
        mutations = [
            {"v": 2}, {"v": True}, {"node_id": "N1"}, {"node_id": True},
            {"node_id": 5}, {"boot_id": 0}, {"seq_num": 2**32}, {"seq_num": -1},
            {"temperature": None}, {"temperature": True}, {"temperature": 126},
            {"temperature": float("nan")}, {"temperature": float("inf")},
            {"timestamp": 2**53}, {"status": "sensor_error"}, {"source_id": 2},
            {"destination_id": 1}, {"online": 1}, {"online": False},
            {"hop_count": 2}, {"rssi": -129}, {"lqi": 256}, {"source_addr": 0xffff},
            {"rx_stale": -1}, {"extra": 1}, {"type": []},
        ]
        for changes in mutations:
            with self.subTest(changes=changes):
                obj = gateway.demo_report(1, 1)
                obj.update(changes)
                self.assertEqual(self.send(obj), "invalid")
        for line in ("[]", "null", "{broken}", '{"type":"status","type":"status","node_id":1,"online":true,"received_ms":1}',
                     json.dumps(gateway.demo_report(1,1)) + " extra", LEGACY):
            self.assertEqual(self.send(line), "invalid")
        missing = gateway.demo_report(1, 1)
        del missing["lqi"]
        self.assertEqual(self.send(missing), "invalid")
        self.assertEqual(self.send(gateway.demo_report(1, 1)), "data")

    def test_status_schema_is_unversioned_and_strict(self):
        obj = dict(type="status", node_id=1, online=True, received_ms=0)
        self.assertEqual(self.send(obj), "status")
        for changes in ({"v":1}, {"online":"true"}, {"node_id":0}, {"received_ms":-1}):
            self.assertEqual(self.send(dict(obj, **changes)), "invalid")

    def test_explicit_legacy_and_no_mixed_run(self):
        self.assertEqual(self.send(LEGACY), "invalid")
        self.assertEqual(self.send(LEGACY, schema="legacy"), "data")
        self.assertEqual(self.send(gateway.demo_report(3,1)), "invalid")
        self.assertEqual(self.send(gateway.demo_report(3,1), run_id="NEW"), "data")
        self.assertEqual(self.send(LEGACY, schema="legacy", run_id="NEW"), "invalid")
        self.assertEqual(self.send(LEGACY.replace("null", "NaN"), schema="legacy"), "invalid")

    def test_raw_logs_include_invalid_duplicate_console(self):
        self.send("I (0) boot")
        self.send(gateway.demo_report(1,1))
        self.send(gateway.demo_report(1,1))
        lines = (gateway.LOG_DIR / "TEST.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(json.loads(lines[0])["raw"], "I (0) boot")
        self.assertEqual(json.loads(lines[0])["schema"], "firmware-v1")

    def test_serial_chunks_and_overlong_line_resync(self):
        report = (json.dumps(gateway.demo_report(1,1)) + "\r\n").encode()
        splitter = SerialLines()
        self.assertEqual(list(splitter.feed(report[:12])), [])
        records = list(splitter.feed(report[12:] + b"I (2) hello\n"))
        self.assertEqual(self.send(records[0]), "data")
        self.assertEqual(self.send(records[1]), "invalid")
        tiny = SerialLines(limit=5)
        self.assertEqual(list(tiny.feed(b"abcdef")), [])
        self.assertTrue(list(tiny.feed(b'{"x":1}\n'))[0].startswith("[SERIAL_LINE_TOO_LONG]"))
        self.assertEqual(list(tiny.feed(b"ok\n")), ["ok"])

    def test_migration_preserves_and_backs_up_legacy(self):
        path = Path(self.tmp.name) / "old.db"
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.execute(LEGACY_SQL)
            db.execute("INSERT INTO packets (received_at,run_id,node_id,boot_id,seq,temp_c,demo) VALUES ('2026-12-07T00:00:00+00:00','OLD','N3','B001',1,26.5,1)")
            db.commit()
            gateway.init_db(db)
            self.assertEqual(db.execute("SELECT node_id,boot_id,temp_c,input_schema FROM packets").fetchone(), ("N3","B001",26.5,"legacy"))
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            gateway.init_db(db)
            self.assertEqual(len(list(Path(self.tmp.name).glob("*.bak"))), 1)
            self.assertEqual(gateway.process_line(db, json.dumps(gateway.demo_report(3,1,"sensor_error")), "NEW", False), "data")
            self.assertIsNone(db.execute("SELECT temp_c FROM packets WHERE run_id='NEW'").fetchone()[0])
        backup = next(Path(self.tmp.name).glob("*.bak"))
        with contextlib.closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM packets").fetchone()[0], 1)
            self.assertNotIn("status", {r[1] for r in db.execute("PRAGMA table_info(packets)")})

    def test_unknown_db_is_not_destroyed(self):
        with contextlib.closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE packets (id INTEGER, important TEXT)")
            with self.assertRaises(ValueError):
                gateway.init_db(db)
            self.assertEqual(len(list(db.execute("PRAGMA table_info(packets)"))), 2)

    def test_demo_roles_failover_and_sensor_error(self):
        gateway.create_demo(self.db, "DEMO", True)
        relays = self.db.execute("SELECT DISTINCT relay_id FROM packets WHERE node_id='N4' ORDER BY relay_id").fetchall()
        self.assertEqual(relays, [("N1",), ("N2",)])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM packets WHERE relay_id IN ('N3','N4')").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT temp_c,status FROM packets WHERE node_id='N3' ORDER BY id DESC LIMIT 1").fetchone(), (None,"sensor_error"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM packets").fetchone()[0], 67)
        self.assertIn("Router", NODE_ROLES["N1"])
        self.assertIn("End Device", NODE_ROLES["N4"])

    def test_online_timeout_sensor_failure_and_status_only(self):
        now = datetime.now(timezone.utc)
        packet = dict(received_at=now.isoformat(), temp_c=None, status="sensor_error")
        state = node_state(packet, None, now, 35)
        self.assertTrue(state["online"])
        self.assertIn("Lỗi cảm biến", state["label"])
        self.assertIsNone(state["temperature"])
        self.assertFalse(node_state(packet, None, now + timedelta(seconds=35), 35)["online"])
        event = dict(received_at=now.isoformat(), online=False)
        self.assertFalse(node_state(packet, event, now, 35)["online"])
        self.assertEqual(node_state(None, event, now, 35)["label"], "Offline")

    def test_sequence_estimate_handles_wrap_and_ambiguity(self):
        self.assertEqual(sequence_span([2**32-2, 0, 1, 1]), 4)
        self.assertEqual(sequence_span([9, 7, 8]), 3)
        self.assertIsNone(sequence_span([0,2**31]))
        self.assertIsNone(sequence_span([2**32]))


class FirmwareContractTests(unittest.TestCase):
    def test_actual_c_encoder(self):
        cjson = os.environ.get("CJSON_DIR")
        cc = shutil.which("gcc")
        if not cjson or not cc:
            self.skipTest("Set CJSON_DIR and install gcc to test the actual firmware encoder")
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "export_report.exe"
            subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
                str(root / "Firmware/tests/export_report.c"),
                str(root / "Firmware/main/protocol/wsn_protocol.c"), str(Path(cjson) / "cJSON.c"),
                "-I", str(root / "Firmware/main/protocol/include"), "-I", cjson, "-lm", "-o", str(exe)], check=True, capture_output=True)
            lines = subprocess.check_output([str(exe)], text=True).splitlines()
        self.assertEqual(len(lines), 2)
        records = []
        for line in lines:
            radio = json.loads(line)
            self.assertEqual(len(radio), 10)
            # Test harness supplies only the gateway envelope, never recreates
            # radio fields. Real serial formatting still needs board coverage.
            serial = dict(radio, type="data", online=True, source_addr=0x1003,
                          received_ms=121000, rssi=None, lqi=None,
                          rx_unique=1, rx_duplicate=0, rx_stale=0)
            records.append(parse_record(json.dumps(serial)))
        self.assertEqual(records[0]["temp_c"], 26.5)
        self.assertIsNone(records[1]["temp_c"])
        self.assertEqual(records[1]["status"], "sensor_error")


if __name__ == "__main__":
    unittest.main()
