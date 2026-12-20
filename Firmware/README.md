# Tổng hợp firmware WSN Zigbee

Firmware ESP32-C6 thu thập nhiệt độ SHT40, chuyển report qua Zigbee và xuất JSON theo dòng từ Coordinator sang máy tính. Các bước setup, nạp bo và quy trình đo **T1–T8** nằm trong [hướng dẫn sử dụng](HUONG_DAN_SU_DUNG_VA_KIEM_THU.md).

## Cấu hình hệ thống

| Profile | Node ID | Vai trò Zigbee | Thư viện | Cảm biến |
|---|---:|---|---|---|
| gw | 0 | Coordinator | ZCZR | — |
| n1 | 1 | Router | ZCZR | SHT40 |
| n2 | 2 | Router | ZCZR | SHT40 |
| n3 | 3 | End Device | ZED | SHT40 |
| n4 | 4 | End Device | ZED | SHT40 |

- Target **esp32c6**, ESP-IDF **5.5.1** (đang dùng; [manifest](main/idf_component.yml) chấp nhận 5.4.5 đến trước 5.6.0), Zigbee **1.6.8**, ZBOSS **1.6.4**. [Lock](dependencies.lock) được resolve trên 5.5.1.
- Flash mặc định **4 MB**. [Bảng partition](partitions.csv) có app factory **2 MiB**, vùng lưu Zigbee riêng và kết thúc tại **0x221000**. Layout không có OTA slot.
- Zigbee kênh **13**, PAN ID khi tạo mạng **0x1234**, Extended PAN **0x57534E54454D5001**. GW mở join **180 s** khi khởi động; nhấn nút BOOT (GPIO9) để mở lại. Các bo dùng cùng kênh và Extended PAN ID.
- Lấy mẫu mỗi **5 s**, gửi mỗi **10 s**. GPIO6 SDA, GPIO7 SCL, I²C **100 kHz**, SHT40 mặc định **0x44**. Xem [Kconfig](main/Kconfig.projbuild) và [checklist PCB](../Hardware/README.md).
- Offline tối thiểu **35 s**. GW giãn timeout của từng node thành **3 × chu kỳ + 5 s** khi node báo chu kỳ dài hơn (`period_ms` trong report), nên node 60 s không bị báo Offline sai.
- Node chờ ACK **4 s**, gửi lại tối đa **2 lần** (`WSN_ACK_TIMEOUT_MS`, `WSN_ACK_RETRIES`). End Device poll parent mỗi **3 s** (`WSN_ED_POLL_MS`).

### Biến thể cho thí nghiệm

`tools/build.py` tạo thư mục build riêng cho mỗi biến thể, nên không lẫn sdkconfig với profile thường:

| Lệnh | Thư mục | Dùng cho |
|---|---|---|
| `python tools/build.py n1 --report-ms 2000 build` | build/n1-r2000 | T4: tải cao, đủ 100 report nhanh |
| `python tools/build.py n3 --report-ms 60000 build` | build/n3-r60000 | T7: so sánh 2 chu kỳ gửi |
| `python tools/build.py n3 --sleepy build` | build/n3-sleepy | T7: End Device ngủ (light sleep) |
| `python tools/build.py n3 --sleepy --report-ms 60000 --poll-ms 5000 build` | build/n3-r60000-p5000-sleepy | T7: kết hợp |
| `python tools/build.py n1 --set WSN_ACK_RETRIES=0 build` | build/n1-wsnackretries0 | Đo PDR không gửi lại |

Khi đổi chu kỳ gửi mà không chỉ định `--sample-ms`, chu kỳ lấy mẫu bằng chu kỳ gửi (mỗi report một mẫu, không thức dậy thêm). Nạp biến thể bằng cùng tùy chọn, ví dụ `python tools/build.py n3 --sleepy flash monitor --port COM8`.

**Sleepy End Device** (`--sleepy`, chỉ n3/n4): bật `PM_ENABLE`, tickless idle, `IEEE802154_SLEEP_ENABLE` và `PM_PROFILING` ([sleepy.defaults](config/sleepy.defaults)). Radio tắt giữa các lần poll, chip vào light sleep khi stack Zigbee báo `CAN_SLEEP`. ACK của GW nằm chờ ở parent đến lần poll kế tiếp, nên timeout ACK tự cộng thêm `WSN_ED_POLL_MS` và RTT tăng. Đây là đánh đổi năng lượng – độ trễ cần trình bày trong T7. Console USB ngắt quãng khi chip ngủ. Chế độ này **chưa được chạy trên bo**, cần kiểm tra join, poll và ACK trước khi đo.

## Kiến trúc và trạng thái mạng

1. Task sensor đọc SHT40 và kiểm CRC trên I²C. Lỗi cảm biến sinh report có trạng thái sensor_error và nhiệt độ null. Task ngủ đến đúng thời điểm lấy mẫu/gửi kế tiếp, không polling. Nếu report trước còn đang chờ ACK hoặc node chưa join, report mới bị bỏ qua (log `SKIP`) và **seq_num không tăng**.
2. Task transport phân mảnh report, chờ ACK và gửi lại. Ngay trước khi phát, nó điền telemetry do node tự đo: next hop (ED: parent; Router: GW nếu là neighbor, nếu không thì next hop của route tới 0x0000), RSSI/LQI tới next hop, RTT của report trước, số lần gửi lại và số report bỏ cuộc. Router còn chuyển tiếp gói của node khác ở tầng Zigbee NWK.
3. GW nhận mảnh qua callback Zigbee, chuyển vào queue và ráp gói trong task gateway. Mỗi Node ID có một slot ráp gói. Task Serial xuất dữ liệu từ queue riêng.
4. Khi node đã Offline, GW chấp nhận boot_id bất kỳ (kể cả nhỏ hơn sau erase-flash); boot_id đầu tiên sau khi xóa NVS được chọn ngẫu nhiên. GW dùng khóa **node_id, boot_id, seq_num** và cửa sổ 64 sequence để chống trùng, kể cả report đến đảo thứ tự trong cửa sổ. Sequence uint32 có thể quay vòng. Gói cũ hoặc trùng không gia hạn Online. Report sensor_error hợp lệ vẫn duy trì trạng thái Online.
5. Zigbee BDB khôi phục mạng đã lưu hoặc tạo/join mạng mới. Khi mất link, firmware xóa cờ ready và lên lịch khởi tạo lại. Cờ ready sau khôi phục trạng thái lưu chưa xác nhận đã có traffic qua radio.

Các tuyến mục tiêu là **N3 → N1 → GW** và **N4 → N2 → GW**. Parent do stack chọn. Permit join có thể giới hạn nơi nhận association, còn đường NWK có thể đổi trong lúc chạy hoặc rejoin. Chưa có cơ chế chọn Router qua lệnh điều khiển trên GW.

## Report qua Zigbee

Report JSON là đối tượng phẳng, tối đa **383 byte**, có hai phiên bản. GW nhận cả hai, nên node chưa nạp lại vẫn hoạt động:

- **v1 (10 khóa):** v, node_id, boot_id, seq_num, timestamp, temperature, status, hop_count, source_id, destination_id. **boot_id** là counter NVS uint32 khác 0. **seq_num** là uint32. **timestamp** là uptime lúc lấy mẫu tính bằng ms, tối đa 2⁵³−1. **temperature** là số °C từ −40 đến 125 khi status=ok, hoặc null khi status=sensor_error. **node_id** nằm trong 1–4, **source_id** bằng node_id, **destination_id** bằng 0, **hop_count** luôn null.
- **v2 (17 khóa, firmware hiện tại):** v1 cộng thêm các trường dưới đây. Giá trị chưa biết là null, không dùng số giả. Report thường dài khoảng 240 byte, tức 6 mảnh.

| Trường v2 | Ý nghĩa |
|---|---|
| period_ms | Chu kỳ gửi đã cấu hình, 1000–3 600 000 |
| parent | Địa chỉ NWK next hop do node tự đọc từ bảng của nó; 0 = GW |
| p_rssi, p_lqi | RSSI (dBm) và LQI của next hop trong bảng neighbor của node; null nếu link chưa từng đo (ZBOSS ghi 127/0). ED có nhiều mục PARENT thì chọn mục có link đo được |
| rtt_ms | RTT của report **trước** đã được ACK: từ lần phát cuối đến khi nhận ACK, cùng đồng hồ node. Mỗi RTT chỉ gửi một lần |
| retx | Tổng số lần gửi lại từ khi boot |
| ack_fail | Tổng số report bỏ cuộc sau khi hết lượt gửi lại, từ khi boot |

Encoder và decoder nằm tại [wsn_protocol.c](main/protocol/wsn_protocol.c).

ZCL dùng endpoint **1**, HA profile **0x0104**, cluster **0xFFF1**, command **0x00** cho mảnh report và **0x01** cho ACK. Payload là OCTET_STRING, bắt đầu bằng một byte độ dài. Frame bên trong dùng các trường sau, không đổi giữa JSON v1 và v2.

| Offset | Byte | Trường |
|---:|---:|---|
| 0 | 1 | Phiên bản transport = 1 |
| 1 | 1 | Node ID |
| 2 | 4 | Boot ID, little-endian |
| 6 | 4 | Sequence, little-endian |
| 10 | 1 | Chỉ số mảnh từ 0 |
| 11 | 1 | Tổng số mảnh |
| 12 | 1–40 | Dữ liệu JSON, không kèm NUL |

ACK gồm 10 byte đầu của header. Mỗi report có tối đa 10 mảnh, bộ ráp có timeout **3 s**. GW ACK report mới hoặc trùng hợp lệ. Node chờ tối đa `WSN_ACK_TIMEOUT_MS` (4 s, cộng thời gian poll nếu là sleepy ED); hết hạn thì gửi lại toàn bộ report (log RETRY), tối đa `WSN_ACK_RETRIES` lần, sau đó mới ghi ACK_TIMEOUT. GW ACK lại report trùng nhưng không xuất lại lên PC. Trong log ACK, `rtt_ms` tính từ lần gửi cuối, `total_ms` từ lần gửi đầu. [Mã transport](main/protocol/wsn_transport.c).

## Serial v1

Mỗi record là một JSON object trên một dòng. Console có thể xen log văn bản. Record **type=data** chứa các trường report v2 (với node v1, GW thêm các khóa v2 với giá trị null, giữ `"v":1`) và các trường dưới đây.

| Trường | Giá trị |
|---|---|
| type, online | "data", true |
| source_addr | Địa chỉ NWK của nguồn ứng dụng |
| received_ms | Uptime GW lúc xử lý report, ms |
| rssi | RSSI (dBm) của mảnh cuối nhận tại GW, tức chặng cuối; null nếu SDK không báo |
| lqi | LQI chặng cuối lấy từ bảng neighbor của GW; null nếu không tìm thấy |
| route_hops, relay_addr | Node là child của GW → 1 và 0. Report v2: theo `parent` do node báo (0 → 1 hop; relay là neighbor của GW → 2 hop qua relay). Node v1: ước lượng từ bảng neighbor/route của GW. Còn lại null |
| rx_unique, rx_duplicate, rx_stale | Bộ đếm của phiên boot nguồn đang theo dõi trong RAM GW |

Record **type=status** có đúng bốn trường: type, node_id, online, received_ms. GW phát status Offline ban đầu cho bốn node, rồi phát khi trạng thái thay đổi. Ví dụ cho cả hai loại record có trong [README dự án](../README.md#định-dạng-bản-tin).

Receiver kiểm tra Serial v1, lưu data và status trong SQLite, ánh xạ Node ID số sang N1–N4 và đổi địa chỉ `parent`/`relay_addr` thành tên node. DB giữ khóa chống trùng **run_id, node_id, boot_id, seq** và lưu nhiệt độ lỗi là NULL. Counter 64-bit và uptime GW được lưu dạng chuỗi thập phân để giữ chính xác. Format PC cũ có chế độ legacy riêng và database cũ được backup trước migration. [Hướng dẫn phần mềm PC](../Software-Test/README.md).

ACK xác nhận xử lý tại GW. Khi queue Serial đầy, report có thể đã được ACK mà PC chưa lưu. Uptime node, uptime GW và UTC lúc PC nhận là ba mốc thời gian riêng: không trừ chúng cho nhau để suy độ trễ. RTT duy nhất hợp lệ là `rtt_ms` do node đo trên đồng hồ của nó.

## Log và giới hạn đo

- **TX, ACK, RETRY, ACK_TIMEOUT, SKIP** tại nguồn: đếm report, RTT, gửi lại. Dòng TX có parent, p_rssi, p_lqi của lần gửi đó.
- **LINK, ROUTE** mỗi 30 s: neighbor (relationship 0 parent, 1 child, 2 sibling), RSSI/LQI và next hop. Ở Router, LINK với relationship=1 là bằng chứng phía relay cho T3. Độ sâu của neighbor không xác định số hop của report.
- **ENERGY** (chỉ khi `PM_PROFILING`, có sẵn ở biến thể sleepy) mỗi 30 s: thời gian ở từng chế độ nguồn kể từ boot, dùng tính duty cycle cho T7.
- **WSN_STACK** ghi số byte stack trống tối thiểu mỗi 30 s cho serial/gateway trên GW và transport trên node.
- Profile n3/n4 thường bật RX khi rảnh (không ngủ), nên dòng trung bình gần như không đổi theo chu kỳ gửi; biến thể `--sleepy` mới có trạng thái sleep để so sánh.

## Kết quả kiểm chứng

Ngày **15/12/2026**, build với ESP-IDF 5.5.1 và flash 4 MB thành công cho các profile gw, n1, n2, n3, biến thể n3 sleepy 60 s và n4 60 s. Binary GW **0x90B30** byte, N1 **0x91870**, N3 **0x75150**.

- **Host C đạt**, gồm JSON v1/v2 (null, biên, ngoài dải, tương thích v1), transport, ACK, network (giãn timeout theo chu kỳ), CRC SHT40 và 20.000 đầu vào lỗi.
- **6/6 test công cụ firmware** (gồm biến thể build và capture `--raw`) và **33/33 test phần mềm PC** đạt. Test contract dùng report do encoder C sinh (v2 đủ telemetry, v2 lỗi cảm biến, v1).
- **Chưa có kết quả trên bo thật** cho telemetry v2, sleepy ED, SHT40/I²C, RF, 2-hop, rejoin hoặc năng lượng. Cần nạp lại **tất cả** bo để có RTT/parent trên Dashboard; GW mới vẫn nhận node cũ (v1). [Quy trình T1–T8](HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#kiểm-thử-t1t8-trên-bo).
