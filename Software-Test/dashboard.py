"""Temperature dashboard for firmware v1 and preserved historical SQLite runs."""
from datetime import datetime, timezone
from contextlib import closing
import io
from pathlib import Path
import sqlite3

import pandas as pd
import streamlit as st

from analyze import clean, export_xlsx, link_summary, outages
from dashboard_logic import NODE_ROLES, node_state, time_series

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "wsn.db"

st.set_page_config(page_title="EE4552 WSN Dashboard", layout="wide")
st.title("Giám sát nhiệt độ tòa nhà – Zigbee Mesh WSN")
st.caption("ESP32-C6 → USB Serial v1 → SQLite · N1/N2 Router, N3/N4 End Device")
if not DB_PATH.exists():
    st.info("Chưa có dữ liệu. Chạy: python gateway.py --demo-failover")
    st.stop()


def load():
    """Read only: migration belongs to the receiver and includes a backup."""
    with closing(sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True)) as db:
        packets = pd.read_sql_query("SELECT * FROM packets ORDER BY id", db)
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        events = (pd.read_sql_query("SELECT * FROM node_events ORDER BY id", db)
                  if "node_events" in tables else pd.DataFrame())
        marks = (pd.read_sql_query("SELECT * FROM annotations ORDER BY id", db)
                 if "annotations" in tables else pd.DataFrame(columns=["id", "received_at", "run_id", "note"]))
    if "status" not in packets:
        packets["status"] = "ok"
        packets["input_schema"] = "legacy"
    for column in ("period_ms", "parent_id", "parent_rssi", "parent_lqi", "tx_retx", "ack_fail", "lqi"):
        if column not in packets:  # DBs written before the T1-T8 update
            packets[column] = None
    return clean(packets), events, marks


def runs_by_recency(packets, events):
    """Run IDs, most recently active first, so a live run is selected by default."""
    frames = [packets[["run_id", "received_at"]]]
    if not events.empty:
        frames.append(events[["run_id", "received_at"]])
    stamps = pd.concat(frames)
    if stamps.empty:
        return []
    latest = stamps.groupby("run_id")["received_at"].max()
    return list(latest.sort_values(ascending=False).index)


df, events, _ = load()
run_ids = runs_by_recency(df, events)
if not run_ids:
    st.info("Chưa có bản tin hoặc trạng thái node.")
    st.stop()

# A run that appears while the page is open is selected automatically when the
# user was following the newest run; an explicitly chosen older run is kept.
known = st.session_state.get("known_runs")
if known is not None and run_ids[0] not in known and st.session_state.get("run_id") in (None, known[0] if known else None):
    st.session_state["run_id"] = run_ids[0]
if st.session_state.get("run_id") not in run_ids:
    st.session_state["run_id"] = run_ids[0]
st.session_state["known_runs"] = run_ids
run_id = st.sidebar.selectbox("Lần thử nghiệm (Run ID)", run_ids, key="run_id",
                              help="Sắp xếp theo thời điểm nhận gần nhất. Run mới tự xuất hiện và được chọn "
                                   "nếu bạn đang xem run mới nhất.")
limit = st.sidebar.number_input("Ngưỡng cảnh báo (°C)", min_value=0.0, max_value=80.0, value=30.0)
timeout = st.sidebar.number_input("Timeout nhận trên PC (giây)", min_value=1, value=35,
                                  help="Tối thiểu; node báo chu kỳ dài hơn được giãn thành 3 × chu kỳ + 5 s, giống GW.")
auto = st.sidebar.toggle("Tự động làm mới", value=True)
interval = st.sidebar.number_input("Chu kỳ làm mới (giây)", min_value=2, max_value=60, value=5, disabled=not auto)
st.sidebar.button("Làm mới ngay", help="Tải lại cả trang, kể cả danh sách Run ID.")


@st.fragment(run_every=interval if auto else None)
def body():
    # Re-read the DB on every (auto) refresh. A fragment may not write to the
    # sidebar, so a new run triggers a full rerun that rebuilds the run list.
    packets, all_events, all_marks = load()
    if set(runs_by_recency(packets, all_events)) - set(st.session_state.get("known_runs", [])):
        st.rerun(scope="app")  # new Run ID: rebuild the sidebar list
    view = packets.loc[packets["run_id"] == run_id].copy()
    ev = all_events.loc[all_events["run_id"] == run_id].copy() if not all_events.empty else all_events.copy()
    marks = all_marks.loc[all_marks["run_id"] == run_id].copy()
    is_demo = bool(view["demo"].any() or (not ev.empty and ev["demo"].any()))
    if is_demo:
        st.warning("DỮ LIỆU GIẢ LẬP: tuyến và failover chỉ là kịch bản, không phải bằng chứng RF. Thời gian dừng ở cuối demo.")
    else:
        st.info("Dữ liệu nhận qua PC. PDR thực nghiệm cần đối chiếu TX log; chưa suy tuyến từ Node ID.")
    if not view.empty and (view["input_schema"] == "legacy").any():
        st.warning("Run legacy: lưu nguyên dữ liệu lịch sử. Nhãn role hiện tại không xác minh topology của demo cũ.")

    alerts = []
    banner = st.empty()  # filled after the node loop, shown above it
    st.subheader("Trạng thái các node")
    st.caption(f"Cập nhật lúc {datetime.now().strftime('%H:%M:%S')}"
               + (f" · tự làm mới mỗi {interval:g} s" if auto else " · tự làm mới đang tắt"))
    all_stamps = list(view["received_at"]) + (list(ev["received_at"]) if not ev.empty else [])
    now = max(datetime.fromisoformat(s) for s in all_stamps) if is_demo else datetime.now(timezone.utc)
    for column, node in zip(st.columns(4), NODE_ROLES):
        node_packets = view.loc[view["node_id"] == node].sort_values(["received_at", "id"])
        node_events = ev.loc[ev["node_id"] == node].sort_values(["received_at", "id"]) if not ev.empty else ev
        last = node_packets.iloc[-1].to_dict() if not node_packets.empty else None
        last_event = node_events.iloc[-1].to_dict() if not node_events.empty else None
        period = last.get("period_ms") if last else None
        node_timeout = max(timeout, 3 * period / 1000 + 5) if period and pd.notna(period) else timeout
        state = node_state(last, last_event, now, node_timeout)
        if not state["online"] and (last or last_event):
            alerts.append(f"{node} OFFLINE (không nhận report > {node_timeout:g} s hoặc GW báo offline)")
        column.markdown(f"**{node}** · {NODE_ROLES[node]}")
        temp = state["temperature"]
        column.metric("Nhiệt độ gần nhất", "--" if temp is None or pd.isna(temp) else f"{temp:.2f} °C")
        column.caption(state["label"])
        if last and last["status"] == "sensor_error":
            column.warning("Lỗi cảm biến; không có nhiệt độ hợp lệ.")
        if state["online"] and temp is not None and pd.notna(temp) and temp > limit:
            column.warning(f"Vượt ngưỡng {limit} °C")
            alerts.append(f"{node} vượt ngưỡng: {temp:.2f} °C > {limit} °C")
        if last and (pd.notna(last["route_hops"]) or pd.notna(last["relay_id"])):
            hops = f"{last['route_hops']:g} hop" if pd.notna(last["route_hops"]) else "? hop"
            relay = last["relay_id"] if pd.notna(last["relay_id"]) else "?"
            source = ("mô phỏng" if is_demo else "legacy" if last.get("input_schema") == "legacy"
                      else "ước lượng từ bảng route GW")
            column.caption(f"{hops} · qua {relay} · {source}")
        else:
            column.caption("Tuyến chưa xác định")
        if last and pd.notna(last.get("rssi")):
            lqi = f" · LQI {last['lqi']:g}" if pd.notna(last.get("lqi")) else ""
            column.caption(f"RSSI chặng cuối {last['rssi']:g} dBm{lqi}")
        if last and pd.notna(last.get("parent_id")):
            link = "".join(f" · {name} {last[key]:g}" for key, name in (("parent_rssi", "RSSI"), ("parent_lqi", "LQI"))
                           if pd.notna(last.get(key)))
            column.caption(f"Node báo next hop: {last['parent_id']}{link}")
        if last and pd.notna(last.get("rtt_ms")):
            column.caption(f"RTT report trước: {last['rtt_ms']:g} ms · chu kỳ {last['period_ms'] / 1000:g} s"
                           if pd.notna(last.get("period_ms")) else f"RTT report trước: {last['rtt_ms']:g} ms")

    if alerts:
        banner.error("**Cảnh báo**\n\n" + "\n".join(f"- {text}" for text in alerts))

    if not view.empty:
        st.subheader("Độ tin cậy, RTT và liên kết theo node")
        st.caption("PDR = report nhận (không trùng) / số report nguồn đã phát trong cửa sổ sequence (từ report đầu đến "
                   "report cuối nhận được, tách theo boot). RTT do node đo trên đồng hồ của chính nó (gửi → ACK), "
                   "không phải độ trễ một chiều. retx/ack_fail: số lần gửi lại / report bỏ cuộc trong cửa sổ. "
                   "Dùng `python analyze.py summary <run>` để xuất cùng bảng.")
        summary = link_summary(view)
        columns = ["node", "period_s", "tx_window", "rx_unique", "lost", "pdr_pct", "rtt_n", "rtt_mean_ms",
                   "rtt_p95_ms", "retx", "ack_fail", "route", "gw_rssi_mean", "parent_rssi_mean", "parent_lqi_mean",
                   "sensor_error"]
        st.dataframe(summary[[c for c in columns if c in summary]], hide_index=True, width="stretch")
        down = outages(view, ev, marks) if not ev.empty else pd.DataFrame()
        if not down.empty:
            st.subheader("Mất node và khôi phục (T6)")
            st.caption("detect_s = lúc GW báo offline − mốc lỗi đã đánh dấu; recover_s = report đầu tiên sau lỗi − mốc "
                       "khôi phục (hoặc mốc lỗi). Đánh dấu bằng cách gõ ghi chú trong cửa sổ receiver.")
            st.dataframe(down.drop(columns=["run_id"]), hide_index=True, width="stretch")

        if is_demo and "firmware-v1" in set(view["input_schema"]):
            for node in ("N3", "N4"):
                part = view.loc[view["node_id"] == node].sort_values(["received_at", "id"])
                if part["relay_id"].nunique() > 1:
                    st.info(f"Kịch bản mô phỏng {node}: " + " → ".join(part["relay_id"].dropna().unique()) +
                            ". Khoảng trống report không phải thời gian rejoin đo được.")

        good = time_series(view.loc[view["status"] == "ok"], "temp_c")
        st.subheader("Nhiệt độ (°C)")
        if not good.empty:
            st.line_chart(good, x="received_at", y="temp_c", color="node_id",
                          x_label="Thời gian nhận (UTC)", y_label="°C")
        else:
            st.info("Chưa có phép đo nhiệt độ hợp lệ trong run này.")
        for field, label in (("rssi", "RSSI chặng cuối vào GW (dBm)"), ("lqi", "LQI chặng cuối vào GW"),
                             ("parent_rssi", "RSSI node ↔ next hop, node tự đo (dBm)"),
                             ("rtt_ms", "RTT ứng dụng do node đo (ms)")):
            if field not in view:  # legacy DBs predate the lqi column
                continue
            measured = time_series(view, field)
            if not measured.empty:
                st.subheader(label)
                st.caption({"rtt_ms": "Mỗi điểm là RTT của report trước đó (gửi → ACK cùng đồng hồ node), gồm cả lần gửi lại cuối.",
                            "parent_rssi": "Từ bảng neighbor của chính node: ED → parent, Router → GW hoặc next hop."}
                           .get(field, "Đo tại GW cho chặng cuối: với node đi qua router, đây là link router → GW, "
                                       "không phải chất lượng toàn tuyến."))
                st.line_chart(measured, x="received_at", y=field, color="node_id")
        st.subheader("Lịch sử report")
        st.dataframe(view.sort_values(["received_at", "id"], ascending=False), hide_index=True, width="stretch")
        left, right = st.columns(2)
        left.download_button("Xuất CSV report", view.to_csv(index=False).encode("utf-8-sig"),
                             f"{run_id}_readings.csv", "text/csv")
        workbook = io.BytesIO()
        export_xlsx(workbook, view, ev, marks)
        right.download_button("Xuất Excel (bảng tổng hợp + dữ liệu thô)", workbook.getvalue(), f"{run_id}.xlsx",
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    if not marks.empty:
        st.subheader("Mốc đánh dấu của người đo")
        st.dataframe(marks[["received_at", "note"]].sort_values("received_at", ascending=False),
                     hide_index=True, width="stretch")

    if not ev.empty:
        st.subheader("Sự kiện trạng thái")
        st.dataframe(ev.sort_values(["received_at", "id"], ascending=False), hide_index=True, width="stretch")
        st.download_button("Xuất CSV trạng thái", ev.to_csv(index=False).encode("utf-8-sig"),
                           f"{run_id}_events.csv", "text/csv")


body()
