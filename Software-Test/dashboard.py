"""EE4552 - Temperature, Topology & T1-T8 Evaluation Dashboard (Firmware JSON v1 compatible)."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import time

import pandas as pd
import streamlit as st

from evaluate_tests import (
    calculate_t7_energy,
    evaluate_network_pdr_rtt,
    evaluate_t1_accuracy,
    evaluate_t6_recovery,
    evaluate_topology_proof,
)
from gateway import (
    NODE_IDS,
    NODE_LABELS,
    NODE_ROLES,
    OFFLINE_TIMEOUT_S,
    init_db,
)
from node_logger import ingest_node_line

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "wsn.db"


def _u32_newer(a: int, b: int) -> bool:
    distance = (int(a) - int(b)) & 0xFFFFFFFF
    return distance != 0 and distance < 0x80000000


def _select_latest_packet(node_df: pd.DataFrame) -> pd.Series:
    """Pick the newest sample using (boot_id, seq_num) with RFC1982 wrap safety."""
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
st.caption("EE4552 | Coordinator ESP32-C6 (JSON v1) -> USB Serial -> Python Gateway -> SQLite -> Streamlit (Hỗ trợ T1–T8)")

if not DB_PATH.exists():
    st.info("Chưa có dữ liệu. Chạy thử: `python gateway.py --demo` hoặc `python gateway.py --demo-failover`")
    st.stop()

with sqlite3.connect(DB_PATH) as db:
    init_db(db)
    packets_df = pd.read_sql_query("SELECT * FROM packets ORDER BY id", db) if _table_exists(db, "packets") else pd.DataFrame()
    status_df = pd.read_sql_query("SELECT * FROM status_events ORDER BY id", db) if _table_exists(db, "status_events") else pd.DataFrame()
    states_df = pd.read_sql_query("SELECT * FROM node_states", db) if _table_exists(db, "node_states") else pd.DataFrame()
    tx_df = pd.read_sql_query("SELECT * FROM source_tx_logs ORDER BY id", db) if _table_exists(db, "source_tx_logs") else pd.DataFrame()

all_runs = sorted(
    set(packets_df["run_id"].unique() if not packets_df.empty else [])
    | set(status_df["run_id"].unique() if not status_df.empty else [])
)

if not all_runs:
    st.warning("Cơ sở dữ liệu đang trống.")
    st.stop()

run_id = st.sidebar.selectbox("Lần thử nghiệm (Run ID)", all_runs, index=len(all_runs) - 1)
limit = st.sidebar.number_input("Ngưỡng cảnh báo nhiệt độ (°C)", min_value=-40.0, max_value=125.0, value=30.0)
report_period = st.sidebar.selectbox("Chu kỳ gửi cấu hình (giây)", options=[10, 60, 300], index=0)
default_timeout = OFFLINE_TIMEOUT_S if report_period == 10 else float(round(report_period * 3.35, 0))
offline_timeout = st.sidebar.number_input(
    "Ngưỡng tự báo Offline (giây)", min_value=5.0, max_value=1200.0, value=default_timeout, step=5.0
)
auto_refresh = st.sidebar.checkbox("Tự động làm mới (5 giây)", value=False)
if st.button("Làm mới dữ liệu"):
    st.rerun()

view = packets_df.loc[packets_df["run_id"] == run_id].copy() if not packets_df.empty else pd.DataFrame()
status_view = status_df.loc[status_df["run_id"] == run_id].copy() if not status_df.empty else pd.DataFrame()
states_view = states_df.loc[states_df["run_id"] == run_id].copy() if not states_df.empty else pd.DataFrame()
tx_view = tx_df.loc[tx_df["run_id"] == run_id].copy() if not tx_df.empty else pd.DataFrame()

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

# 2. Chi tieu danh gia mang (PDR, RTT, RSSI/LQI, Topology 2-hop)
st.subheader("2. Chỉ tiêu đánh giá mạng (Phục vụ T2, T3, T4, T5, T8)")
with sqlite3.connect(DB_PATH) as db:
    net_eval = evaluate_network_pdr_rtt(db, run_id)
    topo_proof = evaluate_topology_proof(db, run_id)
    t6_incidents = evaluate_t6_recovery(db, run_id)

if net_eval:
    eval_df = pd.DataFrame(net_eval).rename(columns={
        "node": "Nút mạng",
        "rx_unique_pc": "Gói nhận (PC)",
        "seq_span_est": "Khoảng Seq",
        "pdr_seq_est_pct": "PDR ước tính (%)",
        "tx_attempted_src": "Gói TX nguồn",
        "pdr_true_rf_pct": "PDR thực RF (%)",
        "plr_pct": "PLR (%)",
        "rtt_mean_ms": "RTT TB (ms)",
        "rtt_p95_ms": "RTT P95 (ms)",
        "rtt_max_ms": "RTT Max (ms)",
        "ack_timeouts": "ACK Timeout",
        "rssi_mean_dbm": "RSSI TB (dBm)",
        "lqi_mean": "LQI TB",
    })
    eval_cols = [
        "Nút mạng",
        "Gói nhận (PC)",
        "Gói TX nguồn",
        "PDR thực RF (%)",
        "PDR ước tính (%)",
        "PLR (%)",
        "RTT TB (ms)",
        "RTT P95 (ms)",
        "RTT Max (ms)",
        "ACK Timeout",
        "RSSI TB (dBm)",
        "LQI TB",
    ]
    st.dataframe(eval_df[eval_cols], use_container_width=True, hide_index=True)
st.caption(
    "Mục tiêu đề bài (R5): **PDR 1-hop ≥ 98%**, **PDR 2-hop ≥ 95%**, **RTT 2-hop ≤ 1000 ms**. "
    "Chạy kèm `node_logger.py` hoặc import file log node nguồn ở mục 6 để có **PDR thực RF** và **RTT** chính xác."
)

# Hien thi bang chung 2-hop (LINK & ROUTE)
if topo_proof["routes"] or topo_proof["links"]:
    with st.expander("Minh chứng Topology 1-hop / 2-hop từ bảng Neighbor (`LINK`) & Routing (`ROUTE`)", expanded=True):
        c_rt, c_lk = st.columns(2)
        with c_rt:
            st.markdown("**Bảng định tuyến (`ROUTE` – chứng minh chuyển tiếp ≥2 hop)**")
            if topo_proof["routes"]:
                st.dataframe(pd.DataFrame(topo_proof["routes"]), use_container_width=True, hide_index=True)
            else:
                st.info("Chưa ghi nhận bản tin ROUTE.")
        with c_lk:
            st.markdown("**Bảng láng giềng (`LINK` – Parent, RSSI, LQI)**")
            if topo_proof["links"]:
                st.dataframe(pd.DataFrame(topo_proof["links"]), use_container_width=True, hide_index=True)
            else:
                st.info("Chưa ghi nhận bản tin LINK.")

# 3. Bieu do nhiet do va RTT / Sequence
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
        ack_rows = tx_view.loc[(tx_view["event_type"] == "ACK") & tx_view["rtt_ms"].notna()].copy() if not tx_view.empty else pd.DataFrame()
        if not ack_rows.empty:
            st.subheader("4. Biểu đồ độ trễ khứ hồi ứng dụng RTT (ms)")
            ack_rows["logged_at"] = pd.to_datetime(ack_rows["logged_at"], utc=True)
            ack_rows["node_label"] = ack_rows["node_id"].map(lambda x: f"{NODE_LABELS.get(x, x)} ({NODE_ROLES.get(x, '?')})")
            chart_rtt = ack_rows.pivot_table(
                index="logged_at", columns="node_label", values="rtt_ms", aggfunc="mean"
            )
            st.line_chart(chart_rtt)
        else:
            st.subheader("4. Tiến trình Sequence Number (`seq_num`)")
            chart_seq = view.pivot_table(
                index="received_at", columns="node_label", values="seq_num", aggfunc="max"
            )
            st.line_chart(chart_seq)

# 4. Nhat ky su kien trang thai & Phan tich T6
if not status_view.empty or t6_incidents:
    with st.expander("Nhật ký sự kiện Online / Offline & Đo thời gian phát hiện/khôi phục (T6)", expanded=bool(t6_incidents)):
        if t6_incidents:
            st.markdown("**Thống kê sự cố mất kết nối & thời gian khôi phục (T6):**")
            st.dataframe(pd.DataFrame(t6_incidents), use_container_width=True, hide_index=True)
        if not status_view.empty:
            st_display = status_view.copy()
            st_display["node"] = st_display["node_id"].map(lambda x: f"{NODE_LABELS.get(x, x)} ({NODE_ROLES.get(x, '?')})")
            st_display["state"] = st_display["online"].map(lambda x: "ONLINE" if int(x) == 1 else "OFFLINE")
            st_export = st_display[["received_at", "node_id", "node", "state", "source", "received_ms", "run_id", "demo"]].sort_values(
                "received_at", ascending=False
            )
            st.dataframe(st_export, use_container_width=True, hide_index=True)
            st.download_button(
                "Xuất CSV sự kiện Online/Offline (T6)",
                data=st_export.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"{run_id}_status_events.csv",
                mime="text/csv",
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

# 6. Bo cong cu cham diem & xuat bang bao cao T1 - T7
st.subheader("6. Công cụ phân tích & xuất biểu mẫu báo cáo (T1, T2–T6, T7)")
tab_t1, tab_import, tab_t7 = st.tabs([
    "🌡️ T1: Đối chiếu nhiệt kế tham chiếu",
    "📥 T2–T6: Import log TX/ACK từ node nguồn",
    "🔋 T7: Tính công suất & tuổi thọ pin (10s vs 60s)",
])

with tab_t1:
    ref_temp = st.number_input("Nhiệt độ nhiệt kế tham chiếu đã hiệu chuẩn (°C)", min_value=-20.0, max_value=100.0, value=28.0, step=0.1)
    with sqlite3.connect(DB_PATH) as db:
        t1_rows = evaluate_t1_accuracy(db, run_id, ref_temp)
    if t1_rows:
        t1_df = pd.DataFrame(t1_rows).rename(columns={
            "node": "Nút đo",
            "samples": "Số mẫu (n)",
            "ref_temp_c": "Nhiệt kế chuẩn (°C)",
            "mean_temp_c": "TB SHT40 (°C)",
            "min_temp_c": "Min (°C)",
            "max_temp_c": "Max (°C)",
            "bias_c": "Độ lệch TB (°C)",
            "mae_c": "MAE |e| TB (°C)",
            "max_abs_err_c": "Sai số cực đại (°C)",
            "repeatability_std_c": "Độ lặp lại σ (°C)",
            "pass_05c": "Đạt ≤ 0.5°C (R1)",
        })
        st.dataframe(t1_df.drop(columns=["node_id"]), use_container_width=True, hide_index=True)
        st.download_button(
            "Xuất bảng kết quả T1 (CSV)",
            data=t1_df.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"{run_id}_T1_accuracy.csv",
            mime="text/csv",
        )
    else:
        st.info("Run hiện tại chưa có mẫu nhiệt độ hợp lệ để đối chiếu.")

with tab_import:
    st.markdown(
        "Tải lên file log console (`.log`, `.txt`) thu từ mạch cảm biến/Router (bằng `node_logger.py` hoặc `idf.py monitor`) "
        "để ghép khóa `(node_id, boot_id, seq_num)` tính **PDR thực RF**, **RTT** và **Parent 2-hop** cho Run ID đang chọn."
    )
    uploaded_logs = st.file_uploader("Chọn file log node nguồn/router", type=["log", "txt"], accept_multiple_files=True)
    if uploaded_logs and st.button("Ghép log vào Run ID hiện tại"):
        imported_cnt = 0
        with sqlite3.connect(DB_PATH) as db:
            init_db(db)
            for up in uploaded_logs:
                content = up.getvalue().decode("utf-8", errors="replace")
                for line in content.splitlines():
                    if ingest_node_line(db, line, run_id, demo=is_demo) is not None:
                        imported_cnt += 1
        st.success(f"Đã trích xuất {imported_cnt} bản ghi chẩn đoán (TX/ACK/LINK/ROUTE) vào `{run_id}`! Bấm Làm mới để cập nhật bảng.")
        st.rerun()

with tab_t7:
    c_e1, c_e2, c_e3 = st.columns(3)
    with c_e1:
        v_sup = st.number_input("Điện áp nuôi mạch V (V)", min_value=1.8, max_value=5.5, value=3.3, step=0.1)
        batt_mah = st.number_input("Dung lượng pin 18650 danh định (mAh)", min_value=100.0, max_value=10000.0, value=2500.0, step=100.0)
        usable_k = st.number_input("Hệ số dung lượng khả dụng (0.5–1.0)", min_value=0.5, max_value=1.0, value=0.8, step=0.05)
    with c_e2:
        i_idle = st.number_input("Dòng nền / Sleep / RX-idle (mA)", min_value=0.001, max_value=200.0, value=28.0, step=0.5, format="%.3f")
        i_sense = st.number_input("Dòng đọc SHT40 I²C (mA)", min_value=0.1, max_value=200.0, value=32.0, step=0.5)
    with c_e3:
        t_sense = st.number_input("Thời gian 1 lần đo SHT40 (ms)", min_value=1.0, max_value=500.0, value=25.0, step=1.0)
        i_tx = st.number_input("Dòng phát/nhận RF TX+ACK (mA)", min_value=1.0, max_value=300.0, value=78.0, step=1.0)
        t_tx = st.number_input("Tổng thời gian gửi mảnh + chờ ACK (ms)", min_value=5.0, max_value=4000.0, value=220.0, step=10.0)

    t7_df = pd.DataFrame(
        calculate_t7_energy(
            voltage_v=v_sup,
            battery_mah=batt_mah,
            usable_ratio=usable_k,
            i_idle_ma=i_idle,
            i_sense_ma=i_sense,
            t_sense_ms=t_sense,
            i_tx_ma=i_tx,
            t_tx_ms=t_tx,
            periods_s=(10.0, 60.0, 300.0),
        )
    ).rename(columns={
        "period_s": "Chu kỳ gửi T (s)",
        "i_idle_ma": "I_nền (mA)",
        "i_tx_ma": "I_TX (mA)",
        "t_tx_ms": "t_TX (ms)",
        "i_avg_ma": "Dòng TB I_avg (mA)",
        "p_avg_mw": "Công suất TB P_avg (mW)",
        "usable_mah": "Dung lượng khả dụng (mAh)",
        "est_life_hours": "Tuổi thọ ước tính (giờ)",
        "est_life_days": "Tuổi thọ ước tính (ngày)",
    })
    st.dataframe(t7_df, use_container_width=True, hide_index=True)
    st.download_button(
        "Xuất bảng tính năng lượng T7 (CSV)",
        data=t7_df.to_csv(index=False).encode("utf-8-sig"),
        file_name="T7_energy_comparison.csv",
        mime="text/csv",
    )

if auto_refresh:
    time.sleep(5)
    st.rerun()
