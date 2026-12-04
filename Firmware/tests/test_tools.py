"""Exercise per-node build isolation and chunked Serial reads without hardware."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]


class ToolTests(unittest.TestCase):
    def test_node_profiles_and_default_action(self):
        for node in ("gw", "n1", "n2", "n3", "n4"):
            run = subprocess.run([sys.executable, str(ROOT / "tools/build.py"), node, "--dry-run"],
                                 capture_output=True, text=True, check=True)
            self.assertIn(str(ROOT / "build" / node / "sdkconfig"), run.stdout)
            self.assertIn(f"config/{node}.defaults", run.stdout)
            self.assertIn("'build'", run.stdout)

    def test_capture_split_and_invalid_records(self):
        spec = importlib.util.spec_from_file_location("capture", ROOT / "tools/serial_capture.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeSerial:
            def __init__(self, **kwargs):
                self.is_open = False
                self.reads = iter([b'I (0) boot\n{"ty', b'pe":"status","node_id":1,',
                                   b'"online":true}\n{broken}\n[]\n',
                                   b'{"type":"data","temperature":null}\n'])

            def open(self):
                if self.is_open:
                    raise RuntimeError("port already open")
                self.is_open = True

            def __enter__(self):
                if not self.is_open:
                    self.open()
                return self

            def __exit__(self, *args):
                self.is_open = False

            def read(self, length):
                try:
                    return next(self.reads)
                except StopIteration:
                    raise KeyboardInterrupt

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.jsonl"
            with patch.dict(sys.modules, {"serial": types.SimpleNamespace(Serial=FakeSerial)}), \
                 patch.object(sys, "argv", ["capture", "FAKE", "--output", str(path)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(KeyboardInterrupt):
                    module.main()
            records = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(len(records), 2)
            self.assertEqual(records[0]["type"], "status")
            self.assertIsNone(records[1]["temperature"])


if __name__ == "__main__":
    unittest.main()
