"""EE4552 - Temperature & Network Metrics Dashboard (Firmware JSON v1 compatible)."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import time

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "wsn.db"

NODE_IDS = (1, 2, 3, 4)
NODE_LABELS = {1: "N1", 2: "N2", 3: "N3", 4: "N4"}
NODE_ROLES = {
    1: "Router",
    2: "Router",
    3: "End Device",
    4: "End Device",
}
NODE_ROOMS = {
    1: "Router (N1)",
    2: "Router (N2)",
    3: "End Device (N3)",
    4: "End Device (N4)",
}
OFFLINE_TIMEOUT_S = 40.0


def _u32_newer(a: int, b: int) -> bool:
    distance = (int(a) - int(b)) & 0xFFFFFFFF
    return distance != 0 and distance < 0x80000000


def _select_latest_packet(node_df: pd.DataFrame) -> pd.Series:
    """Pick the newest sample using (boot_id, seq_num) with RFC1982 wrap safety so out-of-order frames do not overwrite newer samples."""
    best = node_df.iloc[0]
    for idx in range(1, len(node_df)):
        cand = node_df.iloc[idx]
        b_cur, b_cand = int(best["boot_id"]), int(cand["boot_id"])
        if b_cand != b_cur:
            if _u32_newer(b_cand, b_cur):
                best = cand
        else:
            s_cur, s_cand = int(best["seq_num"]), int(cand["seq_num"])
            if _u32_newer(s_cand, s_cur):
                best = cand
    return best


def _table_exists(db: sqlite3.Connection, name: str) -> bool:
    row = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


st.set_page_config(page_title="EE4552 WSN Dashboard", layout="wide")
st.title("Giám sát nhiệt độ tòa nhà – Zigbee Mesh WSN")
st.caption("EE4552 | Coordinator ESP32-C6 (JSON v1) -> USB Serial -> Python Gateway -> SQLite -> Streamlit")

if not DB_PATH.exists():
    st.info("Chưa có dữ liệu. Chạy thử: `python gateway.py --demo` hoặc `python gateway.py --demo-failover`")
    st.stop()

with sqlite3.connect(DB_PATH) as db:
    packets_df = (
        pd.read_sql_query("SELECT * FROM packets ORDER BY id", db)
        if _table_exists(db, "packets")
        else pd.DataFrame()
    )
    status_df = (
        pd.read_sql_query("SELECT * FROM status_events ORDER BY id", db)
        if _table_exists(db, "status_events")
        else pd.DataFrame()
    )
    states_df = (
        pd.read_sql_query("SELECT * FROM node_states", db)
        if _table_exists(db, "node_states")
        else pd.DataFrame()
    )

if not packets_df.empty and "seq_num" not in packets_df.columns:
    st.error("Cơ sở dữ liệu `wsn.db` đang ở schema cũ (v0). Hãy chạy `python gateway.py --demo` để tự động nâng cấp sang JSON v1.")
    st.stop()

all_runs = sorted(
    set(packets_df["run_id"].unique() if not packets_df.empty else [])
    | set(status_df["run_id"].unique() if not status_df.empty else [])
)

if not all_runs:
    st.warning("Cơ sở dữ liệu đang trống.")
    st.stop()

run_id = st.sidebar.selectbox("Lần thử nghiệm (Run ID)", all_runs, index=len(all_runs) - 1)
limit = st.sidebar.number_input("Ngưỡng cảnh báo nhiệt độ (°C)", min_value=-40.0, max_value=125.0, value=30.0)
offline_timeout = st.sidebar.number_input(
    "Ngưỡng tự báo Offline (giây)", min_value=5.0, max_value=300.0, value=OFFLINE_TIMEOUT_S, step=5.0
)
auto_refresh = st.sidebar.checkbox("Tự động làm mới (5 giây)", value=False)
if st.button("Làm mới dữ liệu"):
    st.rerun()

view = packets_df.loc[packets_df["run_id"] == run_id].copy() if not packets_df.empty else pd.DataFrame()
status_view = status_df.loc[status_df["run_id"] == run_id].copy() if not status_df.empty else pd.DataFrame()
states_view = states_df.loc[states_df["run_id"] == run_id].copy() if not states_df.empty else pd.DataFrame()

if not view.empty:
    view["received_at"] = pd.to_datetime(view["received_at"], utc=True)
    view.sort_values(["received_at", "id"], inplace=True)

if not status_view.empty:
    status_view["received_at"] = pd.to_datetime(status_view["received_at"], utc=True)
    status_view.sort_values(["received_at", "id"], inplace=True)

is_demo = bool(
    (not view.empty and view["demo"].any())
    or (not status_view.empty and status_view["demo"].any())
)

if is_demo:
    st.warning("DỮ LIỆU GIẢ LẬP (DEMO JSON v1): Chỉ dùng kiểm thử phần mềm, không dùng làm số liệu báo cáo thực nghiệm.")
    candidates = []
    if not view.empty:
        candidates.append(view["received_at"].max().to_pydatetime())
    if not status_view.empty:
        candidates.append(status_view["received_at"].max().to_pydatetime())
    ref_now = max(candidates) if candidates else datetime.now(timezone.utc)
else:
    st.success("DỮ LIỆU THỰC TẾ TỪ COORDINATOR ESP32-C6 (USB SERIAL – JSON v1).")
    ref_now = datetime.now(timezone.utc)

# 1. Hien thi trang thai 4 Node (N1/N2 Router, N3/N4 End Device)
st.subheader("1. Trạng thái các nút mạng")
cols = st.columns(4)

for idx, nid in enumerate(NODE_IDS):
    label = NODE_LABELS[nid]
    role = NODE_ROLES[nid]
    cols[idx].markdown(f"**{label}** – {role} (`node_id={nid}`)")

    n_packets = view.loc[view["node_id"] == nid] if not view.empty else pd.DataFrame()
    n_status = status_view.loc[status_view["node_id"] == nid] if not status_view.empty else pd.DataFrame()
    n_state = states_view.loc[states_view["node_id"] == nid] if not states_view.empty else pd.DataFrame()

    # Determine last_seen_at from packets and online=true status events
    seen_times = []
    if not n_packets.empty:
        seen_times.append(n_packets["received_at"].max().to_pydatetime())
    if not n_status.empty:
        online_events = n_status.loc[n_status["online"] == 1]
        if not online_events.empty:
            seen_times.append(online_events["received_at"].max().to_pydatetime())

    if not seen_times and n_packets.empty:
        cols[idx].metric("Nhiệt độ", "--")
        if not n_status.empty and int(n_status.iloc[-1]["online"]) == 0:
            cols[idx].error("🔴 Offline (Chưa nhận dữ liệu)")
        else:
            cols[idx].caption("Chưa có dữ liệu")
        continue

    last_seen_dt = max(seen_times)
    age_s = max(0.0, (ref_now - last_seen_dt).total_seconds())

    # Check if an explicit Offline event (from Gateway status or >40s timeout) occurred at/after last_seen_dt
    explicit_offline = False
    offline_source = None
    if not n_status.empty:
        last_ev = n_status.iloc[-1]
        if int(last_ev["online"]) == 0 and last_ev["received_at"].to_pydatetime() >= last_seen_dt:
            explicit_offline = True
            offline_source = last_ev.get("source", "gateway")
    elif not n_state.empty and int(n_state.iloc[-1]["online"]) == 0:
        explicit_offline = True
        offline_source = n_state.iloc[-1].get("offline_reason", "gateway")

    timed_out = age_s > offline_timeout
    is_online = (not explicit_offline) and (not timed_out)

    # Latest sample rendering (temperature can be null when status == 'sensor_error')
    if n_packets.empty:
        cols[idx].metric("Nhiệt độ", "--")
        meta_txt = "Đã join, chờ bản tin data"
        sensor_err = False
        temp_val = None
    else:
        latest_pkt = _select_latest_packet(n_packets)
        sensor_err = latest_pkt["status"] == "sensor_error" or pd.isna(latest_pkt["temperature"])
        temp_val = None if sensor_err else float(latest_pkt["temperature"])
        if sensor_err:
            cols[idx].metric("Nhiệt độ", "Lỗi cảm biến")
        else:
            cols[idx].metric("Nhiệt độ", f"{temp_val:.2f} °C")

        addr_val = latest_pkt.get("source_addr")
        addr_txt = f"0x{int(addr_val):04X}" if pd.notna(addr_val) else "N/A"
        meta_txt = f"addr={addr_txt} | boot={int(latest_pkt['boot_id'])}, seq={int(latest_pkt['seq_num'])}"

    if is_online:
        cols[idx].caption(f"🟢 Online ({age_s:.0f}s trước) | {meta_txt}")
    else:
        if timed_out or offline_source == "timeout_40s":
            cols[idx].error(f"🔴 Offline – Quá {offline_timeout:.0f}s ({age_s:.0f}s trước)")
        else:
            cols[idx].error(f"🔴 Offline – Gateway báo mất kết nối ({age_s:.0f}s trước)")

    if sensor_err:
        cols[idx].warning("⚠️ Lỗi đọc SHT40 (`status=sensor_error`, `temperature=null`)")
    elif temp_val is not None and temp_val > limit:
        cols[idx].warning(f"⚠️ Vượt ngưỡng {limit:.1f} °C")

# 2. Chi tieu danh gia mang theo Firmware JSON v1
st.subheader("2. Chỉ tiêu đánh giá mạng (Theo phiên Boot & Sequence JSON v1)")
metrics_rows = []
for nid in NODE_IDS:
    label = NODE_LABELS[nid]
    role = NODE_ROLES[nid]
    part = view.loc[view["node_id"] == nid] if not view.empty else pd.DataFrame()
    n_status = status_view.loc[status_view["node_id"] == nid] if not status_view.empty else pd.DataFrame()

    if part.empty:
        metrics_rows.append({
            "Node": f"{label} ({nid})",
            "Vai trò": role,
            "Số phiên Boot": 0,
            "Gói nhận / Ước tính": "0 / 0",
            "PDR ước tính (%)": None,
            "Mẫu OK / Lỗi SHT40": "0 / 0",
            "GW rx_unique / dup / stale": "--",
            "Địa chỉ NWK": "--",
        })
        continue

    expected_pkts = 0
    rx_pkts = 0
    gw_unique_sum = 0
    gw_dup_sum = 0
    gw_stale_sum = 0
    for _, b_df in part.groupby("boot_id"):
        rx_pkts += int(b_df["seq_num"].nunique())
        expected_pkts += int(b_df["seq_num"].max() - b_df["seq_num"].min() + 1)
        if b_df["rx_unique"].notna().any():
            gw_unique_sum += int(b_df["rx_unique"].dropna().max())
        if b_df["rx_duplicate"].notna().any():
            gw_dup_sum += int(b_df["rx_duplicate"].dropna().max())
        if b_df["rx_stale"].notna().any():
            gw_stale_sum += int(b_df["rx_stale"].dropna().max())

    pdr = (rx_pkts / expected_pkts * 100.0) if expected_pkts > 0 else 0.0
    ok_cnt = int((part["status"] == "ok").sum())
    err_cnt = int((part["status"] == "sensor_error").sum())
    latest_pkt = _select_latest_packet(part)
    addr_val = latest_pkt.get("source_addr")
    addr_txt = f"0x{int(addr_val):04X}" if pd.notna(addr_val) else "N/A"

    metrics_rows.append({
        "Node": f"{label} ({nid})",
        "Vai trò": role,
        "Số phiên Boot": int(part["boot_id"].nunique()),
        "Gói nhận / Ước tính": f"{rx_pkts} / {expected_pkts}",
        "PDR ước tính (%)": round(pdr, 2),
        "Mẫu OK / Lỗi SHT40": f"{ok_cnt} / {err_cnt}",
        "GW rx_unique / dup / stale": f"{gw_unique_sum} / {gw_dup_sum} / {gw_stale_sum}",
        "Địa chỉ NWK": addr_txt,
    })

st.dataframe(pd.DataFrame(metrics_rows), use_container_width=True, hide_index=True)
st.caption(
    "Lưu ý theo đặc tả Firmware v1: `hop_count`, `rssi`, `lqi` trong JSON Serial bằng `null`; "
    "PDR chuẩn xác trong báo cáo cần đối chiếu thêm với log `TX` tại node nguồn."
)

# 3. Bieu do nhiet do va Sequence
if not view.empty:
    view["node_label"] = view["node_id"].map(lambda x: f"{NODE_LABELS.get(x, x)} ({NODE_ROLES.get(x, '?')})")
    col_c1, col_c2 = st.columns(2)
    with col_c1:
        st.subheader("3. Biểu đồ nhiệt độ (°C)")
        valid_temp = view.dropna(subset=["temperature"])
        if not valid_temp.empty:
            chart_temp = valid_temp.pivot_table(
                index="received_at", columns="node_label", values="temperature", aggfunc="mean"
            )
            st.line_chart(chart_temp)
        else:
            st.info("Chưa có mẫu nhiệt độ hợp lệ (`status='ok'`).")

    with col_c2:
        st.subheader("4. Tiến trình Sequence Number (`seq_num`)")
        chart_seq = view.pivot_table(
            index="received_at", columns="node_label", values="seq_num", aggfunc="max"
        )
        st.line_chart(chart_seq)

# 4. Nhat ky su kien trang thai (status & timeout >40s)
if not status_view.empty:
    with st.expander("Nhật ký sự kiện Online / Offline (`type='status'` & Timeout >40s)", expanded=False):
        st_display = status_view.copy()
        st_display["node"] = st_display["node_id"].map(lambda x: f"{NODE_LABELS.get(x, x)} ({NODE_ROLES.get(x, '?')})")
        st_display["state"] = st_display["online"].map(lambda x: "ONLINE" if int(x) == 1 else "OFFLINE")
        st.dataframe(
            st_display[["received_at", "node_id", "node", "state", "source", "received_ms", "run_id", "demo"]].sort_values(
                "received_at", ascending=False
            ),
            use_container_width=True,
            hide_index=True,
        )

# 5. Lich su ban tin chi tiet & Xuat CSV
st.subheader("5. Nhật ký bản tin dữ liệu (`type='data'`)")
if not view.empty:
    view["role"] = view["node_id"].map(NODE_ROLES)
    cols_show = [
        "received_at",
        "node_id",
        "role",
        "boot_id",
        "seq_num",
        "timestamp_ms",
        "temperature",
        "status",
        "source_addr",
        "received_ms",
        "rx_unique",
        "rx_duplicate",
        "rx_stale",
        "hop_count",
        "rssi",
        "lqi",
        "run_id",
        "demo",
    ]
    show = view[cols_show].sort_values("received_at", ascending=False)
    st.dataframe(show, use_container_width=True, hide_index=True)
    st.download_button(
        "Xuất dữ liệu CSV thực nghiệm",
        data=show.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"{run_id}_readings.csv",
        mime="text/csv",
    )
else:
    st.info("Chưa có bản tin `type='data'` trong lần chạy này.")

if auto_refresh:
    time.sleep(5)
    st.rerun()
