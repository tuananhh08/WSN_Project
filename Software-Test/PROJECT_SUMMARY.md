# PROJECT WSN EE4552 – PROJECT SUMMARY

> **Trạng thái hiện tại.** Phần mềm PC hỗ trợ Serial v1, migration DB có backup, trạng thái node và lỗi cảm biến. Demo dùng N1/N2 làm Router, N3/N4 làm End Device. Kiểm thử PC đạt 18/18. Các mục tiến độ SV3 bên dưới ghi lại kế hoạch và kết quả demo trước đó. [Hướng dẫn hiện hành](README.md) · [Kết quả kiểm chứng](../Firmware/README.md#kết-quả-kiểm-chứng).

## 1. Tổng quan dự án

**Tên dự án:** Wireless Sensor Network – Giám sát nhiệt độ tòa nhà nhiều phòng.

**Mục tiêu:** Xây dựng mạng cảm biến không dây sử dụng Zigbee Mesh để thu thập nhiệt độ tại nhiều phòng, truyền dữ liệu về Gateway và hiển thị tập trung trên máy tính.

**Công nghệ chính:**
- Wireless protocol: Zigbee (IEEE 802.15.4).
- Network topology: Mesh.
- MCU: ESP32-C6-WROOM (hướng lựa chọn hiện tại của nhóm).
- Temperature sensor: SHT40 IC.
- Programming: C/C++ cho firmware, Python cho Gateway và Dashboard.
- Môi trường firmware thống nhất: **Windows 10/11 + VS Code + ESP-IDF 5.4.5**, target `esp32c6`; Zigbee 1.6.8 và ZBOSS 1.6.4.
- Phần Gateway/Dashboard trên PC dùng môi trường Python riêng, không dùng venv của ESP-IDF.
- Database: SQLite.
- Dashboard: Streamlit.

**Hướng dẫn triển khai:** theo [tài liệu Windows + ESP-IDF 5.4.5 và test plan](../Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md). Manifest/lock đã cập nhật và schema Serial đã đồng bộ theo phương án A. Kết quả mô phỏng SV3 trong tài liệu này không xác nhận firmware đã build/chạy trên 5.4.5.

## 2. Kiến trúc và cấu hình dự kiến

### 2.1. Cấu trúc mạng

Dự kiến hệ thống gồm:
- 1 Coordinator/Gateway.
- 2 Router.
- 2 End Device.
- 4 cảm biến SHT40, tương ứng 4 node đo nhiệt độ.

Mục tiêu mạng: hỗ trợ truyền dữ liệu nhiều hop, dự kiến tối đa 2 hop trong cấu hình thử nghiệm.

### 2.2. Phần cứng

| Thành phần | Cấu hình dự kiến |
|---|---|
| MCU | ESP32-C6-WROOM |
| Cảm biến | 4 × SHT40 IC |
| Router | 2 node, nguồn ổn định |
| End Device | 2 node, sử dụng pin |
| Pin | 18650 |
| Điện áp hoạt động | 3.3 V |
| Nguồn End Device | 18650 + LDO 3.3 V |
| Thiết kế PCB | Altium Designer |

**Lưu ý lựa chọn:**
- ESP32-H2 là phương án ban đầu, nhóm nghiêng sang ESP32-C6-WROOM vì thuận tiện thiết kế PCB và footprint module.
- Mã module và dung lượng Flash cụ thể vẫn cần xác nhận trước khi đặt hàng.
- Giá SHT40 200.000 VNĐ chưa được xác nhận.
- Cần hoàn thiện thiết kế mạch nguồn, bảo vệ pin và kiểm tra khả năng cấp nguồn thực tế.

### 2.3. Cấu hình truyền thông

| Thông số | Giá trị dự kiến |
|---|---|
| Giao thức | Zigbee |
| Kiến trúc | Mesh |
| Số Router | 2 |
| Số End Device | 2 |
| Số hop mục tiêu | 2 |
| Chu kỳ truyền chính | 60 giây |
| Chu kỳ so sánh | 10 giây |
| Gateway | ESP32-C6 Coordinator |
| Kết nối PC | USB Serial |

Mục tiêu đánh giá:
- Độ tin cậy truyền dữ liệu (PDR).
- Độ trễ truyền dữ liệu.
- Khả năng truyền qua nhiều hop.
- Khả năng hoạt động khi mất kết nối Router.
- Tiêu thụ năng lượng của Router và End Device.

## 3. Phân công công việc

- **SV1:** Phụ trách phần cảm biến, đo nhiệt độ và các nội dung phần cứng liên quan.
- **SV2:** Phụ trách firmware, cấu hình Zigbee, truyền thông giữa các node và Gateway.
- **SV3:** Phụ trách Gateway phía máy tính, Dashboard, cơ sở dữ liệu, logging và kiểm thử hệ thống.

**Phạm vi SV3:**

Coordinator ESP32-C6 → USB Serial → Python Gateway → SQLite → Streamlit Dashboard.

## 4. Tiến độ SV3 hiện tại

### 4.1. Những nội dung đã hoàn thành

**A. Xây dựng Dashboard**
- Sử dụng Python và Streamlit.
- Hiển thị nhiệt độ của 4 node N1, N2, N3, N4.
- Có biểu đồ nhiệt độ theo thời gian.
- Có bảng lịch sử bản tin.
- Có chức năng thiết lập ngưỡng cảnh báo.
- Có chức năng xuất dữ liệu CSV.
- Phân biệt dữ liệu demo và dữ liệu thực.

**B. Xây dựng Gateway**
- File `gateway.py` nhận và xử lý bản tin JSON.
- Hỗ trợ chế độ dữ liệu giả lập (`--demo`).
- Lưu dữ liệu vào SQLite.
- Kiểm tra bản tin hợp lệ, bản tin trùng và dữ liệu không hợp lệ.

**C. Cơ sở dữ liệu**
- Sử dụng SQLite.
- Đã tạo file `wsn.db`.
- Lưu các trường như `received_at`, `node_id`, `boot_id`, `seq`, `temp_c`, `route_hops`, `run_id`, `demo`.

**D. Kiểm thử phần mềm**

| Nội dung | Kết quả |
|---|---|
| Hiển thị 4 node | Đạt |
| Biểu đồ nhiệt độ | Đạt |
| Lịch sử bản tin | Đạt |
| Cảnh báo tại 28°C | Đạt |
| Xuất CSV | Đạt |
| Gateway xử lý JSON hợp lệ | Đạt |
| Phát hiện bản tin trùng | Đạt |
| Xử lý JSON sai | Đạt |
| Từ chối nhiệt độ ngoài dải | Đạt |
| Từ chối Node ID không hợp lệ | Đạt |
| Tiếp tục xử lý sau bản tin lỗi | Đạt |

**Kết quả kiểm thử Gateway: 6/6 PASS.**

Thử nghiệm cảnh báo tại ngưỡng 28°C:
- N1: Không cảnh báo.
- N2: Không cảnh báo.
- N3: Vượt ngưỡng.
- N4: Vượt ngưỡng.

CSV đã xuất thành công và đúng định dạng.

**Lưu ý:** Toàn bộ kết quả trên sử dụng dữ liệu giả lập. Chưa phải kết quả đo từ cảm biến SHT40 hoặc mạng Zigbee thực tế.

### 4.2. Cấu trúc thư mục hiện tại

```text
WSN_Dashboard_TuLam/
│
├── .venv/
├── .venv_win/
├── logs/
│
├── dashboard.py
├── gateway.py
├── test_gateway.py
├── requirements.txt
├── README.md
│
├── wsn.db
├── wsn.db-shm
└── wsn.db-wal
```

File CSV được xuất riêng theo từng lần thử nghiệm.

## 5. Những nội dung chưa hoàn thành

### 5.1. Phần mềm SV3
- Chưa hoàn thiện mô phỏng mất kết nối node.
- Chưa xác nhận đầy đủ logic timeout Online/Offline bằng dữ liệu có thời gian nhận thực tế.
- Chưa tích hợp dữ liệu Serial thật từ ESP32-C6.
- Chưa hoàn thiện hệ thống logging phục vụ tính PDR.
- Chưa kiểm thử toàn bộ luồng dữ liệu đầu-cuối với phần cứng.

### 5.2. Phần cứng và mạng
- Chưa hoàn thành PCB và lắp ráp phần cứng.
- Chưa đọc dữ liệu SHT40 thực tế.
- Chưa kiểm thử Zigbee 1-hop và 2-hop.
- Chưa kiểm tra khả năng hoạt động khi có nhiều node.
- Chưa kiểm tra khoảng cách và vật cản.
- Chưa kiểm tra mất Router và khả năng khôi phục mạng.
- Chưa đo dòng điện, công suất và năng lượng tiêu thụ.

## 6. Kế hoạch tiếp theo

### Giai đoạn 1 – Hoàn thiện phần mềm khi chưa có hardware

1. Bổ sung chức năng mô phỏng node mất kết nối.
2. Hoàn thiện logic timeout và trạng thái Online/Offline.
3. Chuẩn hóa cấu trúc JSON nhận từ Coordinator.
4. Hoàn thiện logging gửi/nhận phục vụ tính PDR.
5. Kiểm tra lại CSV, SQLite và khả năng lưu dữ liệu liên tục.
6. Xây dựng Test Plan và biểu mẫu ghi kết quả.

### Giai đoạn 2 – Tích hợp phần cứng

1. Kết nối ESP32-C6 Coordinator với laptop qua USB.
2. Nhận bản tin JSON từ Serial.
3. Kiểm tra dữ liệu thực từ 4 node.
4. Kiểm tra nhiệt độ và cảnh báo.
5. Kiểm tra truyền thông Zigbee 1-hop và 2-hop.
6. Kiểm tra Dashboard với dữ liệu thực.

### Giai đoạn 3 – Kiểm thử hệ thống

| Mã | Nội dung kiểm thử |
|---|---|
| T1 | Đo và đánh giá độ chính xác nhiệt độ |
| T2 | Truyền dữ liệu Zigbee 1-hop |
| T3 | Truyền dữ liệu Zigbee 2-hop |
| T4 | Kiểm thử nhiều node |
| T5 | Đánh giá khoảng cách và vật cản |
| T6 | Kiểm tra mất Router và khôi phục mạng |
| T7 | Đánh giá tiêu thụ năng lượng |
| T8 | Kiểm thử tích hợp toàn hệ thống |

### Giai đoạn 4 – Đánh giá năng lượng

Đo đại diện:
- Một Router.
- Một End Device.

So sánh hai chu kỳ gửi:
- 10 giây.
- 60 giây.

Các đại lượng cần thu thập:
- Dòng điện trung bình.
- Điện áp nguồn.
- Công suất tiêu thụ.
- Năng lượng tiêu thụ trong một khoảng thời gian xác định.

## 7. Các thông tin cần chốt thêm

- Mã ESP32-C6-WROOM và dung lượng Flash chính xác.
- Sơ đồ kết nối Coordinator – Router – End Device để bảo đảm thử nghiệm 2-hop.
- Giá và nguồn cung SHT40.
- Thiết kế mạch nguồn và bảo vệ pin 18650.
- Baud rate và định dạng JSON chính thức giữa SV2 và SV3.
- Cách ghi nhận số hop và xác minh tuyến truyền thực tế.
- Ngưỡng cảnh báo nhiệt độ chính thức.
- Phương pháp đo dòng và công suất cho Router, End Device.

## 8. Kết luận tiến độ

Hiện tại, SV3 đã hoàn thành nền tảng phần mềm gồm Gateway, Dashboard, SQLite và các kiểm thử cơ bản bằng dữ liệu giả lập.

Công việc tiếp theo tập trung vào hoàn thiện khả năng giám sát trạng thái node, chuẩn hóa giao thức dữ liệu, logging và Test Plan.

Sau khi phần cứng hoàn thành, hệ thống sẽ được tích hợp để đánh giá khả năng truyền thông Zigbee Mesh, độ tin cậy, độ trễ và năng lượng tiêu thụ trong điều kiện thực tế.

**Trạng thái tổng thể:** Phần mềm Dashboard/Gateway đã có bản chạy thử; phần tích hợp phần cứng và kiểm thử mạng thực tế đang chờ triển khai.
