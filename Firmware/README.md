# Firmware WSN Zigbee – ESP32-C6 + SHT40

Firmware chung cho **Coordinator, Router và End Device**, cấu hình riêng cho 5 bo GW/N1–N4.

Đọc [Firmware_Summary.md](Firmware_Summary.md) để xem kiến trúc, giao thức JSON, sơ đồ nối SHT40, hướng dẫn cài ESP-IDF/IDE, build–flash từng node và kiểm thử đa chặng.

Môi trường đích: **Windows 10/11 + VS Code + ESP-IDF 5.4.5**, `esp-zigbee-lib 1.6.8`, `esp-zboss-lib 1.6.4`; target `esp32c6`, mặc định flash **4 MB**.

**Cập nhật 07/12/2026:** xem [review và tiến độ kiểm chứng](REVIEW_2026-12-07.md), [contract Serial v1 đã duyệt](MESSAGE_FORMAT_PROPOSAL.md) và [checklist PCB](../Hardware/README.md). Địa chỉ SHT40 cấu hình được trong menuconfig; log `WSN_STACK` hỗ trợ đo stack trên bo. Build cũ cần chọn lại flash 4 MB trong sdkconfig từng profile; defaults không ghi đè cấu hình đã lưu.

Đọc [hướng dẫn cho người mới và test plan](HUONG_DAN_SU_DUNG_VA_KIEM_THU.md) để thực hiện từng bước trên Windows.

Manifest hiện nhận `>=5.4.5,<5.6.0`; lock đã được Component Manager sinh lại trên 5.4.5, giữ nguyên Zigbee/ZBOSS. Không cần sửa tay manifest/lock để dùng bộ IDF 5.4.5.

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

Kết quả build Windows + 5.4.5 mới được ghi trong [review](REVIEW_2026-12-07.md). Kết quả 5.5.1 trong tài liệu tổng quan được giữ như lịch sử; build/host tests không thay thế kiểm thử trên bo.

End Device hiện luôn thức; chưa bật Sleepy End Device. Kết quả build/host test và phạm vi cần xác nhận trên bo thật được ghi trong phần kiểm chứng của tài liệu tổng quan.
