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
from dashboard_logic import NODE_ROLES, node_state, sequence_span, time_series
import analyze
from protocol import NODE_FIELDS


def old_gw(report):
    """The same report as printed by GW firmware before the path/telemetry update (v1 node)."""
    return {k: v for k, v in report.items() if k not in NODE_FIELDS | {"route_hops", "relay_addr"}} | {"v": 1}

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
            {"v": 3}, {"v": 1}, {"v": True}, {"node_id": "N1"}, {"node_id": True},
            {"node_id": 5}, {"boot_id": 0}, {"seq_num": 2**32}, {"seq_num": -1},
            {"temperature": None}, {"temperature": True}, {"temperature": 126},
            {"temperature": float("nan")}, {"temperature": float("inf")},
            {"timestamp": 2**53}, {"status": "sensor_error"}, {"source_id": 2},
            {"destination_id": 1}, {"online": 1}, {"online": False},
            {"hop_count": 2}, {"rssi": -129}, {"lqi": 256}, {"source_addr": 0xffff},
            {"rx_stale": -1}, {"extra": 1}, {"type": []},
            {"period_ms": 999}, {"period_ms": None}, {"parent": 0xFFFF}, {"p_rssi": -129},
            {"p_lqi": 256}, {"rtt_ms": -1}, {"rtt_ms": 1.5}, {"retx": None}, {"ack_fail": -1},
        ]
        for changes in mutations:
            with self.subTest(changes=changes):
                obj = gateway.demo_report(1, 1)
                obj.update(changes)
                self.assertEqual(self.send(obj), "invalid")
        self.assertEqual(self.send("null"), "log")  # not JSON-shaped: console text
        for line in ("[]", "{broken}", '{"type":"status","type":"status","node_id":1,"online":true,"received_ms":1}',
                     json.dumps(gateway.demo_report(1,1)) + " extra", LEGACY):
            self.assertEqual(self.send(line), "invalid")
        missing = gateway.demo_report(1, 1)
        del missing["lqi"]
        self.assertEqual(self.send(missing), "invalid")
        self.assertEqual(self.send(gateway.demo_report(1, 1)), "data")

    def test_gateway_path_estimate_and_link_quality(self):
        # N1 (router) reports directly; N3 arrives via N1's short address.
        n1 = dict(gateway.demo_report(1, 1), source_addr=0xC270, rssi=-37, lqi=219, route_hops=1, relay_addr=0)
        self.assertEqual(self.send(n1), "data")
        n3 = dict(gateway.demo_report(3, 1), source_addr=0x8D9A, rssi=-37, lqi=219, route_hops=2, relay_addr=0xC270)
        self.assertEqual(self.send(n3), "data")
        unknown = dict(gateway.demo_report(4, 1), rssi=-40, lqi=None, route_hops=None, relay_addr=0x1234)
        self.assertEqual(self.send(unknown), "data")
        rows = self.db.execute("SELECT node_id,route_hops,relay_id,rssi,lqi FROM packets ORDER BY id").fetchall()
        self.assertEqual(rows, [("N1", 1, "GW", -37, 219), ("N3", 2, "N1", -37, 219), ("N4", None, "0x1234", -40, None)])
        # Older GW firmware without the path/telemetry fields is still accepted.
        self.assertEqual(self.send(old_gw(gateway.demo_report(2, 1))), "data")
        for bad in ({"route_hops": 0}, {"route_hops": 256}, {"relay_addr": 0xFFFF}, {"relay_addr": -1},
                    {"route_hops": 1, "relay_addr": 0xC270}, {"route_hops": True}):
            with self.subTest(bad=bad):
                obj = dict(gateway.demo_report(2, 9), route_hops=None, relay_addr=None)
                obj.update(bad)
                self.assertEqual(self.send(obj), "invalid")
        only_one = dict(old_gw(gateway.demo_report(2, 10)), route_hops=1)  # both fields or neither
        self.assertEqual(self.send(only_one), "invalid")

    def test_node_telemetry_v2_and_v1_node_through_new_gw(self):
        n1 = dict(gateway.demo_report(1, 1), source_addr=0xC270)
        self.assertEqual(self.send(n1), "data")
        n3 = dict(gateway.demo_report(3, 5, parent=0xC270, rtt=87), p_rssi=-61, p_lqi=200, retx=3, ack_fail=1,
                  period_ms=60000)
        self.assertEqual(self.send(n3), "data")
        row = self.db.execute("SELECT parent_addr,parent_id,parent_rssi,parent_lqi,rtt_ms,tx_retx,ack_fail,period_ms,v "
                              "FROM packets WHERE node_id='N3'").fetchone()
        self.assertEqual(row, (0xC270, "N1", -61, 200, 87, 3, 1, 60000, 2))
        self.assertEqual(self.db.execute("SELECT parent_id FROM packets WHERE node_id='N1'").fetchone(), ("GW",))
        # A v1 node behind a new GW: same keys, telemetry null.
        v1 = dict(old_gw(gateway.demo_report(4, 1)), route_hops=None, relay_addr=None,
                  **{key: None for key in NODE_FIELDS})
        self.assertEqual(self.send(v1), "data")
        self.assertEqual(self.db.execute("SELECT v,period_ms,rtt_ms FROM packets WHERE node_id='N4'").fetchone(), (1, None, None))
        self.assertEqual(self.send(dict(v1, rtt_ms=5)), "invalid")  # v1 cannot carry telemetry

    def test_unmeasured_parent_link_is_stored_as_unknown(self):
        # Older firmware sent ZBOSS's 'never measured' placeholders (seen in RF_004).
        self.assertEqual(self.send(dict(gateway.demo_report(1, 1), source_addr=0xC270)), "data")
        n3 = dict(gateway.demo_report(3, 6, parent=0xC270), p_rssi=127, p_lqi=0)
        self.assertEqual(self.send(n3), "data")
        self.assertEqual(self.db.execute("SELECT parent_id,parent_rssi,parent_lqi FROM packets WHERE node_id='N3'")
                         .fetchone(), ("N1", None, None))

    def test_marks_are_stored_and_logged(self):
        stamp = gateway.add_mark(self.db, "TEST", "  tat   N1 ")
        self.assertEqual(stamp, self.db.execute("SELECT received_at FROM annotations").fetchone()[0])
        self.assertIsNone(gateway.add_mark(self.db, "TEST", "   "))
        self.assertEqual(self.db.execute("SELECT run_id,note FROM annotations").fetchall(), [("TEST", "tat N1")])
        logged = [json.loads(x) for x in (gateway.LOG_DIR / "TEST.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(logged[0]["mark"], "tat N1")
        import queue
        marks = queue.Queue()
        marks.put("bat lai N1\n")
        gateway._drain_marks(self.db, "TEST", marks)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM annotations").fetchone()[0], 2)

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
        self.assertEqual(self.send("I (0) boot"), "log")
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
        self.assertEqual(self.send(records[1]), "log")
        tiny = SerialLines(limit=5)
        self.assertEqual(list(tiny.feed(b"abcdef")), [])
        self.assertTrue(list(tiny.feed(b'{"x":1}\n'))[0].startswith("[SERIAL_LINE_TOO_LONG]"))
        self.assertEqual(list(tiny.feed(b"ok\n")), ["ok"])

    def test_console_text_is_logged_not_rejected(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.send("I (30168) WSN_STACK: task=serial min_free_bytes=1120"), "log")
            self.assertEqual(self.send("--- 0x4001975a: software_reset_cpu in ROM"), "log")
            self.assertEqual(self.send("I (1) echo", echo_log=True), "log")
        printed = out.getvalue()
        self.assertNotIn("BO QUA", printed)
        self.assertIn("LOG I (1) echo", printed)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM packets").fetchone()[0], 0)
        self.assertEqual(len((gateway.LOG_DIR / "TEST.jsonl").read_text().splitlines()), 3)

    def test_receive_reconnects_after_port_loss(self):
        from serial import SerialException
        record = (json.dumps(gateway.demo_report(2, 1)) + "\n").encode()

        class FakePort:
            in_waiting = 0  # read(1) returns at once; read(512) delays received_at by up to 1 s
            def __init__(self, chunks):
                self.chunks = list(chunks)
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
            def read(self, size):
                assert size == 1
                if not self.chunks:
                    raise SerialException("device disconnected")
                chunk = self.chunks.pop(0)
                if isinstance(chunk, BaseException):
                    raise chunk
                return chunk

        # Busy port, then a session that dies mid-line (board reset), then a
        # clean session; finally the port never returns and the test ends.
        opens = iter([SerialException("access denied"),
                      FakePort([b"I (0) boot\n", record[:20]]),
                      FakePort([record, KeyboardInterrupt()])])

        def fake_open(port, baud):
            item = next(opens)
            if isinstance(item, Exception):
                raise item
            return item

        with self.assertRaises(KeyboardInterrupt):
            gateway.receive(self.db, "COM_TEST", 115200, "TEST", open_serial=fake_open, retry_seconds=0)
        rows = self.db.execute("SELECT node_id,seq FROM packets").fetchall()
        self.assertEqual(rows, [("N2", 1)])

    def test_migration_preserves_and_backs_up_legacy(self):
        path = Path(self.tmp.name) / "old.db"
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.execute(LEGACY_SQL)
            db.execute("INSERT INTO packets (received_at,run_id,node_id,boot_id,seq,temp_c,demo) VALUES ('2026-12-07T00:00:00+00:00','OLD','N3','B001',1,26.5,1)")
            db.commit()
            gateway.init_db(db)
            self.assertEqual(db.execute("SELECT node_id,boot_id,temp_c,input_schema FROM packets").fetchone(), ("N3","B001",26.5,"legacy"))
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
            gateway.init_db(db)
            self.assertEqual(len(list(Path(self.tmp.name).glob("*.bak"))), 1)
            self.assertEqual(gateway.process_line(db, json.dumps(gateway.demo_report(3,1,"sensor_error")), "NEW", False), "data")
            self.assertIsNone(db.execute("SELECT temp_c FROM packets WHERE run_id='NEW'").fetchone()[0])
        backup = next(Path(self.tmp.name).glob("*.bak"))
        with contextlib.closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM packets").fetchone()[0], 1)
            self.assertNotIn("status", {r[1] for r in db.execute("PRAGMA table_info(packets)")})

    def test_v1_database_gains_telemetry_columns(self):
        with contextlib.closing(sqlite3.connect(":memory:")) as db:
            columns = ", ".join(f"{c} TEXT" for c in gateway.V1_COLUMNS)
            db.execute(f"CREATE TABLE packets (id INTEGER PRIMARY KEY, {columns})")
            db.execute("INSERT INTO packets (received_at,run_id,node_id,boot_id,seq,status,demo,input_schema) "
                       "VALUES ('2026-12-14T00:00:00+00:00','RF_001','N1','1',1,'ok',0,'firmware-v1')")
            db.execute("PRAGMA user_version=1")
            db.commit()
            gateway.init_db(db)
            names = {r[1] for r in db.execute("PRAGMA table_info(packets)")}
            self.assertTrue(set(gateway.V2_COLUMNS) <= names)
            self.assertEqual(db.execute("SELECT node_id,rtt_ms,period_ms FROM packets").fetchone(), ("N1", None, None))
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)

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
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM packets").fetchone()[0], 61)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM annotations").fetchone()[0], 1)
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

    def test_time_series_keeps_every_node_when_timestamps_differ(self):
        import pandas as pd
        start = datetime(2026, 12, 14, tzinfo=timezone.utc)
        rows = []
        for i in range(3):
            for n, offset in ((1, 0.0), (2, 2.3), (3, 4.7)):  # real reports never share a timestamp
                rows.append(dict(received_at=(start + timedelta(seconds=10 * i + offset)).isoformat(),
                                 node_id=f"N{n}", temp_c=25.0 + n + i / 10))
        rows.append(dict(received_at=start.isoformat(), node_id="N4", temp_c=None))
        series = time_series(pd.DataFrame(rows), "temp_c")
        self.assertEqual(series.groupby("node_id").size().to_dict(), {"N1": 3, "N2": 3, "N3": 3})
        self.assertFalse(series["temp_c"].isna().any())
        self.assertTrue(series.groupby("node_id")["received_at"].apply(lambda s: s.is_monotonic_increasing).all())

    def test_sequence_estimate_handles_wrap_and_ambiguity(self):
        self.assertEqual(sequence_span([2**32-2, 0, 1, 1]), 4)
        self.assertEqual(sequence_span([9, 7, 8]), 3)
        self.assertIsNone(sequence_span([0,2**31]))
        self.assertIsNone(sequence_span([2**32]))


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.logs = patch.object(gateway, "LOG_DIR", Path(self.tmp.name) / "logs")
        self.logs.start()
        self.addCleanup(self.logs.stop)
        self.path = Path(self.tmp.name) / "a.db"
        with contextlib.closing(sqlite3.connect(self.path)) as db, contextlib.redirect_stdout(io.StringIO()):
            gateway.init_db(db)
            gateway.create_demo(db, "DEMO_T6", True)
            start = datetime(2026, 12, 15, 8, tzinfo=timezone.utc)
            # 10 reports from N3, seq 3 lost, cumulative retx/ack_fail counters.
            for seq in range(10):
                if seq == 3:
                    continue
                report = gateway.demo_report(3, seq, parent=0, rtt=None if seq == 0 else 40 + seq)
                report.update(retx=seq // 2, ack_fail=1 if seq >= 4 else 0)
                gateway.process_line(db, json.dumps(report), "PDR", False,
                                     (start + timedelta(seconds=10 * seq)).isoformat())
        self.packets, self.events, self.marks = analyze.load(self.path)

    def test_summary_pdr_rtt_and_counters(self):
        summary = analyze.link_summary(self.packets[self.packets["run_id"] == "PDR"]).iloc[0]
        self.assertEqual((summary["tx_window"], summary["rx_unique"], summary["lost"]), (10, 9, 1))
        self.assertEqual(summary["pdr_pct"], 90.0)
        self.assertEqual(summary["rtt_n"], 4)  # seq 2, 4, 6, 8 carry the RTT of a resent report
        self.assertEqual(summary["rtt_max_ms"], 49)
        self.assertEqual((summary["retx"], summary["ack_fail"]), (4, 1))
        self.assertEqual(summary["route"], "N3 -> GW")
        demo = analyze.link_summary(self.packets[self.packets["run_id"] == "DEMO_T6"]).set_index("node")
        self.assertEqual(demo.loc["N3", "route"], "N3 -> N1 -> GW")

    def test_route_disagreement_and_integer_export(self):
        with contextlib.closing(sqlite3.connect(self.path)) as db, contextlib.redirect_stdout(io.StringIO()):
            gateway.process_line(db, json.dumps(dict(gateway.demo_report(1, 1), source_addr=0xC270)), "MISMATCH", False)
            for seq in range(3):
                report = dict(gateway.demo_report(3, seq, parent=0xC270), route_hops=1, relay_addr=0, rssi=-45, lqi=200)
                gateway.process_line(db, json.dumps(report), "MISMATCH", False)
        # Old rows written before the protocol fix keep the 127/0 placeholders.
        with contextlib.closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE packets SET parent_rssi=127, parent_lqi=0 WHERE run_id='MISMATCH'")
            db.commit()
        packets, _, _ = analyze.load(self.path, ["MISMATCH"])
        self.assertTrue(packets["parent_rssi"].isna().all() and packets["parent_lqi"].isna().all())
        packets = packets[packets["node_id"] == "N3"]
        row = analyze.link_summary(packets).iloc[0]
        self.assertEqual((row["route"], row["hops_gw"]), ("N3 -> N1 -> GW", 1))
        self.assertTrue(row["route_check"].startswith("lech: node bao 2 hop qua N1, GW do 1 hop"))
        ok = analyze.link_summary(self.packets[self.packets["run_id"] == "PDR"]).iloc[0]
        self.assertIsNone(ok["route_check"])  # no GW path in this run: nothing to compare
        header, first = packets.to_csv(index=False).splitlines()[:2]
        values = dict(zip(header.split(","), first.split(",")))
        self.assertEqual((values["route_hops"], values["rssi"], values["parent_addr"]), ("1", "-45", "49776"))

    def test_outage_detection_and_recovery_from_marks(self):
        rows = analyze.outages(self.packets, self.events, self.marks).set_index("node")
        self.assertEqual(rows.loc["N4", "detect_s"], 35.0)
        self.assertEqual(rows.loc["N4", "recover_s"], 55.0)
        self.assertEqual((rows.loc["N4", "parent_before"], rows.loc["N4", "parent_after"]), ("N2", "N1"))
        self.assertTrue(pd_isna(rows.loc["N2", "first_rx_after"]))

    def test_gateway_reboot_is_not_a_node_outage(self):
        with contextlib.closing(sqlite3.connect(self.path)) as db, contextlib.redirect_stdout(io.StringIO()):
            for second, uptime in ((95, 400), (130, 35400)):  # GW boot status, then a real timeout
                status = dict(type="status", node_id=3, online=False, received_ms=uptime)
                gateway.process_line(db, json.dumps(status), "PDR", False,
                                     f"2026-12-15T08:0{second // 60}:{second % 60:02d}+00:00")
                if uptime == 400:
                    report = dict(gateway.demo_report(3, 10, parent=0), received_ms=900)
                    gateway.process_line(db, json.dumps(report), "PDR", False, "2026-12-15T08:01:36+00:00")
        rows = analyze.outages(*analyze.load(self.path, ["PDR"]))
        self.assertEqual(list(rows["detect_from_last_rx_s"]), [34.0])

    def test_local_time_window_and_reference_csv(self):
        local = datetime(2026, 12, 15, 8, tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
        self.assertEqual(len(analyze.window(self.packets[self.packets["run_id"] == "PDR"],
                                            str(local + timedelta(seconds=40)), str(local + timedelta(seconds=60)))), 3)
        ref, out = Path(self.tmp.name) / "ref.csv", Path(self.tmp.name) / "t1.csv"
        ref.write_text(f"time,ref_c\n{local},27.0\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            analyze.main(["--db", str(self.path), "t1", "PDR", "--ref-csv", str(ref), "--csv", str(out)])
        import pandas as pd
        self.assertEqual(pd.read_csv(out).loc[0, "n_matched"], 6)  # seq 0..6 without 3, within 60 s

    def test_temperature_against_reference(self):
        part = self.packets[(self.packets["run_id"] == "PDR")]
        table = analyze.temperature_stats(part, ref=27.0).iloc[0]
        self.assertEqual(table["n"], 9)
        self.assertAlmostEqual(table["bias_c"], round(part["temp_c"].mean() - 27.0, 3))
        self.assertGreater(table["std_c"], 0)

    def test_energy_average_current_and_lifetime(self):
        table = analyze.energy_table([10, 60], idle_ma=0.1, per_report={"tx": (80, 20), "active": (20, 80)},
                                     per_poll=(50, 10), poll_s=2, battery_mah=1000, usable=1.0)
        # 10 s: (80*20 + 20*80 + 5*50*10 + 0.1*(10000-150)) / 10000 mA
        self.assertAlmostEqual(table.loc[0, "i_avg_ma"], round((1600 + 1600 + 2500 + 0.1 * 9850) / 10000, 4))
        self.assertGreater(table.loc[1, "lifetime_h"], table.loc[0, "lifetime_h"])
        with self.assertRaises(ValueError):
            analyze.energy_table([0.05], 0.1, {"tx": (80, 100)})

    def test_cli_and_excel_export(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(analyze.main(["--db", str(self.path), "summary", "PDR", "--csv", str(Path(self.tmp.name) / "s.csv")]), 0)
            self.assertEqual(analyze.main(["--db", str(self.path), "export", "DEMO_T6", "--xlsx", str(Path(self.tmp.name) / "o.xlsx")]), 0)
        self.assertIn("pdr_pct", out.getvalue())
        import pandas as pd
        sheets = pd.read_excel(Path(self.tmp.name) / "o.xlsx", sheet_name=None)
        self.assertEqual(set(sheets), {"summary_T2-T5", "temperature_T1", "outages_T6", "packets", "events", "marks"})
        self.assertEqual(len(sheets["packets"]), 61)


def pd_isna(value):
    import pandas as pd
    return pd.isna(value)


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
        self.assertEqual(len(lines), 3)
        records = []
        for line in lines:
            radio = json.loads(line)
            self.assertEqual(len(radio), 17 if radio["v"] == 2 else 10)
            # Test harness supplies only the gateway envelope, never recreates
            # radio fields; for a v1 node the GW adds the telemetry keys as null.
            serial = dict(radio, type="data", online=True, source_addr=0x1003,
                          received_ms=121000, rssi=None, lqi=None,
                          rx_unique=1, rx_duplicate=0, rx_stale=0, route_hops=None, relay_addr=None)
            if radio["v"] == 1:
                serial.update({key: None for key in NODE_FIELDS})
            records.append(parse_record(json.dumps(serial)))
        self.assertEqual(records[0]["temp_c"], 26.5)
        self.assertEqual((records[0]["parent_addr"], records[0]["parent_rssi"], records[0]["rtt_ms"],
                          records[0]["tx_retx"], records[0]["ack_fail"]), (0x1001, -61, 85, 2, 1))
        self.assertIsNone(records[1]["temp_c"])
        self.assertEqual(records[1]["status"], "sensor_error")
        self.assertIsNone(records[1]["parent_addr"])
        self.assertEqual(records[2]["temp_c"], -1.25)
        self.assertIsNone(records[2]["period_ms"])


if __name__ == "__main__":
    unittest.main()
