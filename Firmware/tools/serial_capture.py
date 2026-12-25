#!/usr/bin/env python3
"""Capture validated gateway JSON records, or (--raw) every console line of a
node with the PC time, e.g. the TX/ACK/RETRY/LINK/ROUTE/ENERGY log of a source
or relay for T2/T3/T6/T7. Install pyserial first."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--output", type=Path, help="default gateway.jsonl, or <port>.log with --raw")
    parser.add_argument("--raw", action="store_true",
                        help="keep every line, prefixed with the PC time (ISO 8601, local)")
    args = parser.parse_args()
    if args.output is None:
        args.output = Path(f"{args.port.replace('/', '_')}.log" if args.raw else "gateway.jsonl")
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
            chunk = connection.read(connection.in_waiting or 1)
            if not chunk:
                continue
            pending.extend(chunk)
            while b"\n" in pending:
                line, _, rest = pending.partition(b"\n")
                pending = bytearray(rest)
                if args.raw:
                    text = line.decode("utf-8", errors="replace").rstrip("\r")
                    stamped = f"{datetime.now().isoformat(timespec='milliseconds')} {text}"
                    output.write(stamped + "\n")
                    print(stamped, flush=True)
                    continue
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
