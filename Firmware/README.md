# Firmware WSN Zigbee – ESP32-C6 + SHT40

Firmware chung cho **Coordinator, Router và End Device**, cấu hình riêng cho 5 bo GW/N1–N4.

Đọc [Firmware_Summary.md](Firmware_Summary.md) để xem kiến trúc, giao thức JSON, sơ đồ nối SHT40, hướng dẫn cài ESP-IDF/IDE, build–flash từng node và kiểm thử đa chặng.

Môi trường đích: **Windows 10/11 + VS Code + ESP-IDF 5.4.5**, `esp-zigbee-lib 1.6.8`, `esp-zboss-lib 1.6.4`; target `esp32c6`, flash 8 MB.

Đọc [hướng dẫn cho người mới và test plan](HUONG_DAN_SU_DUNG_VA_KIEM_THU.md) để thực hiện từng bước trên Windows.

**Trước khi build lần đầu với 5.4.5:** manifest hiện yêu cầu `>=5.5.1,<5.6.0`, còn lock được sinh trên 5.5.1. Theo mục 3.5 của hướng dẫn, điều chỉnh điều kiện IDF thành `>=5.4.5,<5.6.0`, giữ nguyên phiên bản Zigbee/ZBOSS và để Component Manager tạo lại lock theo môi trường đang dùng; không sửa tay hash/version trong lock.

Trong VS Code, chọn bộ IDF **5.4.5**, mở **ESP-IDF: Open ESP-IDF Terminal**, kiểm tra `idf.py --version`. Sau khi chuẩn bị manifest, chạy trong thư mục `Firmware`:

```powershell
python tools/build.py gw build
python tools/build.py n1 build
python tools/build.py n2 build
python tools/build.py n3 build
python tools/build.py n4 build
```

Cấu hình riêng: `python tools/build.py n1 menuconfig`.
Nạp: `python tools/build.py gw flash monitor --port COM5` (thay `COM5` bằng cổng thực tế trong Device Manager). Thoát monitor bằng Ctrl+].

Dùng USB Serial/JTAG tích hợp mặc định. Board chỉ có USB–UART cần đổi console sang UART0 trước khi build. Mạng mở join 180 giây sau khi Gateway khởi động; reboot Gateway để mở lại mà giữ nguyên mạng.

ESP-IDF 5.4.5 đáp ứng nền tảng để triển khai dự án. Hai dependency Zigbee công bố yêu cầu IDF `>=5.0`; vẫn cần build cả 5 profile và kiểm thử trên bo để xác nhận bản firmware cụ thể. Kết quả build đã ghi nhận trên IDF 5.5.1 là kết quả lịch sử, chưa xác nhận build trên 5.4.5.

End Device hiện luôn thức; chưa bật Sleepy End Device. Kết quả build/host test và phạm vi cần xác nhận trên bo thật được ghi trong phần kiểm chứng của tài liệu tổng quan.
