> **Tài liệu kế hoạch lưu trữ:** nội dung trước lần biên tập README ngày 07/12/2026. BOM, tiến độ và kết quả hiện hành xem [README chính](../README.md). Các mốc tuần là kế hoạch, không xác nhận đã hoàn thành.

# Tổng quan project Mạng cảm biến không dây đa chặng Zigbee giám sát nhiệt độ trong tòa nhà

> **Môi trường triển khai firmware:** Windows 10/11 + Visual Studio Code + ESP-IDF **5.4.5**, target `esp32c6`, `esp-zigbee-lib 1.6.8` và `esp-zboss-lib 1.6.4`.
>
> Bắt đầu với [hướng dẫn sử dụng và test plan](../Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md). Manifest/lock đã cập nhật cho 5.4.5, mặc định flash **4 MB**. Xem [review và tiến độ ngày 07/12/2026](../Firmware/REVIEW_2026-12-07.md) và [contract Serial v1 đã duyệt](../Firmware/MESSAGE_FORMAT_PROPOSAL.md). Software-Test nhận schema firmware; mục tiêu 2-hop và Sleepy ED vẫn cần triển khai/đo trên bo. Mã N8 trong kế hoạch BOM bên dưới là lựa chọn cũ, cần chốt mã thực tế theo [checklist PCB](../Hardware/README.md).

## 1. Tổng quan và mục tiêu

### 1.1. Mô tả project

**Thiết kế và đánh giá mạng cảm biến không dây đa chặng dạng Mesh để giám sát nhiệt độ trong tòa nhà.**

### 1.2. Bài toán

Xây dựng một mạng cảm biến không dây để thu thập nhiệt độ tại nhiều vị trí/phòng trong một tòa nhà. Các nút cảm biến truyền dữ liệu về một Gateway thông qua mạng không dây đa chặng. Khi một nút ở xa Gateway không thể truyền trực tiếp, dữ liệu sẽ được chuyển tiếp qua các nút trung gian.

Hệ thống cần đáp ứng các yêu cầu chính:

- Thu thập nhiệt độ tại nhiều vị trí trong tòa nhà.
- Truyền dữ liệu từ các nút cảm biến về Gateway qua một hoặc nhiều chặng.
- Tổ chức mạng theo kiến trúc Zigbee, sử dụng các vai trò Coordinator, Router và End Device.
- Gateway tiếp nhận dữ liệu và chuyển dữ liệu tới máy tính để hiển thị/giám sát.
- Đánh giá khả năng truyền tin và hoạt động của mạng thông qua các chỉ số như PDR, RTT, RSSI, LQI, độ trễ, khả năng phục hồi và mức tiêu thụ năng lượng.

### 1.3. Mục tiêu triển khai

Nhóm dự kiến xây dựng mô hình gồm **5 bo mạch ESP32-C6**, trong đó:

- 1 nút làm Gateway/ Zigbee Coordinator, khởi tạo và quản lý mạng Zigbee, thu thập dữ liệu.
- 2 nút làm Router, đo nhiệt độ và duy trì khả năng nhận, chuyển tiếp dữ liệu từ node khác.
- 2 nút làm End Device, đo nhiệt độ và gửi dữ liệu.

Các nút cảm biến đo nhiệt độ sử dụng STH40.

Mục tiêu mạng là kiểm chứng được cả truyền trực tiếp một chặng (1-hop) và truyền qua nút trung gian hai chặng (2-hop). Nhóm cũng cần kiểm tra thực tế khả năng định tuyến, chuyển tiếp dữ liệu và phục hồi khi một nút hoặc liên kết bị mất.

---

## 2. Kiến trúc tổng thể của hệ thống

### 2.1. Sơ đồ topology

```text
                    Máy tính hiển thị Dashboard
                            |
                     USB Serial
                            |
                    ESP32-C6 Gateway
                     Coordinator
                       /       \
                      /         \
             ESP32-C6 N1       ESP32-C6 N2
                Router            Router
               + SHT40           + SHT40
                  |                 |
             ESP32-C6 N3       ESP32-C6 N4
              End Device        End Device
               + SHT40           + SHT40
```

Luồng dữ liệu dự kiến:

- N1 → Gateway: 1-hop.
- N2 → Gateway: 1-hop.
- N3 → N1 → Gateway: 2-hop.
- N4 → N2 → Gateway: 2-hop.

Trong mô hình này, N1 và N2 đóng vai trò Router, vừa đo nhiệt độ vừa có khả năng chuyển tiếp gói tin của các nút con. N3 và N4 là End Device, chủ yếu thu thập dữ liệu và gửi về Parent Router.

**Lưu ý về topology:** Hai nhánh N1–Gateway và N2–Gateway cùng các nút con tương ứng tạo thành cấu trúc phân cấp giống cây nếu không có liên kết thay thế giữa các Router. Để chứng minh khả năng Mesh có đường đi dự phòng, cần tạo và kiểm tra thêm các liên kết phù hợp giữa các Router hoặc giữa Router với các nút khác, sau đó thử nghiệm khi một tuyến bị mất. Vì vậy, nhóm cần phân biệt rõ giữa mô hình đa chặng dạng cây và Mesh có khả năng định tuyến thay thế.

### 2.2. Phân công vai trò các nút

| Nút | Phần cứng | Vai trò Zigbee | Chức năng |
|---|---|---|---|
| GW | ESP32-C6 | Coordinator | Khởi tạo mạng, quản lý việc tham gia mạng, nhận dữ liệu và chuyển tiếp lên máy tính |
| N1 | ESP32-C6 + SHT40 | Router | Đo nhiệt độ, tham gia định tuyến và chuyển tiếp dữ liệu từ N3 |
| N2 | ESP32-C6 + SHT40 | Router | Đo nhiệt độ, tham gia định tuyến và chuyển tiếp dữ liệu từ N4 |
| N3 | ESP32-C6 + SHT40 | End Device | Đo nhiệt độ và gửi dữ liệu qua N1 |
| N4 | ESP32-C6 + SHT40 | End Device | Đo nhiệt độ và gửi dữ liệu qua N2 |

Tổng cộng:

- 5 × ESP32-C6-WROOM-1-N8.
- 4 × cảm biến nhiệt độ SHT40.
- Phân công: 1 Gateway/Coordinator, 2 Router và 2 End Device.

### 2.3. Luồng dữ liệu từ cảm biến đến Dashboard

1. SHT40 đo nhiệt độ tại nút cảm biến.
2. Firmware của ESP32-C6 đọc dữ liệu qua giao tiếp I²C.
3. Nút tạo gói dữ liệu ứng dụng, bao gồm ID nút(node_id), số thứ tự gói(seq_num), thời điểm đo(timestamp), nhiệt độ (temp), số chặng truyền (hop_count), nút nguồn gửi dữ liệu (source_id), nút đích (destination_id) và trạng thái(status).
4. End Device gửi gói tin tới Parent Router; Router gửi dữ liệu của chính nó và chuyển tiếp các gói tin cần thiết trong mạng.
5. Zigbee Network Layer đảm nhiệm việc định tuyến và chuyển tiếp gói tin ở tầng mạng.
6. Coordinator/Gateway nhận dữ liệu ứng dụng.
7. Gateway kiểm tra dữ liệu, loại bỏ gói trùng nếu cần, cập nhật trạng thái các nút.
8. Gateway chuyển dữ liệu sang máy tính qua USB Serial.
9. Dashboard hiển thị nhiệt độ và trạng thái hoạt động của từng nút, yêu cầu hiển thị ở trạng thái Online/Offline

---

## 3. Lựa chọn phần cứng và công nghệ truyền thông

### 3.1. Vi điều khiển: ESP32-C6-WROOM-1-N8

MCU ESP32-C6 là vi điều khiển tích hợp kết nối IEEE 802.15.4, phù hợp để triển khai Zigbee, đồng thời có Wi-Fi 6 và Bluetooth LE. Nhờ đó, hệ thống có thể dùng IEEE 802.15.4/Zigbee cho mạng cảm biến và sử dụng UST Serial cho kết nối Gateway với máy tính.

ESP32-C6 có thể được lập trình bằng ESP-IDF và ESP Zigbee SDK của Espressif. SDK cung cấp nền tảng để xây dựng các thiết bị Zigbee với vai trò Coordinator, Router và End Device.

### 3.2. Cảm biến nhiệt độ: SHT40

SHT40 được sử dụng để đo nhiệt độ tại bốn nút cảm biến. Cảm biến giao tiếp với ESP32-C6 thông qua I²C.

Cần kiểm tra:

- Kết nối nguồn và mức logic phù hợp.
- Địa chỉ I²C và khả năng giao tiếp.
- Đọc nhiệt độ ổn định.
- Tần suất lấy mẫu và gửi dữ liệu.
- Sai khác giữa các cảm biến khi đặt trong cùng điều kiện môi trường.

### 3.3. Công nghệ RF: Zigbee trên IEEE 802.15.4

Nhóm lựa chọn Zigbee hoạt động trên nền IEEE 802.15.4 ở băng tần 2.4 GHz.

Các lý do chính:

1. **Phù hợp với mạng đa chặng:** Zigbee hỗ trợ Coordinator, Router và End Device. Router có thể tham gia chuyển tiếp gói tin, giúp mở rộng phạm vi phủ sóng qua nhiều chặng.
2. **Phù hợp với lưu lượng dữ liệu nhỏ:** Với tốc độ PHY 250 kbps ở băng tần 2.4 GHz là đủ cho lưu lượng dự kiến của hệ thống.
3. **Hỗ trợ thiết bị công suất thấp:** End Device có thể hoạt động theo cơ chế Sleepy End Device để giảm năng lượng tiêu thụ. Router cần duy trì khả năng nhận và chuyển tiếp nên thường phải hoạt động liên tục.
4. **Tích hợp trên ESP32-C6:** ESP32-C6 có radio IEEE 802.15.4 và được hỗ trợ bởi ESP Zigbee SDK, do đó không cần bổ sung một module RF Zigbee rời.
5. **Phù hợp với mô hình trong tòa nhà:** Có thể bố trí Router trung gian để đưa dữ liệu từ các phòng ở xa về Gateway. Tuy nhiên, tường, vật cản và nhiễu Wi-Fi 2.4 GHz có thể ảnh hưởng đến chất lượng liên kết nên cần khảo sát thực tế.

Ví dụ ước lượng lưu lượng ứng dụng: giả sử mỗi nút gửi khoảng 32 byte mỗi 10 giây, với 4 nút cảm biến thì tổng payload trung bình là:

\[
R = \frac{32 \times 8 \times 4}{10} = 102.4\ \text{bit/s}
\]

Đây chỉ là lưu lượng payload ứng dụng, chưa tính overhead của các tầng giao thức, ACK và các gói quản lý mạng.

### 3.4. So sánh Zigbee với một số công nghệ RF khác

| Công nghệ | Ưu điểm | Hạn chế đối với đề tài | Đánh giá |
|---|---|---|---|
| Zigbee | Hỗ trợ mạng Mesh/đa chặng; có Router chuyển tiếp; phù hợp dữ liệu cảm biến nhỏ; hỗ trợ thiết bị công suất thấp | Hoạt động ở 2.4 GHz nên chịu ảnh hưởng của Wi-Fi và vật cản; cần cấu hình và kiểm thử mạng | Phù hợp nhất với mục tiêu hiện tại |
| Wi-Fi | Băng thông cao; dễ kết nối Gateway với PC hoặc mạng IP | Wi-Fi AP/Station thông thường không tự tạo mạng Mesh đa chặng; tiêu thụ năng lượng thường cao hơn | Phù hợp cho Gateway-to-PC hơn là mạng cảm biến đa chặng |
| LoRaWAN | Tầm truyền xa; phù hợp dữ liệu nhỏ và thiết bị pin | Kiến trúc phổ biến là Star-of-Stars, không hướng tới Router Mesh đa chặng | Không khớp trực tiếp với yêu cầu Mesh |
| Thread | Dựa trên IEEE 802.15.4; hỗ trợ IPv6 và mạng Mesh; tiêu thụ năng lượng thấp | Hướng tới hệ sinh thái IP/Border Router; các lợi ích IPv6 không phải trọng tâm của mô hình nhỏ này | Là lựa chọn thay thế đáng cân nhắc |
| Bluetooth Mesh | Hỗ trợ mạng nhiều nút và cơ chế chuyển tiếp; có cơ chế Low Power Node | Cơ chế provisioning, model và vận hành có thể làm tăng độ phức tạp triển khai | Có thể dùng nhưng không trực tiếp khớp với kiến trúc Zigbee đã chọn |

**Kết luận lựa chọn:** Zigbee là lựa chọn phù hợp nhất với các ràng buộc của đề tài: dữ liệu nhiệt độ nhỏ, cần truyền đa chặng, cần Router chuyển tiếp và phần cứng ESP32-C6 hỗ trợ IEEE 802.15.4. Điều này không có nghĩa Zigbee luôn tốt hơn Thread, Bluetooth Mesh, Wi-Fi hay LoRaWAN trong mọi ứng dụng; kết luận chỉ áp dụng cho mục tiêu và cấu hình của dự án này.

### 3.5. Nguồn cấp

Định hướng ban đầu là sử dụng pin 18650 kết hợp LDO cho các nút cảm biến. Tuy nhiên, cần đánh giá riêng theo vai trò:

- **End Device:** Có thể ngủ giữa các lần đo/gửi nếu cấu hình Sleepy End Device phù hợp, do đó có tiềm năng tiết kiệm năng lượng.
- **Router:** Cần sẵn sàng nhận và chuyển tiếp gói tin, thường phải duy trì radio hoạt động nên tiêu thụ năng lượng cao hơn End Device, sử dụng apdapter nhằm cấp nguồn liên tục.
- **Coordinator/Gateway:** Cần cấp nguồn ổn định và liên tục, vì đây là nút trung tâm của mạng.

Cần đo dòng tiêu thụ thực tế của từng loại nút ở các trạng thái hoạt động khác nhau trước khi ước lượng thời lượng pin.
---

## 4. Thiết kế mạng Zigbee và giao thức dữ liệu

### 4.1. Các vai trò trong mạng

- **Coordinator:** Khởi tạo mạng Zigbee, lựa chọn các tham số mạng, cho phép thiết bị tham gia và đóng vai trò điểm tập trung dữ liệu.
- **Router:** Tham gia mạng, duy trì khả năng nhận gói tin và chuyển tiếp gói tin ở tầng mạng.
- **End Device:** Tham gia mạng thông qua Parent Router, chủ yếu gửi/nhận dữ liệu ứng dụng và có thể ngủ để tiết kiệm năng lượng nếu được cấu hình phù hợp.

### 4.2. Thiết kế gói dữ liệu ứng dụng

Cấu trúc gói dữ liệu truyền đi dạng json gồm các trường dữ liệu sau:

| Trường | Ý nghĩa | Mục đích |
|---|---|---|
| Node ID | Định danh nút gửi | Xác định nút cảm biến |
| Hope Count | Số chặng truyền |
| Source ID | Nút nguồn gửi dữ liệu |
| Destination ID | Nút đích |
| Sequence Number | Số thứ tự gói tin | Phát hiện gói trùng hoặc gói bị thiếu |
| Timestamp | Thời điểm đo hoặc gửi | Phân tích thời gian và độ trễ |
| Temperature | Giá trị nhiệt độ | Dữ liệu đo chính |
| Status | Trạng thái cảm biến/nút | Phát hiện lỗi hoặc dữ liệu không hợp lệ |

### 4.3. Chu kỳ lấy mẫu và truyền dữ liệu ban đầu

Thông số khởi đầu để thử nghiệm:

- Chu kỳ lấy mẫu nhiệt độ: 5 giây.
- Chu kỳ gửi dữ liệu: 10 giây.
- Timeout để đánh dấu nút Offline: có thể bắt đầu thử với 35 giây.

Các thông số trên là giá trị ban đầu để xây dựng và kiểm thử, không phải thông số tối ưu cố định. Có thể điều chỉnh theo tốc độ cập nhật mong muốn, độ tin cậy của mạng và mức tiêu thụ năng lượng.

### 4.4. Xử lý dữ liệu tại Gateway

Gateway có thể thực hiện các chức năng:

1. Nhận gói dữ liệu từ các nút.
2. Kiểm tra định dạng và trạng thái dữ liệu.
3. Dùng cặp `Node ID + Sequence Number` để nhận diện gói trùng.
4. Lưu thời điểm nhận gói gần nhất của từng nút.
5. Cập nhật trạng thái Online/Offline theo timeout.
6. Chuyển dữ liệu hợp lệ lên máy tính/Dashboard.

### 4.5. Định tuyến và kiểm chứng truyền đa chặng

ESP Zigbee SDK và Zigbee Network Layer đảm nhiệm các chức năng định tuyến/chuyển tiếp ở tầng mạng. 

Cần phân biệt hai việc:

- **Chuyển tiếp ở tầng mạng:** Router chuyển tiếp gói tin theo cơ chế của Zigbee.
- **Nhận dữ liệu ứng dụng:** Callback ứng dụng tại Router không nhất thiết được gọi cho mọi gói tin mà Router chỉ chuyển tiếp ở tầng mạng.

Do đó, để chứng minh N3 thực sự truyền qua N1 trước khi tới Gateway, không nên chỉ dựa vào log callback ứng dụng của N1. Có thể kiểm chứng bằng thông tin parent/neighbor/route của mạng, log phù hợp ở tầng mạng hoặc dùng bộ sniff IEEE 802.15.4/Zigbee để quan sát đường đi của gói tin.

### 4.6. Kênh truyền và nhiễu

Zigbee 2.4 GHz có các kênh 11–26. Nhóm nên khảo sát mức độ sử dụng/nhiễu của Wi-Fi tại khu vực thử nghiệm rồi lựa chọn kênh phù hợp. Không nên mặc định một kênh luôn tốt nhất cho mọi môi trường.

---

## 5. Kế hoạch triển khai theo các giai đoạn

Kế hoạch dự kiến kéo dài **13 tuần**, chia thành ba nhóm công việc chính.

### 5.1. SV1 – Phần cứng và nguồn

| Thời gian | Công việc | Kết quả cần đạt |
|---|---|---|
| Tuần 1–4 | Khảo sát ESP32-C6, SHT40, pin 18650 và LDO; thiết kế sơ đồ khối, sơ đồ kết nối và phương án nguồn | Chốt cấu hình phần cứng và thiết kế nguyên lý |
| Tuần 5–7 | Lắp ráp 5 nút; tích hợp 4 cảm biến SHT40; kiểm tra I²C, nguồn cấp và dòng tiêu thụ | Các nút phần cứng hoạt động độc lập |
| Tuần 8–10 | Hoàn thiện bố trí phần cứng, kiểm tra hoạt động trong điều kiện triển khai mô phỏng | Bộ nút ổn định để tích hợp toàn hệ thống |
| Tuần 11–13 | Đo dòng tiêu thụ, đánh giá năng lượng và ước lượng thời lượng pin; hoàn thiện tài liệu phần cứng | Báo cáo phần cứng và năng lượng |

### 5.2. SV2 – RF, kiến trúc mạng và firmware

| Thời gian | Công việc | Kết quả cần đạt |
|---|---|---|
| Tuần 1–2 | So sánh Zigbee với Thread, Bluetooth Mesh, Wi-Fi và LoRaWAN; đưa ra lý do lựa chọn | Báo cáo khảo sát và lựa chọn công nghệ RF |
| Tuần 2–3 | Nghiên cứu IEEE 802.15.4, các tầng PHY/MAC/NWK/APS/ZDO, vai trò thiết bị và ESP Zigbee SDK | Nắm được kiến trúc giao thức và môi trường phát triển |
| Tuần 3–4 | Thiết kế topology, các đường truyền dự kiến và định dạng gói dữ liệu | Sơ đồ mạng và đặc tả packet |
| Tuần 5 | Xây dựng firmware Coordinator: khởi tạo mạng, PAN ID, channel, bảo mật và cho phép thiết bị tham gia | Coordinator tạo và quản lý mạng |
| Tuần 5–6 | Xây dựng firmware Router/End Device; kết nối SHT40, đọc nhiệt độ và gửi dữ liệu | Các loại nút có thể tham gia mạng và gửi dữ liệu |
| Tuần 6 | Kiểm tra truyền 1-hop từ N1 và N2 về Gateway | Truyền trực tiếp hoạt động |
| Tuần 7 | Nghiên cứu và kiểm chứng cơ chế NWK routing/forwarding | Có bằng chứng về cơ chế chuyển tiếp |
| Tuần 8 | Tích hợp 5 nút và kiểm chứng truyền 2-hop | N3→N1→GW và N4→N2→GW hoạt động |
| Tuần 8–10 | Bổ sung lọc gói trùng, quản lý trạng thái nút, heartbeat/timeout và xử lý Offline | Dữ liệu và trạng thái nút được quản lý |
| Tuần 10 | Kiểm thử lỗi, mất Router, mất End Device, rejoin và phục hồi tuyến | Đánh giá được hành vi khi mạng có sự cố |
| Tuần 11–12 | Đánh giá PDR, RTT, RSSI/LQI, tải mạng, khoảng cách và vật cản; so sánh 1-hop với 2-hop | Bộ kết quả đánh giá hiệu năng |
| Tuần 13 | Chuẩn hóa mã nguồn, hướng dẫn build/flash, log và video minh họa | Firmware và tài liệu hoàn chỉnh |

### 5.3. SV3 – Gateway, Dashboard và kiểm thử hệ thống

| Thời gian | Công việc | Kết quả cần đạt |
|---|---|---|
| Tuần 1–4 | Thiết kế kiến trúc Gateway–PC, giao diện trao đổi dữ liệu và kế hoạch kiểm thử | Đặc tả giao tiếp và thiết kế Dashboard |
| Tuần 5–7 | Xây dựng phần nhận dữ liệu tại Gateway, giao tiếp với PC và Dashboard cơ bản | PC nhận và hiển thị được dữ liệu |
| Tuần 8–10 | Tích hợp toàn hệ thống, hiển thị nhiệt độ theo nút và trạng thái Online/Offline | Hệ thống hoạt động đồng bộ |
| Tuần 11–13 | Kiểm thử tổng thể, tạo đồ thị kết quả, quay video demo và hoàn thiện báo cáo | Báo cáo và sản phẩm trình diễn |

### 5.4. Các mốc kiểm tra chính

| Mốc | Thời gian | Tiêu chí |
|---|---|---|
| Design Review | Tuần 4 | Có sơ đồ khối, topology, thiết kế phần cứng và định dạng gói dữ liệu |
| 1-hop Demo | Tuần 6 | N1 và N2 gửi dữ liệu trực tiếp về Gateway |
| 2-hop Demo | Tuần 8 | Chứng minh được N3→N1→GW và N4→N2→GW |
| System Integration | Tuần 10 | Tích hợp mạng, Gateway và Dashboard |
| Evaluation Complete | Tuần 12 | Hoàn thành các phép đo và phân tích hiệu năng |
| Final Demo | Tuần 13 | Hoàn thiện demo, báo cáo và tài liệu |

---

## 6. Kế hoạch kiểm thử và đánh giá hiệu năng

Mục tiêu của phần đánh giá là chứng minh mạng không chỉ truyền được dữ liệu mà còn hoạt động ổn định trong các điều kiện khác nhau.

### 6.1. Các chỉ số đánh giá

| Chỉ số | Ý nghĩa | Cách đánh giá |
|---|---|---|
| PDR (Packet Delivery Ratio) | Tỷ lệ gói tin gửi đi được Gateway nhận hợp lệ | Số gói hợp lệ nhận được / số gói đã gửi × 100% |
| PLR (Packet Loss Ratio) | Tỷ lệ gói tin bị mất | 100% − PDR |
| RTT (Round-Trip Time) | Thời gian từ lúc gửi yêu cầu đến khi nhận ACK/phản hồi | Đo thời điểm gửi và nhận phản hồi bằng cùng đồng hồ tại nút nguồn |
| RSSI | Mức công suất tín hiệu nhận được | Ghi nhận chỉ số RSSI của liên kết nếu SDK/phần cứng cung cấp |
| LQI | Chỉ số chất lượng liên kết | Ghi nhận LQI; không suy ra trực tiếp RSSI từ LQI hoặc ngược lại |
| Energy/Current | Mức tiêu thụ năng lượng | Đo dòng ở các trạng thái hoạt động và ước lượng thời lượng pin |
| Recovery Time | Thời gian phát hiện và phục hồi sau sự cố | Ngắt Router/liên kết, ghi thời gian phát hiện và thời gian mạng hoạt động lại |

Với PDR, cần xác định rõ số gói duy nhất hợp lệ nhận được, tránh tính gói trùng nhiều lần. Có thể dùng `Node ID + Sequence Number` để đối chiếu.

Đối với RTT, nên dùng cùng đồng hồ ở nút nguồn để ghi thời điểm gửi và nhận ACK. Không lấy timestamp từ hai thiết bị chưa đồng bộ làm phép đo RTT trực tiếp.

### 6.2. Ma trận kiểm thử đề xuất

| Nhóm thử nghiệm | Cấu hình | Mục tiêu |
|---|---|---|
| 1-hop | N1→GW; N2→GW | Đo hiệu năng truyền trực tiếp |
| 2-hop | N3→N1→GW; N4→N2→GW | Kiểm chứng và đánh giá truyền qua Router |
| Tải mạng | Lần lượt 1, 2, 3 và 4 nút gửi dữ liệu | Đánh giá ảnh hưởng của số lượng nút |
| Khoảng cách | Thay đổi khoảng cách giữa các nút | Xác định ảnh hưởng của khoảng cách |
| Vật cản | Thử trong các điều kiện có/không có tường hoặc vật cản | Đánh giá môi trường trong nhà |
| Mất nút | Tắt một End Device hoặc Router | Đánh giá phát hiện lỗi và ảnh hưởng đến mạng |
| Phục hồi | Bật lại nút hoặc khôi phục liên kết | Đánh giá rejoin, route repair và thời gian phục hồi |
| Năng lượng | Đo Coordinator, Router và End Device ở các trạng thái | So sánh mức tiêu thụ theo vai trò |

Có thể bắt đầu với **100 gói tin cho mỗi nút/cấu hình thử nghiệm**, sau đó tăng số lượng nếu cần độ tin cậy thống kê tốt hơn.

### 6.3. Kiểm thử khả năng Mesh và phục hồi

Cần lưu ý rằng End Device không nhất thiết tự động chuyển sang Parent Router khác ngay khi Parent hiện tại bị mất. Hành vi rejoin và lựa chọn Parent phụ thuộc cấu hình, stack và trạng thái mạng; nhóm phải kiểm thử thực tế.

Ngoài ra, hai nhánh riêng biệt N3→N1→GW và N4→N2→GW chưa đủ để chứng minh mạng có đường đi dự phòng. Để đánh giá Mesh đúng nghĩa, nhóm nên:

1. Xác định các liên kết Router có thể hình thành trong phạm vi thử nghiệm.
2. Kiểm tra bảng neighbor/route hoặc thông tin mạng tương ứng.
3. Tạo tình huống mất một liên kết hoặc tắt một Router.
4. Quan sát xem mạng có tìm được tuyến thay thế hay không.
5. Ghi nhận thời gian gián đoạn, tỷ lệ gói mất và thời gian phục hồi.

Nếu phần cứng hoặc thời gian không đủ để triển khai đường dự phòng, cần mô tả trung thực hệ thống là mạng Zigbee đa chặng dạng cây trong phạm vi thử nghiệm, thay vì khẳng định đã chứng minh Mesh có khả năng tự phục hồi.

### 6.4. Những yếu tố cần kiểm soát khi đo

- Cố định chu kỳ lấy mẫu và chu kỳ gửi trong từng phép thử.
- Ghi lại số gói đã gửi, số gói nhận được và số gói trùng.
- Ghi rõ khoảng cách, vị trí đặt nút, vật cản và kênh Zigbee.
- Thực hiện các phép thử trong điều kiện có thể lặp lại.
- Đo riêng mức tiêu thụ năng lượng của Router và End Device.
- Phân biệt RSSI/LQI của từng liên kết với chất lượng truyền end-to-end.
- Lưu log thô để có thể phân tích và vẽ đồ thị sau thử nghiệm.

---

## 7. Sản phẩm cuối cùng cần đạt được

Kết thúc dự án, nhóm cần hoàn thành các sản phẩm và kết quả sau:

1. **Bộ phần cứng hoàn chỉnh**
   - 5 bo mạch ESP32-C6-WROOM-1-N8.
   - 4 cảm biến nhiệt độ SHT40 được tích hợp tại các nút cảm biến.
   - Phương án cấp nguồn cho các nút, kèm kết quả đo dòng tiêu thụ và ước lượng thời lượng pin nếu sử dụng pin 18650.

2. **Mạng Zigbee hoạt động**
   - 1 Coordinator/Gateway.
   - 2 Router.
   - 2 End Device.
   - Các nút có thể tham gia mạng và trao đổi dữ liệu theo đúng vai trò.

3. **Chứng minh truyền dữ liệu đa chặng**
   - Truyền 1-hop: N1→GW và N2→GW.
   - Truyền 2-hop: N3→N1→GW và N4→N2→GW.
   - Có log hoặc bằng chứng kỹ thuật xác nhận cơ chế chuyển tiếp ở tầng mạng.
   - Nếu tuyên bố có Mesh dự phòng, phải có kết quả kiểm thử tuyến thay thế và phục hồi khi mất liên kết/nút.

4. **Gateway tiếp nhận và xử lý dữ liệu**
   - Nhận dữ liệu từ các nút.
   - Phân biệt dữ liệu theo Node ID.
   - Phát hiện gói trùng bằng Node ID và Sequence Number.
   - Theo dõi thời điểm nhận gần nhất và trạng thái Online/Offline.
   - Chuyển dữ liệu tới máy tính qua Wi-Fi hoặc Serial.

5. **Dashboard giám sát**
   - Hiển thị nhiệt độ của từng nút.
   - Hiển thị trạng thái Online/Offline.
   - Có khả năng quan sát dữ liệu cập nhật theo thời gian thực hoặc gần thời gian thực.
   - Có thể lưu hoặc xuất dữ liệu phục vụ phân tích.

6. **Báo cáo đánh giá hiệu năng**
   - Kết quả PDR và PLR.
   - Kết quả RTT/độ trễ.
   - RSSI và LQI của các liên kết nếu thu thập được.
   - So sánh 1-hop và 2-hop.
   - Đánh giá ảnh hưởng của khoảng cách, vật cản và số lượng nút.
   - Kết quả kiểm thử mất nút, rejoin và phục hồi mạng.
   - Đánh giá dòng tiêu thụ và năng lượng theo vai trò Coordinator, Router và End Device.

7. **Mã nguồn và tài liệu triển khai**
   - Firmware cho Coordinator, Router và End Device.
   - Mã nguồn Gateway và Dashboard.
   - Hướng dẫn cài đặt môi trường, build và flash firmware.
   - Sơ đồ kết nối phần cứng và cấu hình mạng.
   - Log và dữ liệu thử nghiệm.
   - Video demo mô tả hoạt động của hệ thống.

**Tiêu chí hoàn thành cốt lõi:** hệ thống phải thu thập được nhiệt độ từ bốn nút cảm biến, truyền dữ liệu về Gateway qua cả đường 1-hop và 2-hop, hiển thị được dữ liệu trên máy tính và có kết quả đo kiểm định lượng về độ tin cậy, chất lượng liên kết, độ trễ và năng lượng.
