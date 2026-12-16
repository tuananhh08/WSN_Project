#!/usr/bin/env python3
"""Build each physical node with an isolated sdkconfig and build directory.

Experiment variants (T4/T7) get their own build directory, so a variant never
reuses the sdkconfig of the plain profile:
    python tools/build.py n3 --report-ms 60000 build flash --port COM8
    python tools/build.py n3 --sleepy --poll-ms 3000 build
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ACTIONS = {"build", "menuconfig", "flash", "monitor", "size", "erase-flash", "clean"}
END_DEVICES = {"n3", "n4"}


def variant(args):
    """(build directory name, extra sdkconfig lines) for the chosen options."""
    lines, parts = [], []
    if args.report_ms is not None:
        if not 2000 <= args.report_ms <= 600000:
            raise ValueError("--report-ms must be in 2000..600000")
        lines.append(f"CONFIG_WSN_REPORT_INTERVAL_MS={args.report_ms}")
        # One sample per report unless --sample-ms says otherwise: no extra
        # wake-ups in energy runs, and never a sample older than one period.
        lines.append(f"CONFIG_WSN_SAMPLE_INTERVAL_MS={min(args.sample_ms or args.report_ms, args.report_ms)}")
        parts.append(f"r{args.report_ms}")
    if args.sample_ms is not None:
        if not 1000 <= args.sample_ms <= 600000:
            raise ValueError("--sample-ms must be in 1000..600000")
        if args.report_ms is None:
            lines.append(f"CONFIG_WSN_SAMPLE_INTERVAL_MS={args.sample_ms}")
        parts.append(f"s{args.sample_ms}")
    if args.sleepy or args.poll_ms is not None:
        if args.node not in END_DEVICES:
            raise ValueError("--sleepy/--poll-ms apply to End Devices n3/n4 only")
    if args.poll_ms is not None:
        if not 250 <= args.poll_ms <= 60000:
            raise ValueError("--poll-ms must be in 250..60000")
        lines.append(f"CONFIG_WSN_ED_POLL_MS={args.poll_ms}")
        parts.append(f"p{args.poll_ms}")
    if args.sleepy:
        parts.append("sleepy")
    for item in args.set or []:
        key, sep, value = item.partition("=")
        key = key if key.startswith("CONFIG_") else "CONFIG_" + key
        if not sep or not re.fullmatch(r"CONFIG_[A-Z0-9_]+", key) or "\n" in value:
            raise ValueError(f"--set expects NAME=VALUE, got {item!r}")
        lines.append(f"{key}={value}")
        parts.append(re.sub(r"[^a-z0-9]+", "", (key[7:] + value).lower())[:24])
    name = "-".join([args.node, *parts])
    return name, lines


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("node", choices=["gw", "n1", "n2", "n3", "n4"])
    parser.add_argument("actions", nargs="*", help="build, menuconfig, flash, monitor, size, erase-flash, clean")
    parser.add_argument("--port", help="Serial device, e.g. /dev/cu.usbmodem... or COM5")
    parser.add_argument("--report-ms", type=int, help="Variant: report period in ms (T4/T7)")
    parser.add_argument("--sample-ms", type=int, help="Variant: sample period in ms")
    parser.add_argument("--sleepy", action="store_true", help="Variant: sleepy End Device with light sleep (T7)")
    parser.add_argument("--poll-ms", type=int, help="Variant: End Device poll interval in ms")
    parser.add_argument("--set", action="append", metavar="NAME=VALUE",
                        help="Variant: any other Kconfig value, e.g. --set WSN_ACK_RETRIES=0")
    parser.add_argument("--dry-run", action="store_true")
    # Intermixed: options may come before or after the actions.
    args = parser.parse_intermixed_args()
    args.actions = args.actions or ["build"]
    if any(action not in ACTIONS for action in args.actions):
        parser.error("Unsupported action; choose: " + ", ".join(sorted(ACTIONS)))
    try:
        name, extra = variant(args)
    except ValueError as exc:
        parser.error(str(exc))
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
    build = root / "build" / name
    defaults = ["sdkconfig.defaults", "config/" + args.node + ".defaults"]
    if args.sleepy:
        defaults.append("config/sleepy.defaults")
    if extra:
        defaults.append(str(build / "variant.defaults"))
    # Windows installers expose idf.py.exe on PATH; it is not Python source.
    launcher = [idf] if idf and Path(idf).suffix.lower() == ".exe" else [sys.executable, idf or "idf.py"]
    command = launcher + ["-B", str(build),
               "-DIDF_TARGET=esp32c6", "-DSDKCONFIG=" + str(build / "sdkconfig"),
               "-DSDKCONFIG_DEFAULTS=" + ";".join(defaults)]
    if args.port:
        command += ["-p", args.port]
    command += args.actions
    print("Node:", args.node, "| directory:", build, flush=True)
    if extra:
        print("Variant settings:", ", ".join(extra), flush=True)
    if args.dry_run:
        print(repr(command))
        return 0
    build.mkdir(parents=True, exist_ok=True)
    if extra:
        text = "\n".join(extra) + "\n"
        path = build / "variant.defaults"
        if path.exists() and path.read_text(encoding="utf-8") != text and (build / "sdkconfig").exists():
            # Defaults only seed a new sdkconfig; never silently keep stale values.
            (build / "sdkconfig").unlink()
        path.write_text(text, encoding="utf-8")
    return subprocess.call(command, cwd=root)


if __name__ == "__main__":
    raise SystemExit(main())
