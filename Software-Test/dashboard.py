"""Temperature dashboard for firmware v1 and preserved historical SQLite runs."""
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path
import sqlite3

import pandas as pd
import streamlit as st

from dashboard_logic import NODE_ROLES, node_state, sequence_span

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "wsn.db"

st.set_page_config(page_title="EE4552 WSN Dashboard", layout="wide")
st.title("Giám sát nhiệt độ tòa nhà – Zigbee Mesh WSN")
st.caption("ESP32-C6 → USB Serial v1 → SQLite · N1/N2 Router, N3/N4 End Device")
if not DB_PATH.exists():
    st.info("Chưa có dữ liệu. Chạy: python gateway.py --demo-failover")
    st.stop()

# Read only: migration belongs to the receiver and includes a backup.
with closing(sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True)) as db:
    df = pd.read_sql_query("SELECT * FROM packets ORDER BY id", db)
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    events = pd.read_sql_query("SELECT * FROM node_events ORDER BY id", db) if "node_events" in tables else pd.DataFrame()

if "status" not in df:
    df["status"] = "ok"
    df["input_schema"] = "legacy"
run_ids = set(df["run_id"]) | (set(events["run_id"]) if not events.empty else set())
if not run_ids:
    st.info("Chưa có bản tin hoặc trạng thái node.")
    st.stop()
st.button("Làm mới dữ liệu")
st.caption("Bấm Làm mới để cập nhật dữ liệu và timeout Online/Offline.")
run_id = st.sidebar.selectbox("Lần thử nghiệm (Run ID)", sorted(run_ids), index=len(run_ids) - 1)
limit = st.sidebar.number_input("Ngưỡng cảnh báo (°C)", min_value=0.0, max_value=80.0, value=30.0)
timeout = st.sidebar.number_input("Timeout nhận trên PC (giây)", min_value=1, value=35,
                                  help="Khớp cấu hình firmware; tăng khi report period tăng. Mặc định report 10 s, timeout 35 s.")
view = df.loc[df["run_id"] == run_id].copy()
ev = events.loc[events["run_id"] == run_id].copy() if not events.empty else events.copy()
is_demo = bool(view["demo"].any() or (not ev.empty and ev["demo"].any()))
if is_demo:
    st.warning("DỮ LIỆU GIẢ LẬP: tuyến và failover chỉ là kịch bản, không phải bằng chứng RF. Thời gian dừng ở cuối demo.")
else:
    st.info("Dữ liệu nhận qua PC. PDR thực nghiệm cần đối chiếu TX log; chưa suy tuyến từ Node ID.")
if not view.empty and (view["input_schema"] == "legacy").any():
    st.warning("Run legacy: lưu nguyên dữ liệu lịch sử. Nhãn role hiện tại không xác minh topology của demo cũ.")

st.subheader("Trạng thái các node")
all_stamps = list(view["received_at"]) + (list(ev["received_at"]) if not ev.empty else [])
now = max(datetime.fromisoformat(s) for s in all_stamps) if is_demo else datetime.now(timezone.utc)
for column, node in zip(st.columns(4), NODE_ROLES):
    packets = view.loc[view["node_id"] == node].sort_values(["received_at", "id"])
    node_events = ev.loc[ev["node_id"] == node].sort_values(["received_at", "id"]) if not ev.empty else ev
    last = packets.iloc[-1].to_dict() if not packets.empty else None
    last_event = node_events.iloc[-1].to_dict() if not node_events.empty else None
    state = node_state(last, last_event, now, timeout)
    column.markdown(f"**{node}** · {NODE_ROLES[node]}")
    temp = state["temperature"]
    column.metric("Nhiệt độ gần nhất", "--" if temp is None or pd.isna(temp) else f"{temp:.2f} °C")
    column.caption(state["label"])
    if last and last["status"] == "sensor_error":
        column.warning("Lỗi cảm biến; không có nhiệt độ hợp lệ.")
    if state["online"] and temp is not None and pd.notna(temp) and temp > limit:
        column.warning(f"Vượt ngưỡng {limit} °C")
    if last and pd.notna(last["route_hops"]):
        column.caption(f"{last['route_hops']:g} hop · qua {last['relay_id']} · " + ("mô phỏng" if is_demo else "legacy"))
    else:
        column.caption("Tuyến chưa được đo")

if not view.empty:
    st.subheader("Bản tin nhận và khoảng sequence quan sát")
    st.caption("Tỷ lệ dưới đây không phải PDR thực nghiệm: không biết mất gói ở hai đầu cửa sổ. Tách boot, xử lý wrap uint32; span mơ hồ để trống. Sensor_error vẫn là report nhận thành công.")
    rows = []
    for node, part in view.groupby("node_id"):
        spans = [sequence_span(boot["seq"]) for _, boot in part.groupby("boot_id")]
        span = sum(spans) if all(x is not None for x in spans) else None
        received = len(part.drop_duplicates(["boot_id", "seq"]))
        rows.append({"Node": node, "Report nhận": received,
                     "Lỗi cảm biến": int((part["status"] == "sensor_error").sum()),
                     "Khoảng sequence": span,
                     "Nhận / khoảng sequence (%)": round(received / span * 100, 2) if span else None})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    if is_demo and "firmware-v1" in set(view["input_schema"]):
        for node in ("N3", "N4"):
            part = view.loc[view["node_id"] == node].sort_values(["received_at", "id"])
            if part["relay_id"].nunique() > 1:
                st.info(f"Kịch bản mô phỏng {node}: " + " → ".join(part["relay_id"].dropna().unique()) +
                        ". Khoảng trống report không phải thời gian rejoin đo được.")

    good = view.loc[(view["status"] == "ok") & view["temp_c"].notna()].copy()
    st.subheader("Nhiệt độ (°C)")
    if not good.empty:
        good["received_at"] = pd.to_datetime(good["received_at"], utc=True)
        st.line_chart(good.pivot_table(index="received_at", columns="node_id", values="temp_c", aggfunc="mean"))
    else:
        st.info("Chưa có phép đo nhiệt độ hợp lệ trong run này.")
    for field, label in (("rssi", "RSSI (dBm)"), ("rtt_ms", "RTT (ms)")):
        measured = view.loc[view[field].notna()].copy()
        if not measured.empty:
            st.subheader(label)
            st.caption("Metadata legacy/nguồn đo được cung cấp; không phải chất lượng toàn tuyến hoặc phép trừ hai uptime.")
            measured["received_at"] = pd.to_datetime(measured["received_at"], utc=True)
            st.line_chart(measured.pivot_table(index="received_at", columns="node_id", values=field, aggfunc="mean"))
    st.subheader("Lịch sử report")
    st.dataframe(view.sort_values(["received_at", "id"], ascending=False), hide_index=True, use_container_width=True)
    st.download_button("Xuất CSV report", view.to_csv(index=False).encode("utf-8-sig"),
                       f"{run_id}_readings.csv", "text/csv")

if not ev.empty:
    st.subheader("Sự kiện trạng thái")
    st.dataframe(ev.sort_values(["received_at", "id"], ascending=False), hide_index=True, use_container_width=True)
    st.download_button("Xuất CSV trạng thái", ev.to_csv(index=False).encode("utf-8-sig"),
                       f"{run_id}_events.csv", "text/csv")
