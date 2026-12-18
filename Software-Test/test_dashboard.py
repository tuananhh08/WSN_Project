"""Execute Streamlit against isolated DBs, without touching the user's wsn.db."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import gateway
from test_gateway import LEGACY_SQL


@unittest.skipUnless(importlib.util.find_spec("streamlit"), "Install requirements.txt for Streamlit UI tests")
class DashboardTests(unittest.TestCase):
    def run_dashboard(self, mode):
        from streamlit.testing.v1 import AppTest
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.db"
            with contextlib.closing(sqlite3.connect(path)) as db, \
                 patch.object(gateway, "LOG_DIR", Path(tmp) / "logs"), \
                 contextlib.redirect_stdout(io.StringIO()):
                if mode == "legacy":
                    db.execute(LEGACY_SQL)
                    db.execute("INSERT INTO packets (received_at,run_id,node_id,boot_id,seq,temp_c,demo) VALUES ('2026-12-07T00:00:00+00:00','OLD','N3','B001',1,26.5,1)")
                    db.commit()
                else:
                    gateway.init_db(db)
                    if mode == "demo":
                        gateway.create_demo(db, "DEMO", True)
                    elif mode == "status":
                        gateway.process_line(db, json.dumps(dict(type="status", node_id=1, online=False, received_ms=1)), "STATUS", False)
                    else:
                        gateway.process_line(db, json.dumps(gateway.demo_report(3,1,"sensor_error")), "ERROR", False)
            source = Path(__file__).with_name("dashboard.py").read_text(encoding="utf-8")
            source = source.replace('DB_PATH = ROOT / "wsn.db"', f'DB_PATH = Path({str(path)!r})')
            app = AppTest.from_string(source, default_timeout=30).run()
            self.assertEqual(len(app.exception), 0, [str(e) for e in app.exception])
            self.assertEqual(len(app.metric), 4)
            if mode in ("demo", "error"):
                self.assertEqual(app.metric[2].value, "--")
                self.assertTrue(any("Lỗi cảm biến" in x.value for x in app.warning))
            if mode == "status":
                self.assertTrue(any(x.value == "Offline" for x in app.caption))
            if mode == "legacy":
                self.assertEqual(app.metric[2].value, "26.50 °C")

    def test_new_run_is_listed_and_followed(self):
        from streamlit.testing.v1 import AppTest
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.db"

            def add(run, node):
                with contextlib.closing(sqlite3.connect(path)) as db, \
                     patch.object(gateway, "LOG_DIR", Path(tmp) / "logs"), contextlib.redirect_stdout(io.StringIO()):
                    gateway.init_db(db)
                    gateway.process_line(db, json.dumps(gateway.demo_report(node, 1)), run, False)
            add("RF_002", 1)
            source = Path(__file__).with_name("dashboard.py").read_text(encoding="utf-8")
            source = source.replace('DB_PATH = ROOT / "wsn.db"', f'DB_PATH = Path({str(path)!r})')
            app = AppTest.from_string(source, default_timeout=30).run()
            self.assertEqual(app.selectbox[0].value, "RF_002")
            add("RF_003", 2)
            app.run()
            self.assertEqual(app.selectbox[0].options, ["RF_003", "RF_002"])
            self.assertEqual(app.selectbox[0].value, "RF_003")
            # An older run chosen on purpose is kept when another run starts.
            app.selectbox[0].select("RF_002").run()
            add("RF_004", 3)
            app.run()
            self.assertEqual(app.selectbox[0].options[0], "RF_004")
            self.assertEqual(app.selectbox[0].value, "RF_002")

    def test_demo(self):
        self.run_dashboard("demo")

    def test_sensor_error(self):
        self.run_dashboard("error")

    def test_status_only(self):
        self.run_dashboard("status")

    def test_legacy_db_without_migration(self):
        self.run_dashboard("legacy")


if __name__ == "__main__":
    unittest.main()
