# Phần mềm PC Gateway, Dashboard & Bộ công cụ đo kiểm T1–T8 (EE4552)

Phần mềm máy tính nhận dữ liệu **JSON Serial v1** và log chẩn đoán (`LINK`, `ROUTE`, `TX`, `ACK`) từ ESP32-C6 Zigbee Coordinator và các node cảm biến, lưu SQLite + raw log, hiển thị Streamlit Dashboard và xuất bảng số liệu báo cáo cho 8 bài thực nghiệm **T1–T8**.

## 1. Cài đặt môi trường (Windows PowerShell)

```powershell
cd Software-Test
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 2. Chạy kiểm thử & Demo mô phỏng

```powershell
# Kiểm thử unit test toàn bộ giao thức JSON v1, timeout >40s và công cụ T1-T8
.\.venv\Scripts\python.exe test_gateway.py

# Tạo dữ liệu giả lập chuẩn JSON v1 (kèm log LINK/ROUTE/RTT)
.\.venv\Scripts\python.exe gateway.py --demo --run-id DEMO_NORMAL
.\.venv\Scripts\python.exe gateway.py --demo-failover --run-id DEMO_T6_FAILOVER

# Mở giao diện Dashboard
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

## 3. Chạy thực nghiệm trên phần cứng ESP32-C6 (T1 – T8)

> Đóng `idf.py monitor` trước khi mở `gateway.py` hoặc `node_logger.py` trên cùng cổng COM. Các công cụ tự giữ `DTR=False, RTS=False` để không làm reset mạch khi kết nối.

- **Terminal 1 – Thu dữ liệu từ Coordinator (`GW`):**
  ```powershell
  # Chu kỳ gửi 10 giây (tự báo Offline khi mất kết nối > 40s)
  .\.venv\Scripts\python.exe gateway.py --port COM5 --baud 115200 --period 10 --run-id T3_2HOP_10S

  # Khi đo cấu hình chu kỳ gửi 60 giây (tự động đặt ngưỡng Offline ~200s > 3 chu kỳ theo R4)
  .\.venv\Scripts\python.exe gateway.py --port COM5 --baud 115200 --period 60 --run-id T2_1HOP_60S
  ```

- **Terminal 2 (Khuyến nghị cho T2, T3, T4, T5, T6) – Thu log `TX / ACK (rtt_ms) / LINK (Parent, RSSI, LQI)` từ mạch nguồn/Router:**
  ```powershell
  # Thu trực tiếp 1 hoặc nhiều cổng COM của N1..N4 cùng lúc:
  .\.venv\Scripts\python.exe node_logger.py --port COM6 COM7 --run-id T3_2HOP_10S

  # Hoặc import file log .txt/.log đã lưu từ máy khác:
  .\.venv\Scripts\python.exe node_logger.py --import-file n3_monitor.txt --run-id T3_2HOP_10S
  ```

- **Terminal 3 – Mở Dashboard giám sát & xuất CSV:**
  ```powershell
  .\.venv\Scripts\python.exe -m streamlit run dashboard.py
  ```

- **Tổng hợp nhanh bảng kết quả T1–T8 trên dòng lệnh:**
  ```powershell
  .\.venv\Scripts\python.exe evaluate_tests.py --run-id T3_2HOP_10S --ref-temp 27.5
  .\.venv\Scripts\python.exe evaluate_tests.py --t7-demo
  ```
