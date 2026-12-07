#!/usr/bin/env python3
"""Build each physical node with an isolated sdkconfig and build directory."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("node", choices=["gw", "n1", "n2", "n3", "n4"])
    parser.add_argument("actions", nargs="*", help="build, menuconfig, flash, monitor, size, erase-flash, clean")
    parser.add_argument("--port", help="Serial device, e.g. /dev/cu.usbmodem... or COM5")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    args.actions = args.actions or ["build"]
    allowed = {"build", "menuconfig", "flash", "monitor", "size", "erase-flash", "clean"}
    if any(action not in allowed for action in args.actions):
        parser.error("Unsupported action; choose: " + ", ".join(sorted(allowed)))
    root = Path(__file__).resolve().parents[1]
    idf = None
    if os.environ.get("IDF_PATH"):
        candidate = Path(os.environ["IDF_PATH"]) / "tools" / "idf.py"
        if candidate.is_file():
            idf = str(candidate)
    if not idf:
        idf = shutil.which("idf.py")
    if not idf and not args.dry_run:
        parser.error("ESP-IDF not active. Run its export script / open ESP-IDF terminal first.")
    build = root / "build" / args.node
    # Windows installers expose idf.py.exe on PATH; it is not Python source.
    launcher = [idf] if idf and Path(idf).suffix.lower() == ".exe" else [sys.executable, idf or "idf.py"]
    command = launcher + ["-B", str(build),
               "-DIDF_TARGET=esp32c6", "-DSDKCONFIG=" + str(build / "sdkconfig"),
               "-DSDKCONFIG_DEFAULTS=sdkconfig.defaults;config/" + args.node + ".defaults"]
    if args.port:
        command += ["-p", args.port]
    command += args.actions
    print("Node:", args.node, "| directory:", build, flush=True)
    if args.dry_run:
        print(repr(command))
        return 0
    build.mkdir(parents=True, exist_ok=True)
    return subprocess.call(command, cwd=root)


if __name__ == "__main__":
    raise SystemExit(main())
