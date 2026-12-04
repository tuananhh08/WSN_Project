#!/usr/bin/env python3
"""Capture validated gateway JSON records. Install pyserial first."""
import argparse
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--output", type=Path, default=Path("gateway.jsonl"))
    args = parser.parse_args()
    try:
        import serial
    except ImportError:
        parser.error("Install pyserial: python -m pip install pyserial")
    # Opening with DTR/RTS false avoids intentionally resetting the gateway.
    connection = serial.Serial(port=None, baudrate=args.baud, timeout=1)
    connection.dtr = False
    connection.rts = False
    connection.port = args.port
    connection.open()
    with connection, args.output.open("a", encoding="utf-8", buffering=1) as output:
        pending = bytearray()
        while True:
            chunk = connection.read(512)
            if not chunk:
                continue
            pending.extend(chunk)
            while b"\n" in pending:
                line, _, rest = pending.partition(b"\n")
                pending = bytearray(rest)
                try:
                    record = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if not isinstance(record, dict) or record.get("type") not in ("data", "status"):
                    continue
                encoded = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
                output.write(encoded + "\n")
                print(encoded, flush=True)
            if len(pending) > 4096:
                pending.clear()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
