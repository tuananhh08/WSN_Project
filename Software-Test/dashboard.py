"""EE4552 - Temperature & Network Metrics Dashboard from SQLite gateway data."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "wsn.db"

NODE_ROLES = {
    "N1": "End Device (Phòng 101)",
    "N2": "Router / Relay chính (Phòng 102)",
    "N3": "End Device (Phòng 201)",
    "N4": "Router / Relay dự phòng (Phòng 202)",
}

st.set_page_config(page_title="EE4552 WSN Dashboard", layout="wide")
st.title("Giám sát nhiệt độ tòa nhà – Zigbee Mesh WSN")
st.caption("EE4552 | Coordinator ESP32-C6 -> USB Serial -> Python -> SQLite -> Streamlit")

if not DB_PATH.exists():
    st.info("Chưa có dữ liệu. Chạy thử: python gateway.py --demo-failover")
    st.stop()

if st.button("Làm mới dữ liệu"):
    st.rerun()

with sqlite3.connect(DB_PATH) as db:
    df = pd.read_sql_query("SELECT * FROM packets ORDER BY id", db)

if df.empty:
    st.warning("Cơ sở dữ liệu đang trống.")
    st.stop()

runs = sorted(df["run_id"].unique())
run_id = st.sidebar.selectbox("Lần thử nghiệm (Run ID)", runs, index=len(runs) - 1)
limit = st.sidebar.number_input("Ngưỡng cảnh báo nhiệt độ (°C)", min_value=0.0, max_value=80.0, value=30.0)
period = st.sidebar.number_input("Chu kỳ gửi dự kiến (giây)", min_value=1, value=10)

view = df.loc[df["run_id"] == run_id].copy()
view["received_at"] = pd.to_datetime(view["received_at"], utc=True)
view.sort_values("received_at", inplace=True)

if view["demo"].any():
    st.warning("DỮ LIỆU GIẢ LẬP (DEMO): Chỉ dùng kiểm thử phần mềm, không dùng làm số liệu báo cáo thực nghiệm.")
else:
    st.success("DỮ LIỆU THỰC TẾ TỪ COORDINATOR ESP32-C6 (USB SERIAL).")

# 1. Hien thi trang thai 4 Node
st.subheader("1. Trạng thái các nút mạng")
cols = st.columns(4)
ref_now = view["received_at"].max().to_pydatetime() if view["demo"].any() else datetime.now(timezone.utc)

for idx, node in enumerate(("N1", "N2", "N3", "N4")):
    part = view.loc[view["node_id"] == node]
    cols[idx].markdown(f"**{node}** – {NODE_ROLES[node]}")
    if part.empty:
        cols[idx].metric("Nhiệt độ", "--")
        cols[idx].caption("Chưa có dữ liệu")
        continue

    last = part.iloc[-1]
    val = last["temp_c"]
    age = (ref_now - last["received_at"].to_pydatetime()).total_seconds()
    is_online = age <= 2.5 * period

    cols[idx].metric("Nhiệt độ", f"{val:.2f} °C")
    route_txt = f"{last['route_hops']} hop (qua {last['relay_id']})" if pd.notna(last["route_hops"]) else "Chưa rõ tuyến"
    if is_online:
        cols[idx].caption(f"🟢 Online | {route_txt}")
    else:
        cols[idx].error(f"🔴 Mất kết nối ({age:.0f}s trước)")

    if val > limit:
        cols[idx].warning(f"⚠️ Vượt ngưỡng {limit}°C")

# 2. Thong ke chi tieu mang (PDR, RTT, RSSI, Reroute T6)
st.subheader("2. Chỉ tiêu đánh giá mạng (Phục vụ báo cáo T2 – T6)")
metrics_rows = []
for node in ("N1", "N2", "N3", "N4"):
    part = view.loc[view["node_id"] == node]
    if part.empty:
        continue
    # Tinh tong goi da phat dua tren seq trong tung phien boot_id
    expected_pkts = 0
    for _, b_df in part.groupby("boot_id"):
        expected_pkts += int(b_df["seq"].max() - b_df["seq"].min() + 1)
    rx_pkts = len(part)
    pdr = (rx_pkts / expected_pkts * 100.0) if expected_pkts > 0 else 0.0
    avg_rtt = part["rtt_ms"].dropna().mean()
    avg_rssi = part["rssi"].dropna().mean()
    routes_used = " -> ".join(part["relay_id"].fillna("?").unique())

    metrics_rows.append({
        "Node ID": node,
        "Gói nhận / Dự kiến": f"{rx_pkts} / {expected_pkts}",
        "PDR (%)": round(pdr, 2),
        "RTT TB (ms)": round(avg_rtt, 1) if pd.notna(avg_rtt) else None,
        "RSSI TB (dBm)": round(avg_rssi, 1) if pd.notna(avg_rssi) else None,
        "Tuyến Relay ghi nhận": routes_used,
    })

st.dataframe(pd.DataFrame(metrics_rows), use_container_width=True, hide_index=True)

# Phat hien su kien chuyen tuyen (Reroute T6)
for node in ("N1", "N3"):
    part = view.loc[view["node_id"] == node].copy()
    if len(part) >= 2 and part["relay_id"].nunique() > 1:
        part["prev_relay"] = part["relay_id"].shift(1)
        part["prev_time"] = part["received_at"].shift(1)
        switches = part[(part["relay_id"] != part["prev_relay"]) & part["prev_relay"].notna()]
        for _, sw in switches.iterrows():
            gap_s = (sw["received_at"] - sw["prev_time"]).total_seconds()
            st.info(
                f"🔄 **Phát hiện tự định tuyến lại (Reroute - T6) trên {node}:** "
                f"Chuyển từ Relay `{sw['prev_relay']}` sang `{sw['relay_id']}` tại gói `seq={sw['seq']}`. "
                f"Khoảng gián đoạn giữa 2 gói liên tiếp: **{gap_s:.1f} giây**."
            )

# 3. Bieu do nhiet do va RTT
col_c1, col_c2 = st.columns(2)
with col_c1:
    st.subheader("3. Biểu đồ nhiệt độ (°C)")
    chart_temp = view.pivot_table(index="received_at", columns="node_id", values="temp_c", aggfunc="mean")
    st.line_chart(chart_temp)

with col_c2:
    st.subheader("4. Biểu đồ độ trễ khứ hồi RTT (ms)")
    chart_rtt = view.pivot_table(index="received_at", columns="node_id", values="rtt_ms", aggfunc="mean")
    st.line_chart(chart_rtt)

# 4. Lich su ban tin & Xuat CSV
st.subheader("5. Nhật ký bản tin chi tiết")
show = view[["received_at", "node_id", "boot_id", "seq", "temp_c", "route_hops", "relay_id", "rssi", "rtt_ms", "run_id", "demo"]]
st.dataframe(show.sort_values("received_at", ascending=False), use_container_width=True)
st.download_button(
    "Xuất dữ liệu CSV thực nghiệm",
    data=show.to_csv(index=False).encode("utf-8-sig"),
    file_name=f"{run_id}_readings.csv",
    mime="text/csv",
)