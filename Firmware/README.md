# Tổng hợp firmware WSN Zigbee

Firmware ESP32-C6 thu thập nhiệt độ SHT40, chuyển report qua Zigbee và xuất JSON theo dòng từ Coordinator sang máy tính. Các bước setup, nạp bo và đo kiểm nằm trong [hướng dẫn sử dụng](HUONG_DAN_SU_DUNG_VA_KIEM_THU.md).

## Cấu hình hệ thống

| Profile | Node ID | Vai trò Zigbee | Thư viện | Cảm biến |
|---|---:|---|---|---|
| gw | 0 | Coordinator | ZCZR | — |
| n1 | 1 | Router | ZCZR | SHT40 |
| n2 | 2 | Router | ZCZR | SHT40 |
| n3 | 3 | End Device | ZED | SHT40 |
| n4 | 4 | End Device | ZED | SHT40 |

- Target **esp32c6**, ESP-IDF **5.4.5**, Zigbee **1.6.8**, ZBOSS **1.6.4**. [Manifest](main/idf_component.yml) chấp nhận IDF 5.4.5 đến trước 5.6.0. [Lock](dependencies.lock) được resolve trên 5.4.5.
- Flash mặc định **4 MB**. [Bảng partition](partitions.csv) có app factory **2 MiB**, vùng lưu Zigbee riêng và kết thúc tại **0x221000**. Layout không có OTA slot.
- Zigbee kênh **13**, PAN ID khi tạo mạng **0x1234**, Extended PAN **0x57534E54454D5001**. GW mở join **180 s** khi khởi động; nhấn nút BOOT (GPIO9) để mở lại. Các bo dùng cùng kênh và Extended PAN ID.
- Lấy mẫu mỗi **5 s**, gửi mỗi **10 s**, Offline sau **35 s** không có report mới. GPIO6 SDA, GPIO7 SCL, I²C **100 kHz**, SHT40 mặc định **0x44**. Xem [Kconfig](main/Kconfig.projbuild) và [checklist PCB](../Hardware/README.md).

## Kiến trúc và trạng thái mạng

1. Task sensor đọc SHT40 và kiểm CRC trên I²C. Lỗi cảm biến sinh report có trạng thái sensor_error và nhiệt độ null.
2. Task transport phân mảnh report và chờ ACK. Router vừa gửi dữ liệu cảm biến của mình vừa chuyển tiếp gói của các node khác ở tầng Zigbee NWK.
3. GW nhận mảnh qua callback Zigbee, chuyển vào queue và ráp gói trong task gateway. Mỗi Node ID có một slot ráp gói. Task Serial xuất dữ liệu từ queue riêng.
4. Khi node đã Offline, GW chấp nhận boot_id bất kỳ (kể cả nhỏ hơn sau erase-flash); boot_id đầu tiên sau khi xóa NVS được chọn ngẫu nhiên. GW dùng khóa **node_id, boot_id, seq_num** và cửa sổ 64 sequence để chống trùng, kể cả report đến đảo thứ tự trong cửa sổ. Sequence uint32 có thể quay vòng. Gói cũ hoặc trùng không gia hạn Online. Report sensor_error hợp lệ vẫn duy trì trạng thái Online.
5. Zigbee BDB khôi phục mạng đã lưu hoặc tạo/join mạng mới. Khi mất link, firmware xóa cờ ready và lên lịch khởi tạo lại. Cờ ready sau khôi phục trạng thái lưu chưa xác nhận đã có traffic qua radio.

Các tuyến mục tiêu là **N3 → N1 → GW** và **N4 → N2 → GW**. Parent do stack chọn. Permit join có thể giới hạn nơi nhận association, còn đường NWK có thể đổi trong lúc chạy hoặc rejoin. Chưa có cơ chế chọn Router qua lệnh điều khiển trên GW.

## Report qua Zigbee

Report JSON v1 có đúng 10 khóa, dùng đối tượng phẳng, tối đa **383 byte**. **boot_id** là counter NVS uint32 khác 0. **seq_num** là uint32. **timestamp** là uptime lúc lấy mẫu tính bằng ms, tối đa 2⁵³−1. **temperature** là số °C từ −40 đến 125 khi status=ok, hoặc null khi status=sensor_error. **node_id** nằm trong 1–4, **source_id** bằng node_id, **destination_id** bằng 0, **hop_count** hiện luôn null. Encoder và decoder nằm tại [wsn_protocol.c](main/protocol/wsn_protocol.c).

ZCL dùng endpoint **1**, HA profile **0x0104**, cluster **0xFFF1**, command **0x00** cho mảnh report và **0x01** cho ACK. Payload là OCTET_STRING, bắt đầu bằng một byte độ dài. Frame bên trong dùng các trường sau.

| Offset | Byte | Trường |
|---:|---:|---|
| 0 | 1 | Phiên bản transport = 1 |
| 1 | 1 | Node ID |
| 2 | 4 | Boot ID, little-endian |
| 6 | 4 | Sequence, little-endian |
| 10 | 1 | Chỉ số mảnh từ 0 |
| 11 | 1 | Tổng số mảnh |
| 12 | 1–40 | Dữ liệu JSON, không kèm NUL |

ACK gồm 10 byte đầu của header. Mỗi report có tối đa 10 mảnh, bộ ráp có timeout **3 s**. GW ACK report mới hoặc trùng hợp lệ. Node chờ tối đa **4 s**; nếu hết hạn thì gửi lại toàn bộ report (log RETRY), tối đa `WSN_ACK_RETRIES` lần (mặc định 2), sau đó mới ghi ACK_TIMEOUT. GW ACK lại report trùng nhưng không xuất lại lên PC. Trong log ACK, `rtt_ms` tính từ lần gửi cuối, `total_ms` từ lần gửi đầu. Đo PDR cần tính cả tác động của phân mảnh và đối chiếu TX log với dữ liệu GW. [Mã transport](main/protocol/wsn_transport.c).

## Serial v1

Mỗi record là một JSON object trên một dòng. Console có thể xen log văn bản. Record **type=data** chứa 10 trường report và các trường dưới đây.

| Trường | Giá trị |
|---|---|
| type, online | "data", true |
| source_addr | Địa chỉ NWK của nguồn ứng dụng |
| received_ms | Uptime GW lúc xử lý report, ms |
| rssi, lqi | Hiện xuất null |
| rx_unique, rx_duplicate, rx_stale | Bộ đếm của phiên boot nguồn đang theo dõi trong RAM GW |

Record **type=status** có đúng bốn trường: type, node_id, online, received_ms. GW phát status Offline ban đầu cho bốn node, rồi phát khi trạng thái thay đổi. Ví dụ cho cả hai loại record có trong [README dự án](../README.md#định-dạng-bản-tin).

Receiver kiểm tra Serial v1, lưu data và status trong SQLite, ánh xạ Node ID số sang N1–N4. DB giữ khóa chống trùng **run_id, node_id, boot_id, seq** và lưu nhiệt độ lỗi là NULL. Counter 64-bit và uptime GW được lưu dạng chuỗi thập phân để giữ chính xác. Format PC cũ có chế độ legacy riêng và database cũ được backup trước migration. [Hướng dẫn phần mềm PC](../Software-Test/README.md).

ACK xác nhận xử lý tại GW. Khi queue Serial đầy, report có thể đã được ACK mà PC chưa lưu. Uptime node, uptime GW và UTC lúc PC nhận là ba mốc thời gian riêng. RTT lấy từ log ACK ở node gửi.

## Log và giới hạn đo

- **TX, ACK, ACK_TIMEOUT** tại nguồn để đếm report, đối chiếu theo node/boot/sequence và lấy RTT.
- **LINK, ROUTE** để xem neighbor, RSSI/LQI và next hop. LQI và RSSI trong bảng neighbor mô tả liên kết tại thiết bị quan sát. Độ sâu của neighbor không xác định số hop của report. SDK 1.6.8 có RSSI trong header ZCL, còn cách lấy giá trị đại diện cho report nhiều mảnh cần xác minh.
- **WSN_STACK** ghi số byte stack trống tối thiểu mỗi 30 s cho serial/gateway trên GW và transport trên node. Cần đo dưới tải và khi kết nối gián đoạn.
- N3/N4 hiện luôn bật RX khi rảnh. Thời lượng pin cần đo trên bo. Chế độ Sleepy ED cần kiểm tra đồng thời chế độ nguồn, poll parent và ACK timeout.

## Kết quả kiểm chứng

Ngày **07/12/2026**, cả **5/5 profile** build và link thành công trên Windows với ESP-IDF 5.4.5 và flash 4 MB. Binary GW **589.008 byte**, N1/N2 **597.952 byte** mỗi profile, N3/N4 **481.088 byte** mỗi profile. Đã kiểm tra Node ID, ZCZR/ZED và kích thước app partition.

- **Host C đạt**, gồm JSON, transport, ACK, network, CRC SHT40 và 20.000 đầu vào lỗi.
- **4/4 test công cụ firmware** và **18/18 test phần mềm PC đạt**. Test contract dùng report do encoder C sinh và envelope GW do bộ test bổ sung. Bốn kịch bản Streamlit đã chạy bằng AppTest.
- **Chưa có kết quả trên bo thật** cho SHT40/I²C, Serial đầu-cuối, RF, 2-hop, rejoin, stack dưới tải hoặc năng lượng. [Quy trình kiểm thử](HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#kiểm-thử-trên-bo).
