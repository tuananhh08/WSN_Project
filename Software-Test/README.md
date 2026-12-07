# Receiver và Dashboard WSN

Phần mềm PC nhận **Serial firmware v1**, lưu SQLite/raw log và hiển thị bằng Streamlit. Không tự tạo mạng Zigbee. Contract đã được duyệt ngày 07/12/2026: [chi tiết](../Firmware/MESSAGE_FORMAT_PROPOSAL.md).

## Cài đặt và demo

Windows, Python 3.10 trở lên; chạy tại thư mục `Software-Test`:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe gateway.py --demo-failover --run-id DEMO_001
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

Chọn run DEMO_001. Có 67 report: N1/N2 là Router, N3/N4 là ED; N2 ngừng gửi, N4 có annotation mô phỏng chuyển từ N2 qua N1, mẫu cuối N3 lỗi cảm biến. Dữ liệu demo không dùng làm bằng chứng RF. Dùng Run ID mới cho mỗi lần thử. `--demo` chạy kịch bản không mất Router.

## Nhận từ bo

Đóng ESP-IDF Monitor trước khi mở receiver trên cùng cổng:

```powershell
.\.venv\Scripts\python.exe gateway.py --port COM5 --baud 115200 --run-id RF_001
```

Mở Dashboard trong terminal thứ hai. Mặc định `--schema firmware-v1`; không cần đổi ID hay field trên firmware.

```json
{"v":1,"node_id":3,"boot_id":7,"seq_num":17,"timestamp":120000,"temperature":26.50,"status":"ok","hop_count":null,"source_id":3,"destination_id":0,"type":"data","online":true,"source_addr":31424,"received_ms":121000,"rssi":null,"lqi":null,"rx_unique":18,"rx_duplicate":0,"rx_stale":0}
```

`type=status` dùng schema riêng, chưa có version:

```json
{"type":"status","node_id":3,"online":false,"received_ms":156000}
```

Một record trên một dòng. Receiver giữ buffer khi Serial trả từng phần, kiểm key trùng/version/kiểu/range, lưu raw log cả dòng lỗi rồi tiếp tục nhận. Dòng quá 4096 byte bị loại đến newline và ghi marker với phần đầu đã giữ; log này không phải bản capture byte-for-byte của dòng quá dài.

## Database và trạng thái

- `wsn.db`: bảng packets, node_events và runs. Data sensor_error có temp_c=NULL vẫn được lưu; status event không tăng số report nhận.
- DB cũ được backup thành `wsn.db.before-v1-<UTC>.bak` trước migration trong transaction. Giữ dữ liệu lịch sử và khóa chống trùng; layout lạ bị từ chối để kiểm tra thủ công.
- Dashboard đọc được DB legacy chưa migration. Dữ liệu lịch sử giữ nguyên nhãn legacy, topology cũ không tự được xác minh.
- Khi nguồn thật dùng format cũ, chọn rõ `--schema legacy`. Không trộn schema hoặc demo/live trong cùng Run ID.
- `received_at` là UTC PC; `timestamp` và `received_ms` là uptime hai thiết bị khác nhau. Không dùng phép trừ hai uptime để suy RTT.
- Counters uint64 và received_ms lưu TEXT thập phân để giữ chính xác; các cột nhiệt độ/sequence có kiểu số phù hợp.
- Dashboard kết hợp status GW với timeout PC, mặc định 35 s. Đổi timeout khi đổi chu kỳ report. Bấm Làm mới để tính lại; chưa tự polling.

## Đọc kết quả đúng cách

Tuyến/RSSI/LQI/RTT không có nguồn đo thì để null. Demo chỉ thêm annotation tuyến vào DB demo, không thay report radio. Lỗi cảm biến hiển thị `--`, không thành 0 °C hoặc tự biến node thành Offline. Giá trị Offline nếu còn hiển thị là mẫu cuối, không phải phép đo hiện thời.

Tỷ lệ nhận theo khoảng sequence là ước lượng, không phải PDR chính thức. Logic tách boot, xử lý wrap uint32, bỏ span mơ hồ; vẫn cần TX log để biết mất gói ở hai đầu cửa sổ. Xuất CSV report và CSV sự kiện riêng trên Dashboard.

## Kiểm thử

```powershell
$env:CJSON_DIR = 'C:/Espressif/frameworks/esp-idf-v5.4.5/components/json/cJSON'
.\.venv\Scripts\python.exe -m unittest discover -s . -v
```

Cần GCC host cho test encoder C thực tế và dependency requirements.txt cho Streamlit AppTest. Thiếu công cụ sẽ báo skip. Kết quả 07/12/2026: **18/18 PASS**, gồm 14 test receiver/contract/logic và 4 test Dashboard; chưa nối Serial thật. Xem [review](../Firmware/REVIEW_2026-12-07.md).
