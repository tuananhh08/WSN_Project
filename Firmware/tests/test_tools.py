"""Exercise per-node build isolation and chunked Serial reads without hardware."""
import ast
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
    def test_windows_idf_launcher(self):
        spec = importlib.util.spec_from_file_location("build_tool", ROOT / "tools/build.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for executable in ("C:/tools/idf.py.exe", "C:/tools/idf.py"):
            with patch.dict(module.os.environ, {}, clear=True), \
                 patch.object(module.shutil, "which", return_value=executable), \
                 patch.object(module.subprocess, "call", return_value=0) as call, \
                 patch.object(Path, "mkdir"), \
                 patch.object(sys, "argv", ["build.py", "gw"]), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(module.main(), 0)
                command = call.call_args.args[0]
                prefix = [executable] if executable.endswith(".exe") else [sys.executable, executable]
                self.assertEqual(command[:len(prefix)], prefix)
                self.assertEqual(command[len(prefix)], "-B")

    def test_active_idf_script_precedes_path_launcher(self):
        spec = importlib.util.spec_from_file_location("build_tool", ROOT / "tools/build.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "tools" / "idf.py"
            script.parent.mkdir()
            script.write_text("# test script", encoding="utf-8")
            with patch.dict(module.os.environ, {"IDF_PATH": tmp}, clear=True), \
                 patch.object(module.shutil, "which", return_value="C:/other/idf.py.exe"), \
                 patch.object(module.subprocess, "call", return_value=0) as call, \
                 patch.object(Path, "mkdir"), \
                 patch.object(sys, "argv", ["build.py", "n3"]), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(module.main(), 0)
                self.assertEqual(call.call_args.args[0][:2], [sys.executable, str(script)])

    def test_node_profiles_and_default_action(self):
        for node in ("gw", "n1", "n2", "n3", "n4"):
            run = subprocess.run([sys.executable, str(ROOT / "tools/build.py"), node, "--dry-run"],
                                 capture_output=True, text=True, check=True)
            command = ast.literal_eval(run.stdout.splitlines()[-1])
            self.assertIn("-DSDKCONFIG=" + str(ROOT / "build" / node / "sdkconfig"), command)
            self.assertIn(f"-DSDKCONFIG_DEFAULTS=sdkconfig.defaults;config/{node}.defaults", command)
            self.assertEqual(command[-1], "build")

    def test_experiment_variants_get_their_own_build_directory(self):
        run = subprocess.run([sys.executable, str(ROOT / "tools/build.py"), "n3", "--sleepy", "--report-ms", "60000",
                              "build", "flash", "--port", "COM8", "--dry-run"], capture_output=True, text=True, check=True)
        command = ast.literal_eval(run.stdout.splitlines()[-1])
        build = ROOT / "build" / "n3-r60000-sleepy"
        self.assertIn("-DSDKCONFIG=" + str(build / "sdkconfig"), command)
        self.assertIn("-DSDKCONFIG_DEFAULTS=sdkconfig.defaults;config/n3.defaults;config/sleepy.defaults;"
                      + str(build / "variant.defaults"), command)
        self.assertEqual(command[-2:], ["build", "flash"])
        self.assertIn("CONFIG_WSN_REPORT_INTERVAL_MS=60000", run.stdout)
        self.assertIn("CONFIG_WSN_SAMPLE_INTERVAL_MS=60000", run.stdout)
        for bad in (["n1", "--sleepy"], ["n3", "--report-ms", "500"], ["n3", "--set", "bad name=1"]):
            with self.subTest(bad=bad):
                failed = subprocess.run([sys.executable, str(ROOT / "tools/build.py"), *bad, "--dry-run"],
                                        capture_output=True, text=True)
                self.assertEqual(failed.returncode, 2)

    def test_raw_capture_keeps_every_line_with_pc_time(self):
        spec = importlib.util.spec_from_file_location("capture", ROOT / "tools/serial_capture.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeSerial:
            in_waiting = 0

            def __init__(self, **kwargs):
                self.reads = iter([b"I (10) ZIGBEE: TX node=3 seq=1\r\nW (20) ZIG", b"BEE: RETRY\n"])

            def open(self):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, length):
                try:
                    return next(self.reads)
                except StopIteration:
                    raise KeyboardInterrupt
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "n3.log"
            with patch.dict(sys.modules, {"serial": types.SimpleNamespace(Serial=FakeSerial)}), \
                 patch.object(sys, "argv", ["capture", "COM8", "--raw", "--output", str(path)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(KeyboardInterrupt):
                    module.main()
            lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].endswith(" I (10) ZIGBEE: TX node=3 seq=1"))
        self.assertTrue(lines[1].endswith(" W (20) ZIGBEE: RETRY"))

    def test_capture_split_and_invalid_records(self):
        spec = importlib.util.spec_from_file_location("capture", ROOT / "tools/serial_capture.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeSerial:
            in_waiting = 0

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
