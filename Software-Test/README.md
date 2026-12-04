# Dashboard WSN EE4552 (SV3) – xây dựng lại từ đầu

**Lưu ý:** Đây là chương trình chạy trên máy tính, không phải firmware ESP32-C6 và không tự tạo đường Zigbee mesh.

## Yêu cầu
- Windows 10/11, VS Code, Python 3.10 hoặc mới hơn.
- Firmware ESP32-C6 dùng **ESP-IDF 5.4.5**, `esp-zigbee-lib 1.6.8`, `esp-zboss-lib 1.6.4`; xem [hướng dẫn Windows và test plan](../Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md), nhất là bước chuẩn bị manifest/lock ở mục 3.5.
- Receiver/Dashboard chạy bằng Python trên PC, không cần kích hoạt ESP-IDF. Dùng venv riêng cho phần Software để không thay dependency Python của IDF.
- `gateway.py`: nhận từng dòng JSON từ Coordinator qua COM port, kiểm tra và lưu SQLite + raw log.
- `dashboard.py`: đọc SQLite, hiển thị dữ liệu từng node, biểu đồ, cảnh báo, CSV.

## Cài trên Windows PowerShell (không cần Activate)
```powershell
Set-Location "D:\Downloads\WSN_Project-main\Software-Test"
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Chạy demo (dữ liệu giả lập)
```powershell
.\.venv\Scripts\python.exe gateway.py --demo
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```
Streamlit mở trình duyệt thường ở `http://localhost:8501`.

## Chạy với ESP32-C6 Coordinator thật

**Trước khi tích hợp:** parser hiện tại dùng `node_id` dạng `N1..N4`, `seq`, `temp_c`; firmware trong `Firmware` gửi ID số, `seq_num`, `temperature` và có record status/null. Cần đồng bộ theo mục 7 của [hướng dẫn tích hợp](../Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md) trước khi chạy với bo thật. Đổi IDF sang 5.4.5 không tự đổi schema Serial. Ví dụ bên dưới là định dạng parser Software hiện đòi hỏi.
Firmware Coordinator phải xuất đúng **một JSON object trên một dòng**, ví dụ:
```json
{"node_id":"N3","boot_id":"B001","seq":17,"temp_c":26.5,"node_uptime_ms":120000,"route_hops":null}
```
`node_id`, `seq` và `temp_c` là bắt buộc. `route_hops` để `null` nếu chưa xác minh đường đi thực tế. `boot_id` nên thay sau mỗi lần node khởi động lại.

Terminal thứ nhất:
```powershell
.\.venv\Scripts\python.exe gateway.py --port COM5 --baud 115200 --run-id T2_1HOP_001
```
Terminal thứ hai:
```powershell
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```
Thay COM5 bằng port thực tế từ Windows Device Manager. Không chạy ESP-IDF Monitor cùng lúc trên một cổng COM.

## Kết quả
- `wsn.db`: cơ sở dữ liệu SQLite.
- `logs/<run-id>.jsonl`: bản tin thô, gồm dòng hợp lệ, trùng lặp hoặc lỗi; nên giữ làm minh chứng.
- Nút `Xuất CSV` trên dashboard cho bảng dữ liệu của lần thử nghiệm.

**Không dùng DEMO làm kết quả thực nghiệm.** Cần có log từ node nguồn để tính PDR. Tuần 5–6 tập trung T1 đo nhiệt độ và T2 1-hop; 2-hop nằm ở tuần 7–8.
