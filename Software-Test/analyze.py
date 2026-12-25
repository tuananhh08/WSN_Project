"""Tables for the T1-T8 report from wsn.db (read only).

    python analyze.py summary RUN [RUN ...]           T2/T3/T4/T5/T8: PDR, RTT, retx, RSSI/LQI, route
    python analyze.py t1 RUN --ref 26.4               T1: error/repeatability vs a reference
    python analyze.py t1 RUN --ref-csv ref.csv        (columns: time, ref_c; local time)
    python analyze.py t6 RUN                          T6: detection / outage / recovery times
    python analyze.py energy --period 10 60 ...       T7: average current and lifetime
    python analyze.py export RUN [RUN ...] --xlsx out.xlsx   all tables + raw data

Every table can also be saved with --csv FILE. Times use the PC clock
(received_at); RTT is measured on the source node's own clock, so no clock
synchronisation is assumed and RTT/2 is never reported as one-way latency.
"""
import argparse
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import sys

import pandas as pd

from dashboard_logic import sequence_span

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "wsn.db"


def load(db_path, run_ids=None):
    """(packets, events, marks) for the given runs, read only."""
    with closing(sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        packets = pd.read_sql_query("SELECT * FROM packets ORDER BY id", db)
        events = pd.read_sql_query("SELECT * FROM node_events ORDER BY id", db) if "node_events" in tables else pd.DataFrame()
        marks = pd.read_sql_query("SELECT * FROM annotations ORDER BY id", db) if "annotations" in tables else pd.DataFrame()
    if run_ids:
        packets = packets[packets["run_id"].isin(run_ids)]
        events = events[events["run_id"].isin(run_ids)] if not events.empty else events
        marks = marks[marks["run_id"].isin(run_ids)] if not marks.empty else marks
    return clean(packets).reset_index(drop=True), events.reset_index(drop=True), marks.reset_index(drop=True)


INT_COLUMNS = ("route_hops", "rssi", "lqi", "rtt_ms", "period_ms", "parent_addr", "parent_rssi", "parent_lqi",
               "tx_retx", "ack_fail")


def clean(packets):
    """Whole-number columns as nullable integers (CSV shows 1, not 1.0), and the
    ZBOSS 'never measured' parent link (rssi 127, lqi 0) stored by older firmware as unknown."""
    packets = packets.copy()
    for column in INT_COLUMNS:
        if column in packets:
            packets[column] = pd.to_numeric(packets[column], errors="coerce").round().astype("Int64")
    if "parent_rssi" in packets:
        placeholder = packets["parent_rssi"].eq(127).fillna(False)
        packets.loc[placeholder, "parent_rssi"] = pd.NA
        if "parent_lqi" in packets:
            packets.loc[placeholder & packets["parent_lqi"].eq(0).fillna(False), "parent_lqi"] = pd.NA
    return packets


def _times(frame):
    frame = frame.copy()
    if not frame.empty:
        frame["t"] = pd.to_datetime(frame["received_at"], utc=True, format="ISO8601")
    else:
        frame["t"] = pd.Series(dtype="datetime64[ns, UTC]")
    return frame


def window(frame, since=None, until=None):
    """Keep rows received in [since, until]; naive times are the PC's local time."""
    frame = _times(frame)
    for bound, keep in ((since, lambda t, b: t >= b), (until, lambda t, b: t <= b)):
        if bound is None:
            continue
        b = pd.Timestamp(bound)
        if b.tzinfo is None:
            b = b.tz_localize(datetime.now().astimezone().tzinfo)
        frame = frame[keep(frame["t"], b.tz_convert("UTC"))]
    return frame


def _counter_delta(part, column):
    """Increase of a cumulative per-boot counter inside the window."""
    if column not in part or part[column].isna().all():
        return None
    total = 0
    for _, boot in part.dropna(subset=[column]).groupby("boot_id"):
        values = boot.sort_values("seq")[column]
        total += int(values.iloc[-1] - values.iloc[0])
    return total


def _route(part):
    """Most frequent node-reported path, e.g. N3 -> N1 -> GW."""
    if "parent_id" not in part or part["parent_id"].isna().all():
        if part["relay_id"].notna().any():
            relay = part["relay_id"].mode().iloc[0]
            return f"{part['node_id'].iloc[0]} -> {relay}" + ("" if relay == "GW" else " -> GW") + " (GW uoc luong)"
        return None
    parent = part["parent_id"].dropna().mode().iloc[0]
    node = part["node_id"].iloc[0]
    return f"{node} -> GW" if parent == "GW" else f"{node} -> {parent} -> GW"


def _route_check(part, hops_gw):
    """Does the node-reported path agree with the GW's? 'ok', 'lech: ...' or None.
    A disagreement (e.g. RF_004: N3 named N1 as parent while the GW heard N3
    directly) must be resolved from the node's LINK log before it is used for T3."""
    if "parent_id" not in part or part["parent_id"].isna().all() or hops_gw is None:
        return None
    parent = part["parent_id"].dropna().mode().iloc[0]
    node_hops = 1 if parent == "GW" else 2
    if node_hops == hops_gw:
        return "ok"
    unmeasured = "parent_rssi" in part and part["parent_rssi"].isna().all()
    return (f"lech: node bao {node_hops} hop qua {parent}, GW do {hops_gw} hop"
            + ("; lien ket toi parent chua tung do (muc parent cu)" if unmeasured else ""))


def link_summary(packets):
    """One row per (run, node): reliability, RTT, retransmissions, link quality, route."""
    rows = []
    packets = _times(packets)
    for (run, node), part in packets.groupby(["run_id", "node_id"]):
        unique = part.drop_duplicates(["boot_id", "seq"])
        spans = [sequence_span(boot["seq"]) for _, boot in unique.groupby("boot_id")]
        span = sum(spans) if spans and all(x is not None for x in spans) else None
        received = len(unique)
        rtt = part["rtt_ms"]
        if "tx_retx" in part:
            # rtt_ms belongs to the previous report; if that one was resent, its ACK may answer an earlier copy.
            resent = part.sort_values("seq").groupby("boot_id")["tx_retx"].diff().gt(0).fillna(False)
            rtt = rtt[~resent.reindex(part.index)]
        rtt = rtt.dropna().astype(float)
        row = {
            "run_id": run, "node": node,
            "period_s": (part["period_ms"].dropna().mode().iloc[0] / 1000
                         if "period_ms" in part and part["period_ms"].notna().any() else None),
            "duration_min": round((part["t"].max() - part["t"].min()).total_seconds() / 60, 1),
            "boots": unique["boot_id"].nunique(),
            "tx_window": span, "rx_unique": received,
            "lost": None if span is None else span - received,
            "pdr_pct": round(100 * received / span, 2) if span else None,
            "sensor_error": int((part["status"] == "sensor_error").sum()),
            "rtt_n": len(rtt),
            "rtt_mean_ms": round(rtt.mean(), 1) if len(rtt) else None,
            "rtt_median_ms": round(rtt.median(), 1) if len(rtt) else None,
            "rtt_p95_ms": round(rtt.quantile(0.95), 1) if len(rtt) else None,
            "rtt_max_ms": rtt.max() if len(rtt) else None,
            "retx": _counter_delta(part, "tx_retx"),
            "ack_fail": _counter_delta(part, "ack_fail"),
            "route": _route(part),
            "hops_gw": part["route_hops"].dropna().mode().iloc[0] if part["route_hops"].notna().any() else None,
        }
        row["route_check"] = _route_check(part, row["hops_gw"])
        for column, label in (("rssi", "gw_rssi"), ("lqi", "gw_lqi"), ("parent_rssi", "parent_rssi"), ("parent_lqi", "parent_lqi")):
            values = part[column].dropna().astype(float) if column in part else pd.Series(dtype=float)
            row[f"{label}_mean"] = round(values.mean(), 1) if len(values) else None
            row[f"{label}_min"] = values.min() if len(values) else None
        rows.append(row)
    return pd.DataFrame(rows)


def temperature_stats(packets, ref=None, ref_table=None, tolerance_s=60):
    """T1: per node mean/std (repeatability) and error against a reference.

    ref: one reference value for the whole window; ref_table: DataFrame with
    columns t (UTC) and ref_c, matched to the nearest report within tolerance.
    """
    good = _times(packets[packets["status"] == "ok"].dropna(subset=["temp_c"]))
    rows = []
    for (run, node), part in good.groupby(["run_id", "node_id"]):
        part = part.sort_values("t")
        if ref_table is not None:
            matched = pd.merge_asof(part, ref_table.sort_values("t"), on="t", direction="nearest",
                                    tolerance=timedelta(seconds=tolerance_s)).dropna(subset=["ref_c"])
            error = matched["temp_c"] - matched["ref_c"]
            reference = matched["ref_c"].mean() if len(matched) else None
        elif ref is not None:
            error = part["temp_c"] - ref
            reference = ref
        else:
            error, reference = pd.Series(dtype=float), None
        temps = part["temp_c"]
        rows.append({
            "run_id": run, "node": node, "n": len(temps),
            "mean_c": round(temps.mean(), 3), "std_c": round(temps.std(ddof=1), 3) if len(temps) > 1 else None,
            "min_c": temps.min(), "max_c": temps.max(),
            "ref_c": None if reference is None else round(reference, 3),
            "n_matched": len(error),
            "bias_c": round(error.mean(), 3) if len(error) else None,
            "mae_c": round(error.abs().mean(), 3) if len(error) else None,
            "max_abs_err_c": round(error.abs().max(), 3) if len(error) else None,
        })
    return pd.DataFrame(rows)


def outages(packets, events, marks=None):
    """T6: one row per offline event, with the operator markers around it.

    fault mark  = latest marker between (last report - 1 period) and the offline event
    restore mark = latest marker between the offline event and the first report after it
    """
    packets = _times(packets)
    events = _times(events) if events is not None and not events.empty else _times(pd.DataFrame(columns=["received_at"]))
    marks = _times(marks) if marks is not None and not marks.empty else _times(pd.DataFrame(columns=["received_at", "note"]))
    rows = []
    offline = events[(events.get("event_type") == "status") & (events.get("online") == 0)] if not events.empty else events
    for _, event in offline.iterrows():
        run, node, t_off = event["run_id"], event["node_id"], event["t"]
        mine = packets[(packets["run_id"] == run) & (packets["node_id"] == node)]
        before, after = mine[mine["t"] < t_off], mine[mine["t"] > t_off]
        if before.empty:
            continue  # boot-time "offline" of a node that never reported
        last = before.sort_values("t").iloc[-1]
        if float(event["received_ms"]) < float(last["received_ms"]):
            continue  # GW uptime went back: the GW rebooted, the node did not fail
        first = after.sort_values("t").iloc[0] if not after.empty else None
        value = last.get("period_ms")
        period = timedelta(seconds=10 if value is None or pd.isna(value) else float(value) / 1000)
        run_marks = marks[marks["run_id"] == run] if not marks.empty else marks
        fault = run_marks[(run_marks["t"] > last["t"] - period) & (run_marks["t"] <= t_off)]
        fault = fault.sort_values("t").iloc[-1] if not fault.empty else None
        restore = None
        if first is not None:
            restore = run_marks[(run_marks["t"] > t_off) & (run_marks["t"] <= first["t"])]
            restore = restore.sort_values("t").iloc[-1] if not restore.empty else None

        def seconds(a, b):
            return round((a - b).total_seconds(), 1)
        rows.append({
            "run_id": run, "node": node,
            "last_rx": last["t"], "offline_at": t_off,
            "first_rx_after": None if first is None else first["t"],
            "fault_mark": None if fault is None else fault["note"],
            "detect_s": seconds(t_off, fault["t"]) if fault is not None else None,
            "detect_from_last_rx_s": seconds(t_off, last["t"]),
            "data_gap_s": None if first is None else seconds(first["t"], last["t"]),
            "restore_mark": None if restore is None else restore["note"],
            "recover_s": (None if first is None else
                          seconds(first["t"], restore["t"]) if restore is not None else
                          seconds(first["t"], fault["t"]) if fault is not None else None),
            "parent_before": last.get("parent_id"),
            "parent_after": None if first is None else first.get("parent_id"),
            "rebooted": None if first is None else first["boot_id"] != last["boot_id"],
        })
    return pd.DataFrame(rows)


def energy_table(periods_s, idle_ma, per_report, per_poll=None, poll_s=None, battery_mah=None, usable=0.8):
    """T7: average current from measured state currents.

    per_report: {state: (mA, ms)} charge spent once per report (wake, sample, TX, wait ACK...).
    per_poll: (mA, ms) spent at each poll of a sleepy End Device, every poll_s seconds.
    idle_ma: current for the remaining time (light sleep, or RX-on for an always-on ED).
    I_avg = sum(I_state * t_state) / period; lifetime = usable capacity / I_avg.
    """
    rows = []
    for period in periods_s:
        period_ms = period * 1000.0
        charge = sum(ma * ms for ma, ms in per_report.values())  # mA*ms per period
        busy = sum(ms for _, ms in per_report.values())
        if per_poll and poll_s:
            polls = period / poll_s
            charge += polls * per_poll[0] * per_poll[1]
            busy += polls * per_poll[1]
        if busy > period_ms:
            raise ValueError(f"States last {busy:.0f} ms, longer than the {period} s period")
        charge += idle_ma * (period_ms - busy)
        average = charge / period_ms
        row = {"period_s": period, "active_ms_per_period": round(busy, 1),
               "duty_cycle_pct": round(100 * busy / period_ms, 3), "i_avg_ma": round(average, 4)}
        if battery_mah:
            hours = battery_mah * usable / average
            row.update(lifetime_h=round(hours, 1), lifetime_days=round(hours / 24, 1))
        rows.append(row)
    return pd.DataFrame(rows)


def _state(text):
    """'tx=80@12' -> ('tx', (80.0, 12.0)): current in mA, duration in ms."""
    name, _, value = text.partition("=")
    current, _, duration = value.partition("@")
    if not name or not current or not duration:
        raise argparse.ArgumentTypeError(f"expected NAME=mA@ms, got {text!r}")
    return name, (float(current), float(duration))


def _show(table, csv=None, title=None):
    if title:
        print(f"\n== {title} ==")
    if table.empty:
        print("(khong co du lieu)")
    else:
        with pd.option_context("display.max_columns", None, "display.width", 200):
            print(table.to_string(index=False))
    if csv:
        table.to_csv(csv, index=False, encoding="utf-8-sig")
        print(f"Da luu {csv}")


def export_xlsx(path, packets, events, marks):
    """Every table of the report plus the raw rows, one sheet each."""
    def plain(frame):  # Excel has no time zones
        frame = frame.copy()
        for column in frame.columns:
            if isinstance(frame[column].dtype, pd.DatetimeTZDtype):
                frame[column] = frame[column].dt.tz_convert(None)
        return frame.drop(columns=["t"], errors="ignore")
    with pd.ExcelWriter(path) as writer:
        plain(link_summary(packets)).to_excel(writer, sheet_name="summary_T2-T5", index=False)
        plain(temperature_stats(packets)).to_excel(writer, sheet_name="temperature_T1", index=False)
        plain(outages(packets, events, marks)).to_excel(writer, sheet_name="outages_T6", index=False)
        plain(packets).to_excel(writer, sheet_name="packets", index=False)
        plain(events).to_excel(writer, sheet_name="events", index=False)
        plain(marks).to_excel(writer, sheet_name="marks", index=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    sub = parser.add_subparsers(dest="command", required=True)

    def runs(p, many=True):
        p.add_argument("runs", nargs="+" if many else 1, metavar="RUN")
        p.add_argument("--since", help="local time, e.g. '2026-12-15 14:05'")
        p.add_argument("--until")
        p.add_argument("--node", action="append", help="N1..N4, repeatable")
        p.add_argument("--csv", type=Path)
    runs(sub.add_parser("summary", help="T2-T5/T8 reliability, RTT, link and route per node"))
    t1 = sub.add_parser("t1", help="T1 temperature error/repeatability")
    runs(t1)
    t1.add_argument("--ref", type=float, help="reference temperature for the whole window (degC)")
    t1.add_argument("--ref-csv", type=Path, help="CSV with columns time (local) and ref_c")
    t1.add_argument("--tolerance-s", type=float, default=60)
    runs(sub.add_parser("t6", help="T6 fault detection and recovery"))
    ex = sub.add_parser("export", help="all tables and raw rows to Excel")
    runs(ex)
    ex.add_argument("--xlsx", type=Path, required=True)
    en = sub.add_parser("energy", help="T7 average current and lifetime from measured currents")
    en.add_argument("--period", type=float, nargs="+", required=True, help="report periods to compare (s)")
    en.add_argument("--idle-ma", type=float, required=True, help="sleep current, or RX-on current for an always-on ED")
    en.add_argument("--report", type=_state, action="append", default=[], metavar="STATE=mA@ms",
                    help="state per report, e.g. --report active=25@40 --report tx=80@15 --report rx=75@60")
    en.add_argument("--poll", type=_state, metavar="poll=mA@ms", help="charge per poll of a sleepy ED")
    en.add_argument("--poll-s", type=float, help="poll interval (s)")
    en.add_argument("--battery-mah", type=float)
    en.add_argument("--usable", type=float, default=0.8, help="usable fraction of the capacity (default 0.8)")
    en.add_argument("--csv", type=Path)
    args = parser.parse_args(argv)

    if args.command == "energy":
        table = energy_table(args.period, args.idle_ma, dict(args.report),
                             args.poll[1] if args.poll else None, args.poll_s, args.battery_mah, args.usable)
        _show(table, args.csv, "T7 - dong trung binh va tuoi tho uoc tinh")
        return 0
    if not args.db.exists():
        parser.error(f"{args.db} chua ton tai; chay gateway.py truoc")
    packets, events, marks = load(args.db, args.runs)
    if packets.empty and events.empty:
        parser.error("Khong co du lieu cho run: " + ", ".join(args.runs))
    packets = window(packets, args.since, args.until)
    events = window(events, args.since, args.until) if not events.empty else events
    if args.node:
        packets = packets[packets["node_id"].isin(args.node)]
        events = events[events["node_id"].isin(args.node)] if not events.empty else events
    if args.command == "summary":
        _show(link_summary(packets), args.csv, "Do tin cay, RTT, gui lai, chat luong lien ket, tuyen")
        print("pdr_pct = rx_unique / tx_window; tx_window = khoang seq_num tu ban tin dau den cuoi nhan duoc (moi boot).")
        print("rtt = RTT ung dung do tai node (gui -> ACK, cung dong ho); khong phai do tre mot chieu; bo cac report phai gui lai.")
    elif args.command == "t1":
        ref_table = None
        if args.ref_csv:
            ref_table = pd.read_csv(args.ref_csv)
            ref_table["t"] = pd.to_datetime(ref_table["time"])
            if ref_table["t"].dt.tz is None:
                ref_table["t"] = ref_table["t"].dt.tz_localize(datetime.now().astimezone().tzinfo)
            ref_table["t"] = ref_table["t"].dt.tz_convert("UTC")
            ref_table = ref_table[["t", "ref_c"]]
        _show(temperature_stats(packets, args.ref, ref_table, args.tolerance_s), args.csv, "T1 - sai so va do lap lai")
        print("bias = trung binh(T_node - T_ref); std = do lap lai (do lech chuan mau).")
    elif args.command == "t6":
        _show(outages(packets, events, marks), args.csv, "T6 - phat hien va phuc hoi")
        if not marks.empty:
            _show(marks[["received_at", "note"]], None, "Moc da danh dau")
        print("detect_s = offline_at - moc loi; recover_s = goi dau tien sau loi - moc khoi phuc (hoac moc loi).")
    elif args.command == "export":
        export_xlsx(args.xlsx, packets, events, marks)
        print(f"Da xuat {args.xlsx}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
