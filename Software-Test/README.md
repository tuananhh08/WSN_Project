# Receiver, Dashboard và phân tích WSN

Phần mềm PC nhận **Serial firmware v1**, lưu SQLite và raw log, hiển thị bằng Streamlit và tính bảng số liệu cho các bài **T1–T8**. [Đặc tả Serial v1](../Firmware/README.md#serial-v1), [quy trình T1–T8](../Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#kiểm-thử-t1t8-trên-bo).

## Cài đặt và demo

Windows, Python 3.10 trở lên; chạy tại thư mục `Software-Test`:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe gateway.py --demo-failover --run-id DEMO_001
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

Môi trường đã cài trước ngày 15/12/2026 cần chạy lại lệnh `pip install -r requirements.txt` để có `openpyxl` (xuất Excel).

Chọn run DEMO_001. Có 61 report: N1/N2 là Router, N3/N4 là ED; có mốc "tat N2", N2 ngừng gửi, N4 chuyển từ N2 sang N1, mẫu cuối N3 lỗi cảm biến. Dữ liệu demo không dùng làm bằng chứng RF. Dùng Run ID mới cho mỗi lần thử. `--demo` chạy kịch bản không mất Router.

## Nhận từ bo

Đóng ESP-IDF Monitor trước khi mở receiver trên cùng cổng:

```powershell
.\.venv\Scripts\python.exe gateway.py --port COM5 --baud 115200 --run-id RF_001
```

Mở Dashboard trong terminal thứ hai. Mặc định `--schema firmware-v1`.

- **Đánh dấu mốc thời gian:** gõ một ghi chú rồi Enter ngay trong cửa sổ receiver (ví dụ `tat N1`, `bat lai N1`, `N3 sang phong 202`). Mốc được lưu vào bảng `annotations` và raw log, rồi dùng cho bảng T6 và để cắt cửa sổ đo. Từ terminal khác: `gateway.py --run-id RF_001 --mark "tat N1"`.
- Dòng log ESP-IDF (không bắt đầu bằng `{`) chỉ lưu vào `logs/<run-id>.jsonl`, không in `BO QUA`. Thêm `--echo-log` để in cả log GW ra màn hình.
- Rút cáp hoặc reset GW không làm dừng receiver: chương trình tự mở lại cổng mỗi 2 s và tiếp tục cùng Run ID. Nhấn Ctrl+C để dừng và xem tổng kết số dòng data/status/duplicate/log.
- Mỗi report in một dòng, ví dụ `DATA N3 T=26.50C ok seq=17 rssi=-37 hops=2 via=N1 parent=N1 rtt_prev=85ms`.

```json
{"v":2,"node_id":3,"boot_id":7,"seq_num":17,"timestamp":120000,"temperature":26.50,"status":"ok","hop_count":null,"source_id":3,"destination_id":0,"period_ms":10000,"parent":49776,"p_rssi":-61,"p_lqi":200,"rtt_ms":85,"retx":2,"ack_fail":1,"type":"data","online":true,"source_addr":31424,"received_ms":121000,"rssi":-37,"lqi":219,"rx_unique":18,"rx_duplicate":0,"rx_stale":0,"route_hops":2,"relay_addr":49776}
```

Receiver chấp nhận ba dạng record data: GW cũ (không có route_hops/relay_addr), GW có ước lượng tuyến, và GW hiện tại có thêm telemetry của node. Node chưa nạp lại gửi `"v":1` với telemetry null. `type=status` dùng schema riêng, chưa có version:

```json
{"type":"status","node_id":3,"online":false,"received_ms":156000}
```

Một record trên một dòng. Receiver giữ buffer khi Serial trả từng phần, kiểm key trùng/version/kiểu/range, lưu raw log cả dòng lỗi rồi tiếp tục nhận. Dòng quá 4096 byte bị loại đến newline và ghi marker với phần đầu đã giữ.

## Dashboard

- **Banner cảnh báo** ở đầu trang: node Offline và node vượt ngưỡng nhiệt độ (đặt ngưỡng ở sidebar).
- **Thẻ node**: nhiệt độ gần nhất, trạng thái, tuyến (`2 hop · qua N1`), RSSI/LQI chặng cuối tại GW, next hop do node báo kèm RSSI/LQI của nó, RTT của report trước và chu kỳ gửi.
- **Bảng độ tin cậy**: PDR, report mất, RTT trung bình/p95, số lần gửi lại, ack_fail, tuyến, RSSI/LQI. Cùng bảng với `analyze.py summary`.
- **Bảng T6** khi có sự kiện Offline: thời gian phát hiện, mất dữ liệu, phục hồi, parent trước/sau.
- Đồ thị nhiệt độ, RSSI, LQI, RSSI phía node và RTT theo thời gian, mỗi node một đường. Lịch sử report, mốc đánh dấu, sự kiện trạng thái.
- **Xuất CSV** (report, sự kiện) và **Excel** (bảng tổng hợp T1/T2–T5/T6 và dữ liệu thô mỗi sheet).
- Timeout Offline trên PC tối thiểu 35 s, tự giãn thành 3 × chu kỳ + 5 s cho node báo chu kỳ dài hơn, giống GW. Tự làm mới mỗi 5 s (chỉnh ở sidebar). Run ID sắp theo thời điểm nhận gần nhất. Run mới (ví dụ vừa chạy receiver với `RF_003`) tự xuất hiện trong vài giây và được chọn nếu bạn đang xem run mới nhất; nếu bạn đang chủ động xem run cũ thì lựa chọn được giữ nguyên.

## Phân tích cho báo cáo (analyze.py)

Đọc `wsn.db` ở chế độ chỉ đọc, chạy được khi receiver đang ghi:

```powershell
.\.venv\Scripts\python.exe analyze.py summary T4_1N T4_2N T4_3N --csv T4.csv
.\.venv\Scripts\python.exe analyze.py t1 T1_A --ref 26.4
.\.venv\Scripts\python.exe analyze.py t6 T6_A
.\.venv\Scripts\python.exe analyze.py energy --period 10 60 --idle-ma 0.15 --report tx=75@25 --report rx=70@150 --poll poll=70@8 --poll-s 3 --battery-mah 2000
.\.venv\Scripts\python.exe analyze.py export T8 --xlsx T8.xlsx
```

| Lệnh | Bài | Cột chính |
|---|---|---|
| summary | T2–T5, T8 | tx_window, rx_unique, lost, pdr_pct, rtt_mean/median/p95/max_ms, retx, ack_fail, route, hops_gw, route_check, gw_rssi/lqi, parent_rssi/lqi |
| t1 | T1 | n, mean_c, std_c (độ lặp lại), bias_c, mae_c, max_abs_err_c so với `--ref` hoặc `--ref-csv` (cột `time,ref_c`) |
| t6 | T6 | detect_s, detect_from_last_rx_s, data_gap_s, recover_s, parent_before/after, rebooted |
| energy | T7 | duty_cycle_pct, i_avg_ma, lifetime_h/days cho từng chu kỳ |
| export | T8 | File Excel gồm mọi bảng và dữ liệu thô |

`route_check` so tuyến node tự báo (`route`, từ `parent`) với số hop GW ghi (`hops_gw`): `ok`, `lech: ...` khi hai bên khác nhau, hoặc trống khi GW chưa có route tới node. Run thu bằng firmware GW từ 16/12 đến trước 24/12/2026 không dùng được cột này: GW khi đó lấy số hop từ chính `parent` của node. Khi lệch, xem log `LINK` của node nguồn (relationship=0 là parent) trước khi dùng run đó cho T3. Dữ liệu cũ có `parent_rssi=127, parent_lqi=0` (link chưa từng đo) được đọc là trống; CSV/Excel ghi số nguyên không có `.0`. `--db` nhận cả đường dẫn tương đối.

Tùy chọn chung: `--since`/`--until` (giờ máy, ví dụ `"2026-12-15 14:05"`), `--node N3` (lặp được), `--csv`, `--db`. Công thức có trong [hướng dẫn T1–T8](../Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#công-thức-và-cách-đọc-số-liệu).

## Database và trạng thái

- `wsn.db`: bảng packets, node_events, annotations và runs. Data sensor_error có temp_c=NULL vẫn được lưu; status event không tăng số report nhận.
- DB phiên bản 2 thêm các cột period_ms, parent_addr, parent_id, parent_rssi, parent_lqi, tx_retx, ack_fail; `rtt_ms` giờ được điền từ node. DB phiên bản 1 được thêm cột tại chỗ, dữ liệu cũ giữ NULL. DB legacy được backup thành `wsn.db.before-v1-<UTC>.bak` trước migration; layout lạ bị từ chối để kiểm tra thủ công.
- Dashboard đọc được DB cũ chưa migration. Khi nguồn thật dùng format cũ, chọn rõ `--schema legacy`. Không trộn schema hoặc demo/live trong cùng Run ID.
- `received_at` là UTC PC; `timestamp` và `received_ms` là uptime hai thiết bị khác nhau. Không dùng phép trừ hai uptime để suy độ trễ.
- Counters uint64 và received_ms lưu TEXT thập phân để giữ chính xác.

## Đọc kết quả đúng cách

Trường không có nguồn đo thì để null. Demo là dữ liệu kịch bản. Lỗi cảm biến hiển thị `--`, không thành 0 °C hoặc tự biến node thành Offline. Giá trị của node Offline còn hiển thị là mẫu cuối, không phải phép đo hiện thời.

PDR tính trên cửa sổ seq_num từ report đầu đến report cuối nhận được; mất gói trước report đầu hay sau report cuối không được đếm, nên bắt đầu và kết thúc đo khi mạng đã ổn định. RTT do node đo (gửi → ACK cùng đồng hồ), không phải độ trễ một chiều. Bảng tổng hợp bỏ RTT của report phải gửi lại, vì ACK có thể thuộc lần gửi trước. RSSI/LQI tại GW chỉ mô tả chặng cuối.

## Kiểm thử

```powershell
$env:CJSON_DIR = 'D:/esp/Espressif/frameworks/esp-idf-v5.5.1/components/json/cJSON'
.\.venv\Scripts\python.exe -m unittest discover -s . -v
```

Cần GCC host để test encoder C và `requirements.txt` để chạy Streamlit AppTest. Thiếu công cụ sẽ báo skip. Kết quả ngày 24/12/2026 đạt **35/35** với Python 3.13, Streamlit 1.68: receiver/contract (telemetry v2, node v1 qua GW mới, migration DB v1→v2, mốc đánh dấu), phân tích (PDR, RTT, gửi lại, T6 từ mốc, T1, năng lượng, xuất Excel) và 5 kịch bản Dashboard (gồm tự nhận run mới). Kiểm thử Serial trên bo vẫn đang chờ. [Kết quả kiểm chứng](../Firmware/README.md#kết-quả-kiểm-chứng).
