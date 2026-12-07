# Tổng quan Firmware – Mạng cảm biến không dây đo nhiệt độ dạng Mesh sử dụng Zigbee

## 1. Mục tiêu và phạm vi

Firmware triển khai mạng: **1 Coordinator/Gateway, 2 Router và 2 End Device**, dùng **ESP32-C6-WROOM-1** và **SHT40 qua I²C**. Mặc định flash **4 MB** từ 07/12/2026; chốt mã module thực tế trong BOM.

**Tiến độ mới:** [review 07/12/2026](REVIEW_2026-12-07.md), [đồng bộ Serial v1 đã duyệt](MESSAGE_FORMAT_PROPOSAL.md), [checklist PCB](../Hardware/README.md). Python đã nhận data/status/null theo firmware; hop/RSSI/LQI qua Serial vẫn chưa có số đo. Log `WSN_STACK` mỗi 30 s ghi mức stack trống nhỏ nhất của serial/gateway/transport theo role, kể cả khi mất mạng.

Mỗi node cảm biến lấy mẫu độc lập với chu kỳ gửi; dữ liệu ứng dụng giữ định dạng **JSON** từ node tới Gateway. Gateway kiểm tra dữ liệu, loại trùng, theo dõi Online/Offline và xuất JSON từng dòng qua USB Serial để phần Software sử dụng.

| Bo | Profile build | Node ID | Vai trò | Cảm biến | Thư viện Zigbee |
|---|---|---:|---|---|---|
| GW | `gw` | 0 | Coordinator/Gateway | Không | ZCZR |
| N1 | `n1` | 1 | Router | SHT40 | ZCZR |
| N2 | `n2` | 2 | Router | SHT40 | ZCZR |
| N3 | `n3` | 3 | End Device | SHT40 | ZED |
| N4 | `n4` | 4 | End Device | SHT40 | ZED |

Đây là cùng một codebase, năm cấu hình firmware riêng. Router tự chuyển tiếp ở tầng Zigbee NWK; ứng dụng **không nhận rồi gửi lại** các gói của node khác.

Những giới hạn khi sử dụng:

- End Device hiện **luôn thức** để làm baseline kiểm thử. Chưa triển khai Sleepy End Device hoặc tuyên bố thời lượng pin.
- Parent do Zigbee lựa chọn, không có hardcode N3 luôn qua N1 hay N4 luôn qua N2.
- Không suy đoán hop count từ vai trò hoặc network depth. Trường `hop_count` bằng `null`.
- RSSI/LQI nằm trong log bảng neighbor, là thông tin liên kết tại node đang quan sát. Hai trường này trong bản tin cảm biến xuất Serial bằng `null` vì chưa gắn số đo liên kết đáng tin cậy cho từng bản tin hoàn chỉnh.
- Hoạt động RF, ghép mạng, rejoin, route repair và mức tiêu thụ điện phải được xác nhận trên bo thật. Build và unit test không chứng minh mạng 2-hop hoạt động.

## 2. Công nghệ và phiên bản

| Thành phần | Lựa chọn | Vai trò |
|---|---|---|
| Ngôn ngữ | C cho firmware; Python 3 cho công cụ | Tách mã MCU và công cụ máy tính |
| Framework | ESP-IDF **5.4.5**, Windows + VS Code | FreeRTOS, I²C, NVS, USB console, build/flash |
| SDK Zigbee | `espressif/esp-zigbee-lib` **1.6.8** | API Zigbee `esp_zb_*`, ZCL, BDB, NWK |
| Stack Zigbee | `espressif/esp-zboss-lib` **1.6.4** | ZBOSS và thư viện theo vai trò |
| Radio | IEEE 802.15.4 native của ESP32-C6 | Không cần radio/module Zigbee ngoài |
| I²C | Driver master mới `driver/i2c_master.h` | 100 kHz, địa chỉ 7-bit cấu hình được, mặc định `0x44` |
| JSON | cJSON của ESP-IDF | Kiểm tra schema phía nhận |
| Build | CMake + Ninja + IDF Component Manager | Tự tải component theo manifest |
| Lưu bền | NVS + partition Zigbee riêng | Boot counter, thông tin mạng và khóa |
| Console | USB Serial/JTAG tích hợp, hoặc UART0 tùy board | JSON và log về máy tính |

Môi trường triển khai hiện tại là **Windows + Visual Studio Code + ESP-IDF 5.4.5**. ESP32-C6 trên phiên bản này có nền tảng cần thiết cho I²C, IEEE 802.15.4/Zigbee, FreeRTOS, NVS và USB Serial của dự án. Hai dependency [esp-zigbee-lib 1.6.8](https://components.espressif.com/components/espressif/esp-zigbee-lib/versions/1.6.8/dependencies?language=en) và [esp-zboss-lib 1.6.4](https://components.espressif.com/components/espressif/esp-zboss-lib/versions/1.6.4/dependencies?language=en) đều công bố yêu cầu IDF `>=5.0`; 5.4.5 nằm trong phạm vi này.

**Project hiện tại:** manifest nhận `>=5.4.5,<5.6.0`; Component Manager đã sinh lại lock trên IDF 5.4.5. Giữ hai phiên bản thư viện trên; không sửa tay hash/version trong lock.

Không tự đổi sang Zigbee SDK 2.x vì nhánh đó thay đổi API. Changelog SDK 1.6.8 ghi nền tảng IDF 5.5.1; đây là thông tin phát hành, không phải điều kiện tối thiểu của hai component. [Nguồn Espressif](https://github.com/espressif/esp-zigbee-sdk/blob/release/v1.0/RELEASE_NOTES.md). Phải build cả 5 profile và kiểm thử trên bo để xác nhận bản firmware này với 5.4.5; xem riêng kết quả lịch sử ở phần 12.

`dependencies.lock` do Component Manager sinh ra sau lần resolve thành công cần được lưu cùng project để tái lập dependency; `managed_components/` và `build/` là dữ liệu sinh tự động.

## 3. Cấu trúc thư mục

```text
Firmware/
├── CMakeLists.txt                  # Project ESP-IDF, chỉ chấp nhận ESP32-C6
├── sdkconfig.defaults              # Flash 4 MB, USB console, partition, Zigbee
├── partitions.csv                 # NVS, ứng dụng, zb_storage, zb_fct
├── config/
│   ├── gw.defaults                # Coordinator, ID 0, ZCZR
│   ├── n1.defaults                # Router, ID 1, ZCZR
│   ├── n2.defaults                # Router, ID 2, ZCZR
│   ├── n3.defaults                # End Device, ID 3, ZED
│   └── n4.defaults                # End Device, ID 4, ZED
├── main/
│   ├── main.c                     # Khởi tạo NVS và module theo vai trò
│   ├── CMakeLists.txt              # Danh sách nguồn và dependency rõ ràng
│   ├── Kconfig.projbuild           # Menu cấu hình WSN
│   ├── idf_component.yml           # Khóa phiên bản component
│   ├── include/wsn_config.h        # Hằng số, kiểm tra cấu hình compile-time
│   ├── sensor/
│   │   ├── sensor_sht40.c          # Giao tiếp I²C, reset/đọc SHT40
│   │   ├── sht40_decode.c          # CRC và chuyển đổi raw, test được trên PC
│   │   ├── sensor_task.c           # Lấy mẫu, tạo report, boot counter
│   │   └── include/
│   ├── protocol/
│   │   ├── wsn_protocol.c          # Schema JSON, encode/decode/validation
│   │   ├── wsn_transport.c         # Chia/ghép mảnh, mã hóa ACK
│   │   └── include/
│   ├── network/
│   │   ├── network_manager.c       # Dedup, cửa sổ sequence, Online/Offline
│   │   └── include/
│   ├── zigbee/
│   │   ├── zigbee_init.c           # Stack, endpoint, BDB, RX/TX, diagnostics
│   │   └── include/
│   └── gateway/
│       ├── gateway_serial.c        # Hàng đợi xuất JSON, một task ghi Serial
│       └── include/
├── tools/
│   ├── build.py                    # Build/flash từng node với sdkconfig riêng
│   └── serial_capture.py           # Lọc và lưu JSON từ Gateway
├── tests/                         # Kiểm thử logic chạy trên máy tính
├── README.md                      # Điểm bắt đầu ngắn gọn
└── Firmware_Summary.md            # Tài liệu này
```

Các file role cũ đã được gom vào `zigbee_init.c` để tránh lặp code endpoint, callback và khởi tạo. Vai trò được chọn bằng macro số, không so sánh các tên enum trong `#if`. Kconfig là nguồn cấu hình duy nhất; không còn `-DDEVICE_ROLE=...` cạnh tranh với `menuconfig`.

## 4. Kiến trúc thực thi và quyền sở hữu dữ liệu

```text
SHT40 → sensor task → hàng đợi report → transport worker
                                       ↓ chia JSON thành mảnh
                               Zigbee ZCL custom command
                                       ↓ Zigbee NWK routing
Zigbee callback GW → hàng đợi RX → gateway worker
                                   ├─ ghép mảnh + validate JSON
                                   ├─ cập nhật dedup/Online/Offline
                                   ├─ ACK về node nguồn
                                   └─ hàng đợi Serial → serial task → PC
```

| Task | Vai trò có task | Công việc | Stack / priority |
|---|---|---|---|
| `zigbee` | Tất cả | Vòng lặp stack và callback tín hiệu | 8192 byte / 5 |
| `sensor` | Router, ED | Đọc SHT40, chu kỳ mẫu và report | 4096 byte / 4 |
| `transport` | Router, ED | Gửi từng mảnh, chờ ACK, đếm TX/timeout | 4096 byte / 4 |
| `gateway` | GW | Ghép mảnh, quản lý 4 node, ACK và timeout | 8192 byte / 4 |
| `serial` | GW | Format và xuất JSON tuần tự | 4096 byte / 3 |
| `diagnostics` | Tất cả | Snapshot neighbor/route mỗi 30 giây | 4096 byte / 2 |

Các kích thước stack là byte theo API ESP-IDF; nên đo high-water mark khi bổ sung chức năng.

- I²C thuộc riêng sensor task; không đọc cảm biến trong callback Zigbee.
- Callback kiểm tra envelope rồi **copy** dữ liệu vào queue; không giữ con trỏ buffer của SDK sau callback.
- Gateway worker là nơi duy nhất thay đổi bảng node và reassembly; không có tranh chấp giữa timer và callback.
- Trạng thái đã tham gia mạng dùng FreeRTOS Event Group. `esp_zb_start()` không tự được coi là join thành công.
- Gọi API Zigbee từ task khác phải giữ `esp_zb_lock_acquire()`/`esp_zb_lock_release()`; callback SDK chạy trong ngữ cảnh stack không lấy lại lock.
- Hàng đợi RX có 32 phần tử; Serial có 16 phần tử; TX chờ có 1 report ngoài report đang xử lý. Queue đầy thì trả lỗi/ghi log thay vì chặn callback.
- Không có resend ứng dụng sau ACK timeout. Stack vẫn thực hiện cơ chế tin cậy ở các tầng của Zigbee. Giữ chính sách này cố định khi đo PDR/RTT.

## 5. Đấu nối phần cứng

### 5.1. SHT40 tại N1–N4

| SHT40/breakout | ESP32-C6 | Ghi chú |
|---|---|---|
| VDD/VCC | 3V3 | Dùng nguồn/mức logic phù hợp datasheet và breakout |
| GND | GND | Chung mass |
| SDA | GPIO6 mặc định | Cấu hình được trong menuconfig |
| SCL | GPIO7 mặc định | Cấu hình được trong menuconfig |

Bước thực hiện:

1. Xác định đúng module/devkit và pinout của bo đang dùng. Tên ESP32-C6-WROOM-1-N8 là module, không tự xác định cách đi dây USB, nút BOOT hay bộ nguồn của devkit.
2. Tắt nguồn khi đấu dây; nối VDD và GND trước.
3. Nối SDA/SCL đúng GPIO đã cấu hình. Không dùng GPIO12/13 cho cảm biến khi đang dùng USB native; kiểm tra các chân strap/JTAG và ngoại vi khác trên board.
4. Kiểm tra pull-up SDA/SCL lên 3,3 V. Nếu breakout chưa có, thường bắt đầu với 4,7 kΩ và dây ngắn; pull-up nội của MCU không thay thế việc thiết kế bus đúng.
5. Cấp nguồn, xem log lỗi đọc cảm biến. Driver gửi `0x94` để reset và `0xFD` để đo độ chính xác cao, chờ 15 ms, đọc 6 byte rồi kiểm tra **cả hai CRC**.
6. Ngắt rồi nối lại SHT40: node phải gửi `sensor_error` và tự thử khởi tạo lại ở chu kỳ mẫu sau, không reboot toàn mạng vì lỗi cảm biến.

SHT40 dùng CRC polynomial `0x31`, init `0xFF`. Công thức chuyển đổi và CRC dựa trên [datasheet Sensirion](https://sensirion.com/media/documents/33FD6951/662A593A/HT_DS_Datasheet_SHT4x.pdf). Firmware làm tròn nhiệt độ về 0,01 °C, chấp nhận vùng hoạt động −40…125 °C. Driver đọc cả độ ẩm để kiểm tra dữ liệu, nhưng giao thức hiện chỉ báo nhiệt độ.

### 5.2. USB, nguồn và flash

- GW và Router cần nguồn liên tục. USB console mặc định dùng USB Serial/JTAG tích hợp ESP32-C6.
- Nếu board có hai cổng USB, chọn cổng nối USB native để xem console mặc định. Cổng USB–UART bridge có thể nạp được nhưng không hiện log USB native.
- Nếu chỉ có USB–UART bridge, đổi `Component config → ESP System Settings → Channel for console output → Default: UART0`, baud 115200. Tên menu có thể khác nhẹ giữa bản extension/IDE.
- Flash mặc định **4 MB**; N8 có thể dùng layout 4 MB. Bản này có một app partition 2 MB, kết thúc bảng tại `0x221000`; không có OTA slots. `zb_storage` và `zb_fct` giữ trạng thái Zigbee, không xóa khi reboot thường. Với build cũ, đổi flash trong menuconfig từng profile, không chỉ sửa defaults.
- Nạp firmware qua USB không chứng minh phương án pin/LDO đã phù hợp; phần Hardware cần đo dòng và sụt áp riêng.

## 6. Giao thức ứng dụng và transport

### 6.1. JSON report phiên bản 1

Ví dụ JSON do N1 tạo (số liệu minh họa, không phải kết quả đo thực tế):

```json
{"v":1,"node_id":1,"boot_id":7,"seq_num":42,"timestamp":215000,"temperature":25.50,"status":"ok","hop_count":null,"source_id":1,"destination_id":0}
```

| Trường | Kiểu/đơn vị | Quy tắc |
|---|---|---|
| `v` | integer | Bằng 1; sai version bị loại |
| `node_id` | integer 1–4 | ID logic cố định của bo |
| `boot_id` | uint32, khác 0 | Counter lưu NVS, tăng trước khi khởi động sensor task |
| `seq_num` | uint32 | Bắt đầu từ 0; tăng khi report vào TX queue thành công |
| `timestamp` | ms | Uptime của node tại lúc đọc mẫu; không phải Unix time |
| `temperature` | °C hoặc `null` | Số khi `ok`; `null` khi `sensor_error` |
| `status` | string | `ok` hoặc `sensor_error` |
| `hop_count` | `null` | Chưa có phép đo đường đi cho bản tin |
| `source_id` | integer | Phải bằng `node_id`; không đổi ở Router |
| `destination_id` | integer | 0, ID logic Gateway |

Parser giới hạn JSON dưới 384 byte, yêu cầu đúng 10 trường, loại trùng key, sai kiểu, giá trị vượt giới hạn, extra bytes, embedded NUL, nested object/array và escaped strings. Đây là schema phẳng có chủ đích; không phải bộ nhận JSON tùy ý. Thứ tự các key được phép thay đổi. Khi đổi schema cần nâng version đồng bộ các node và phần Software.

`boot_id` giúp phân biệt sequence reset sau reboot. Nếu **erase-flash** một sensor, boot counter cũng bị xóa; Gateway đang giữ boot counter lớn hơn sẽ loại gói như phiên cũ. Reboot Gateway để xóa cache RAM khi commissioning lại sensor đã erase. Không dùng cùng Node ID cho hai bo.

### 6.2. Chia mảnh trên Zigbee

Tên trường JSON đầy đủ khiến một report thường dài hơn payload vừa một khung IEEE 802.15.4. Transport chia JSON thành các mảnh **tối đa 40 byte dữ liệu**, kèm header 12 byte, để tránh phụ thuộc vào APS fragmentation cho bản tin dài.

- Endpoint: `1`; profile HA: `0x0104`; custom cluster: `0xFFF1`.
- GW đăng ký custom **server**; Router/ED đăng ký custom **client**.
- Command `0x00`: mảnh report, direction client → server, đích short address `0x0000`.
- Command `0x01`: ACK ứng dụng, direction server → client, trả tới short address thực của nguồn report.
- Payload ZCL dùng `OCTET_STRING`: **1 byte chiều dài**, sau đó là frame dưới đây. Không truyền struct C bằng cast/memcpy, không dùng ZCL ARRAY cho byte tùy ý.

| Offset trong frame (sau length byte của ZCL) | Độ dài | Nội dung |
|---:|---:|---|
| 0 | 1 | Version = 1 |
| 1 | 1 | Node ID |
| 2 | 4 | Boot ID little-endian |
| 6 | 4 | Sequence little-endian |
| 10 | 1 | Fragment index, bắt đầu từ 0 |
| 11 | 1 | Số mảnh |
| 12 | 1–40 | Byte JSON; không kèm NUL |

Tối đa 10 mảnh cho giới hạn 383 byte. ACK chỉ gồm 10 byte đầu của header: version, node, boot, sequence.

Gateway có một slot ghép mảnh cho mỗi ID, kiểm tra cùng nguồn short address/boot/sequence/count, hỗ trợ mảnh đến đảo thứ tự hoặc lặp giống hệt. Mảnh thiếu không tạo ra report; sau 3 giây slot chưa hoàn chỉnh hết hạn khi xử lý mảnh tiếp theo. Mảnh cùng index nhưng khác nội dung bị loại. Mã phiên/sequence trong JSON phải khớp header.

Sender giãn ít nhất 40 ms giữa các lần yêu cầu gửi mảnh; toàn bộ report chờ ACK tối đa 4 giây. Điều này tăng overhead và RTT ứng dụng so với payload nhị phân 32 byte trong ví dụ ước lượng của README; **không dùng mức 102,4 bit/s trong ví dụ đó làm lưu lượng thực tế của phiên bản này**. Khi đo tải, tính số mảnh, ACK và overhead Zigbee.

SDK trả về transaction sequence number cho lệnh gửi, không trả `ESP_OK` để xác nhận đích đã nhận. Thành công end-to-end được xác định bằng ACK khớp node/boot/sequence từ Coordinator. Cách dùng custom cluster và octet/string length tuân theo [API Espressif nhánh 1.x](https://docs.espressif.com/projects/esp-zigbee-sdk/en/release-v1.0/esp32c6/user-guide/zcl_custom.html).

### 6.3. Dedup và Online/Offline

- Khóa logic là **Node ID + Boot ID + Sequence**.
- Cửa sổ bitmap 64 sequence nhận diện gói lặp và chấp nhận gói duy nhất đến đảo thứ tự trong cửa sổ.
- Gói cũ ngoài cửa sổ hoặc boot cũ bị loại. So sánh uint32 hỗ trợ quay vòng với khoảng cách nhỏ hơn `2^31`.
- Gói duy nhất hợp lệ cập nhật `last_seen`; gói lặp/cũ không kéo dài thời gian Online.
- Gói `sensor_error` vẫn là heartbeat hợp lệ: **Online không có nghĩa cảm biến đo tốt**.
- Sau 35 giây mặc định không có report mới, node chuyển Offline; chỉ phát sự kiện lúc đổi trạng thái. Vòng kiểm tra mỗi tối đa khoảng 100 ms khi worker không bị nghẽn.
- Gateway khởi động phát trạng thái Offline ban đầu cho cả bốn ID, sau đó cập nhật khi nhận dữ liệu.
- Gói hoàn chỉnh trùng vẫn được ACK để nguồn không hiểu nhầm ACK bị mất; không xuất lại data trùng lên PC.
- Cache/bộ đếm Gateway ở RAM, mất khi reboot. Phần Software nên lưu khóa packet để dedup qua các lần GW reboot nếu cần.

### 6.4. JSON trên Serial

Mỗi record nằm trên **một dòng**; console có thể xen log ESP-IDF và bootloader. Phần Software chỉ parse các dòng JSON hoàn chỉnh có `type` phù hợp.

```json
{"type":"status","node_id":1,"online":false,"received_ms":35000}
```

```json
{"v":1,"node_id":1,"boot_id":7,"seq_num":42,"timestamp":215000,"temperature":25.50,"status":"ok","hop_count":null,"source_id":1,"destination_id":0,"type":"data","online":true,"source_addr":31424,"received_ms":221381,"rssi":null,"lqi":null,"rx_unique":43,"rx_duplicate":0,"rx_stale":0}
```

`source_addr` là địa chỉ NWK của nguồn ứng dụng, không phải địa chỉ Router ở chặng cuối. `received_ms` là uptime Gateway tại thời điểm ghép đủ và xử lý report. Không lấy `received_ms - timestamp` để suy ra độ trễ một chiều vì hai đồng hồ không đồng bộ.

Các bộ đếm `rx_unique`, `rx_duplicate`, `rx_stale` là snapshot theo phiên boot nguồn đang được Gateway theo dõi. Bản tin data được ACK trước khi ghi Serial; ACK xác nhận Gateway xử lý bản tin, **không xác nhận Dashboard đã lưu bản tin**. Khi PC đọc chậm/console nghẽn, queue Serial có thể đầy và ghi log mất dữ liệu. Trong trường hợp đó, tỷ lệ nhận từ file PC thấp hơn tỷ lệ nhận RF.

## 7. Cấu hình mạng và commissioning

| Thông số | Mặc định | Nơi chỉnh |
|---|---|---|
| Kênh Zigbee | 13 | `WSN_ZIGBEE_CHANNEL`, 11–26 |
| PAN ID khi tạo mạng mới | `0x1234` | `WSN_PAN_ID` tại GW |
| Extended PAN ID | `0x57534e54454d5001` | `WSN_EXT_PAN_ID_HIGH/LOW`, giống nhau trên 5 bo |
| Mở join khi GW boot | 180 giây | `WSN_PERMIT_JOIN_SECONDS`, 0 đóng, tối đa 254 |
| Chu kỳ lấy mẫu | 5000 ms | `WSN_SAMPLE_INTERVAL_MS` |
| Chu kỳ gửi | 10000 ms | `WSN_REPORT_INTERVAL_MS` |
| Offline timeout | 35000 ms | `WSN_OFFLINE_TIMEOUT_MS` |
| SDA/SCL | GPIO6/GPIO7 | `WSN_I2C_SDA_PIN/SCL_PIN` |

Trình tự stack:

1. Khởi tạo platform native radio, cấu hình role, endpoint/cluster.
2. BDB initialization kiểm tra trạng thái lưu bền.
3. GW factory-new tạo mạng với PAN/Extended PAN/channel đã chọn. GW có network lưu bền khôi phục mạng, không tạo mạng khác mỗi reboot.
4. Sensor factory-new tìm/join mạng theo channel và Extended PAN ID. Các bo phải dùng cùng Extended PAN ID.
5. Chỉ đặt trạng thái network-ready sau tín hiệu khởi động/commissioning thành công.
6. Lỗi startup/formation/steering được retry với backoff 1…30 giây và jitter, không cast callback sai chữ ký.
7. Leave/no-active-links trên sensor xóa cờ ready và lên lịch BDB initialization; stack phụ trách route repair/rejoin. TC rejoin thành công cập nhật lại ready. Thời gian phục hồi cụ thể phải đo thực tế.

Thông tin mạng cũ trong `zb_storage` được ưu tiên khi reboot. Đổi channel/PAN/Extended PAN trong menuconfig **không tự di chuyển một mạng đang lưu**; cần commissioning lại có chủ đích.

Mặc định dùng cơ chế bảo mật network của Zigbee/ZBOSS, install-code policy tắt để thuận tiện mô hình phòng lab; không thêm khóa plaintext riêng vào source. Cửa sổ join hữu hạn và Extended PAN ID giúp quản lý commissioning, nhưng Extended PAN ID không phải bí mật xác thực. Khi triển khai thực tế cần thiết kế provisioning/install code và chính sách Trust Center phù hợp.

## 8. Cài môi trường và IDE — từng bước

### 8.1. Windows — môi trường chính

1. Giữ bộ **ESP-IDF 5.4.5** bạn đã cài. Với máy mới, lấy bộ cài theo [trang phát hành chính thức 5.4.5](https://github.com/espressif/esp-idf/releases/tag/v5.4.5), chọn công cụ cho **ESP32-C6**.
2. Mở **ESP-IDF PowerShell** từ bộ cài hoặc ESP-IDF Terminal trong VS Code đã chọn bộ 5.4.5.
3. Chạy `idf.py --version`; xác nhận kết quả **5.4.5**. Không dùng terminal chưa kích hoạt IDF để build.
4. Chuyển tới project, ví dụ:

   ```powershell
   Set-Location "D:\Downloads\WSN_Project-main\Firmware"
   idf.py --version
   python tools/build.py gw build --dry-run
   ```

5. Chuẩn bị manifest/lock theo mục 3.5 của [hướng dẫn sử dụng](HUONG_DAN_SU_DUNG_VA_KIEM_THU.md) trước khi chạy menuconfig hoặc build thật.
6. Dùng helper `python tools/build.py ...` để giữ cấu hình riêng cho từng bo. Cổng Windows có dạng `COM5`; xác định cổng thật trong Device Manager. Giữ đường dẫn công cụ/project ngắn, không dấu và không khoảng trắng.

### 8.2. ESP-IDF CLI trên macOS/Linux — lựa chọn bổ sung

Người dùng Windows theo phần 8.1 và 8.3; không cần chạy các lệnh Bash bên dưới. Nếu tái lập trên macOS/Linux, vẫn dùng cùng phiên bản **5.4.5**:

1. Cài prerequisite theo [hướng dẫn ESP-IDF 5.4.5](https://docs.espressif.com/projects/esp-idf/en/v5.4.5/esp32c6/get-started/index.html).
2. Tải framework và cài toolchain:

   ```sh
   mkdir -p ~/esp
   cd ~/esp
   git clone --branch v5.4.5 --recursive https://github.com/espressif/esp-idf.git esp-idf-v5.4.5
   cd esp-idf-v5.4.5
   ./install.sh esp32c6
   ```

3. Kích hoạt trong mỗi terminal mới:

   ```sh
   . ~/esp/esp-idf-v5.4.5/export.sh
   idf.py --version
   ```

4. Xác nhận version **5.4.5**, chuyển tới `Firmware` và chuẩn bị manifest/lock như trên.
5. Build đầu cần Internet để Component Manager tải Zigbee/ZBOSS. Không copy thư viện Arduino vào project.

### 8.3. Visual Studio Code + ESP-IDF extension

1. Cài VS Code và extension **Espressif IDF** của Espressif.
2. Mở thư mục **Firmware** làm workspace.
3. Chạy **ESP-IDF: Select Current ESP-IDF Version**, chọn **5.4.5** đã cài; target **esp32c6**. Extension cũ có thể dùng giao diện **Configure ESP-IDF Extension** để chọn bộ hiện có.
4. Mở **ESP-IDF Terminal** trong VS Code.
5. Dùng helper `python tools/build.py gw menuconfig`, rồi `build`, `flash`, `monitor` trong terminal. Đây là cách đơn giản để giữ đúng `build/gw/sdkconfig`.
6. Nếu dùng nút Build/Flash của extension, cấu hình build path tương ứng `build/gw` hoặc `build/n1` và CMake arguments `SDKCONFIG`, `SDKCONFIG_DEFAULTS` giống lệnh helper. Không trộn build mặc định của extension với profile node đang dùng mà không kiểm tra cấu hình.
7. Mở `build/<node>/compile_commands.json` bằng cơ chế compilation database của C/C++ extension nếu IntelliSense báo thiếu header; file sinh sau configure.

### 8.4. Espressif-IDE (Eclipse)

1. Nếu dùng Eclipse thay VS Code, cài Espressif-IDE và đăng ký ESP-IDF **5.4.5** trong phần quản lý SDK.
2. Import thư mục Firmware dưới dạng **Existing ESP-IDF Project**.
3. Chọn target ESP32-C6 và cổng serial.
4. Mở terminal đã kích hoạt IDF trong IDE, chạy helper build theo node.
5. Nếu dùng build configurations của Eclipse, tạo riêng cấu hình GW/N1/N2/N3/N4 với build directory và defaults tương ứng.

Đây là project **ESP-IDF CMake**, không phải Arduino sketch. Arduino IDE/PlatformIO Arduino không phải môi trường build đã hỗ trợ. Có thể dùng editor khác, nhưng quá trình build vẫn cần ESP-IDF và đúng component đã khóa.

## 9. Build và flash — từng bước cho 5 bo

### Bước 1 — Chọn profile và kiểm tra cấu hình

Tại thư mục `Firmware`, trong terminal **ESP-IDF 5.4.5**, sau khi chuẩn bị manifest/lock theo phần 2 và 8:

```sh
python tools/build.py gw menuconfig
```

Trong `WSN Zigbee Configuration`, kiểm tra role Coordinator, ID 0, channel, Extended PAN và thời gian join. Trong `Component config → Zigbee`, GW/Router phải dùng **Coordinator or Router**, ED phải dùng **End Device**. Profile tự đặt đúng giá trị mặc định; nếu sửa sai, compile-time check sẽ báo lỗi.

Thực hiện tương tự khi cần chỉnh chân I²C/console trên node cảm biến:

```sh
python tools/build.py n1 menuconfig
```

Các ràng buộc có kiểm tra: GW ID 0; sensor ID 1–4; SDA khác SCL; chu kỳ mẫu không lớn hơn chu kỳ gửi; timeout Offline lớn hơn chu kỳ gửi.

### Bước 2 — Build riêng từng node

```sh
python tools/build.py gw build
python tools/build.py n1 build
python tools/build.py n2 build
python tools/build.py n3 build
python tools/build.py n4 build
```

Kết quả lần lượt nằm ở `build/gw/`, `build/n1/`, …; mỗi thư mục có `sdkconfig`, `.elf`, `.bin`, bootloader, partition table và thông tin nạp riêng. Không lấy firmware GW nạp cho sensor.

`config/*.defaults` chỉ được dùng để khởi tạo các lựa chọn chưa có trong sdkconfig. Sau khi đã `menuconfig`, các giá trị lưu trong `build/<node>/sdkconfig` có ưu tiên. Để áp dụng lại defaults sạch, đổi tên cả thư mục `build/<node>` thành thư mục backup rồi build lại profile; đừng xóa cấu hình đang cần giữ.

Lệnh tương đương không dùng helper, ví dụ trên macOS/Linux:

```sh
idf.py -B build/n3 -DIDF_TARGET=esp32c6 \
  -DSDKCONFIG=build/n3/sdkconfig \
  '-DSDKCONFIG_DEFAULTS=sdkconfig.defaults;config/n3.defaults' build
```

Dùng helper là lựa chọn ưu tiên vì nó chuyển đường dẫn build/sdkconfig thành absolute path và truyền arguments đúng qua Windows/macOS/Linux.

### Bước 3 — Xác định cổng của từng bo

1. Cắm một bo vào máy bằng cáp có dữ liệu.
2. Xem port bằng IDE hoặc `python -m serial.tools.list_ports` trong môi trường có pyserial.
3. macOS thường là `/dev/cu.usbmodem...` với USB native; Linux thường `/dev/ttyACM0`; Windows `COMx`.
4. Ghi nhãn GW/N1/N2/N3/N4 trên các bo và ghi lại port. Cổng có thể đổi sau reset; chọn lại nếu cần.

### Bước 4 — Nạp Gateway

```sh
python tools/build.py gw flash monitor --port COM5
```

Thay bằng port thực; trên Windows ví dụ `--port COM5`. Nếu không vào download mode, dùng nút BOOT/RESET theo tài liệu board. Thoát IDF monitor bằng **Ctrl+]**.

Kỳ vọng: log role=0/node=0, tạo hoặc khôi phục mạng, `Network ready`, permit join 180 giây, các JSON trạng thái ban đầu. Nếu lần đầu dùng layout partition mới hoặc đổi vai trò trên một bo từng lưu mạng khác, hãy commissioning sạch theo Bước 7.

### Bước 5 — Nạp Router và End Device

```sh
python tools/build.py n1 flash monitor --port PORT_N1
python tools/build.py n2 flash monitor --port PORT_N2
python tools/build.py n3 flash monitor --port PORT_N3
python tools/build.py n4 flash monitor --port PORT_N4
```

Mỗi lệnh `monitor` giữ terminal cho tới khi Ctrl+]; có thể dùng nhiều terminal cho nhiều bo. Nạp theo đúng nhãn. Bật N1/N2 trước N3/N4 để quan sát parent; việc bật trước không bảo đảm ED sẽ chọn Router nếu GW cũng trong phạm vi.

Nếu quá 180 giây trước khi node mới join, **reset Gateway** để mở cửa sổ mới, giữ nguyên thông tin mạng đã lưu. Không cần erase Gateway chỉ để mở join lại.

### Bước 6 — Thu dữ liệu máy tính

1. Đóng mọi monitor đang giữ port Gateway.
2. Cài `pyserial` trong môi trường Python phù hợp:

   ```sh
   python -m pip install pyserial
   ```

3. Chạy:

   ```sh
   python tools/serial_capture.py PORT_GW --output gateway.jsonl
   ```

4. Công cụ nối các byte Serial thành dòng hoàn chỉnh, bỏ log/JSON hỏng, in và append record `data`/`status` vào file. Ctrl+C để dừng.
5. Khi tích hợp Dashboard, hiển thị `temperature:null` như lỗi cảm biến, không hiển thị 0 °C; dùng `online` cho kết nối. Với gói đảo thứ tự, không để mẫu cũ ghi đè mẫu mới của cùng boot; so sánh timestamp/sequence.
6. Phần Software nên có timeout riêng cho **mất kết nối Gateway/Serial**. Khi GW tắt nguồn, nó không thể gửi Offline cho các node; không được giữ trạng thái Online vô hạn chỉ vì thiếu status event.

### Bước 7 — Commissioning lại có chủ đích

`erase-flash` xóa toàn bộ dữ liệu trên bo, gồm mạng Zigbee và boot counter. Chỉ chạy khi đổi vai trò, đổi network identity/partition hoặc cần làm sạch có chủ đích:

```sh
python tools/build.py n3 erase-flash --port PORT_N3
python tools/build.py n3 flash monitor --port PORT_N3
```

Sau khi erase một sensor, reboot GW để xóa cache boot cũ. Sau khi erase GW và tạo mạng mới, các sensor có khóa mạng cũ có thể cần erase/recommission theo cùng quy trình. Không erase tự động lúc startup và không dùng erase như cách retry join thông thường.

## 10. Kiểm thử firmware

### 10.1. Kiểm thử logic trên máy tính

Không cần ESP32 để chạy phần logic; cần CMake, compiler C và nguồn cJSON. Có thể dùng cJSON đã tải cùng ESP-IDF:

```sh
cmake -S tests -B build-host \
  -DCJSON_DIR="$IDF_PATH/components/json/cJSON" \
  -DWSN_SANITIZERS=ON
cmake --build build-host
ctest --test-dir build-host --output-on-failure
```

Sanitizer dùng với GCC/Clang; bỏ `WSN_SANITIZERS=ON` nếu compiler không hỗ trợ. Host test xác minh:

- JSON round-trip, nhiệt độ âm, null khi lỗi, giá trị uint32 lớn, timestamp lớn.
- Version, trường bắt buộc, duplicate key, sai source, extra bytes/truncated JSON.
- Ghép mảnh đảo thứ tự, lặp, thiếu, timeout, khác nguồn, nội dung mảnh xung đột.
- ACK khớp chính xác phiên/sequence.
- Dedup/reorder window, boot mới/cũ, sequence wrap, boot wrap, Offline một lần.
- CRC SHT40 theo vector tham chiếu và phản hồi CRC sai.
- 20.000 đầu vào sai định dạng để kiểm tra biên bộ nhớ.

Các kiểm thử này chạy trực tiếp các module C dùng trong firmware, không dùng bản logic viết lại bằng Python. Chúng không giả lập radio, I²C, flash hay FreeRTOS.

### 10.2. Kiểm thử chức năng trên bo

| Bước | Thao tác | Điều kiện đạt |
|---:|---|---|
| 1 | Chỉ GW + N1, SHT40 nối đúng | Có join và data khoảng mỗi 10 s |
| 2 | Đổi nhiệt độ môi trường quanh SHT40 | Giá trị biến đổi hợp lý, không giữ mẫu cũ khi đọc lỗi |
| 3 | Ngắt SHT40, vẫn giữ nguồn N1 | Node Online, nhiệt độ null, status sensor_error |
| 4 | Nối lại SHT40 | Tự trở về ok ở chu kỳ sau khi bus hoạt động |
| 5 | Tắt N1 | GW phát Offline sau khoảng 35 s từ report mới cuối |
| 6 | Bật lại N1 | Boot ID tăng; sequence bắt đầu 0 được chấp nhận; Online |
| 7 | Reboot GW không erase | Khôi phục cùng mạng; sensor tiếp tục gửi |
| 8 | Bật cả 4 sensor | Không trùng ID, dữ liệu tách đúng theo node |
| 9 | Tắt parent/router, sau đó bật lại | Ghi thời gian mất dữ liệu và phục hồi thực tế |
| 10 | Đọc PC chậm/rút USB console | Kiểm tra log queue đầy và tác động đường Serial |

### 10.3. Chứng minh 2-hop và Mesh

1. Bắt đầu 1-hop với N1/N2 gần GW, ghi short address sau join.
2. Bố trí N3 sao cho không có liên kết trực tiếp khả dụng tới GW nhưng vẫn tới N1. Làm tương tự N4/N2. Khoảng cách/tường thực tế quan trọng hơn sơ đồ mong muốn.
3. Theo dõi log `LINK` mỗi 30 s tại ED: `relationship=0` là parent theo SDK. Đối chiếu địa chỉ parent với log của Router.
4. Theo dõi `ROUTE` tại Router/GW, gồm destination, next_hop và state. Table chỉ là snapshot, không chứng minh từng frame đã đi đúng một tuyến.
5. Nếu cần chứng cứ cho từng gói, dùng sniffer IEEE 802.15.4/Zigbee và đối chiếu địa chỉ/sequence. Mảnh JSON có thể được route độc lập.
6. Tạo đường liên kết thay thế giữa Router, ngắt một tuyến hoặc tắt một Router, lưu log trước/trong/sau lỗi.
7. Chỉ kết luận Mesh dự phòng khi có bằng chứng tuyến thay thế và dữ liệu phục hồi. Nếu chỉ có hai nhánh cố định, mô tả trung thực là mạng Zigbee đa chặng dạng cây trong thử nghiệm đó.

### 10.4. Đo PDR, RTT, RSSI/LQI

**PDR:** ghi log `TX node=... boot=... seq=... attempted=...` tại nguồn và bản tin hợp lệ tại GW. Trong cùng cửa sổ đo, lấy số khóa `(node_id, boot_id, seq_num)` duy nhất GW nhận chia cho số report nguồn thực sự thử gửi, nhân 100%. Một report có nhiều mảnh vẫn chỉ tính một gói ứng dụng. Nếu muốn tỷ lệ đo thành công, lọc `status=ok` thành chỉ số riêng. Không dùng số ACK làm số nhận GW vì ACK có thể mất trên đường về.

`seq_num` được cấp khi enqueue; có thể có report đang chờ trong queue chưa thành TX khi kết thúc phép đo. Vì vậy không coi `max(seq_num)+1` là mẫu số chính xác. Thu log TX nguồn và để các report đang xử lý hoàn tất trước khi chốt số liệu. Dữ liệu PC còn chịu mất record ở Serial; lưu log nghẽn để phân biệt với mất RF.

**RTT:** log `ACK ... rtt_ms=...` tính từ lúc transport bắt đầu xử lý report tới ACK khớp, cùng đồng hồ nguồn. Bao gồm thời gian chia/gửi mảnh, stack, radio, ghép mảnh và ACK; đây là RTT ứng dụng, không phải thời gian một frame PHY. `ACK_TIMEOUT` nghĩa chưa nhận ACK hợp lệ trong 4 s, không khẳng định GW chưa nhận report.

**RSSI/LQI:** đọc log `LINK` từ bảng neighbor tại từng bo. Ghi cả node quan sát và peer. Đây có thể là giá trị tích lũy/gần nhất trong bảng của stack, không phải RSSI/LQI của tất cả chặng trong một report; không lấy depth làm hop_count, không suy RSSI từ LQI.

**Năng lượng:** đo phần cứng riêng cho từng role. Bản ED luôn thức là baseline; không dùng chu kỳ lấy mẫu 5 s để suy rằng radio ngủ 5 s. Muốn thêm Sleepy ED cần thiết kế polling/keep-alive, xử lý CAN_SLEEP, power management/light sleep, wakeup theo mẫu/report và đánh giá lại ACK deadline.

## 11. Xử lý lỗi thường gặp

| Hiện tượng | Cần kiểm tra |
|---|---|
| `idf.py` không tìm thấy | Kích hoạt `export.sh` hoặc mở đúng ESP-IDF terminal |
| Sai target/thiếu radio | Dùng ESP32-C6, không chọn ESP32 thường/C3/S3 |
| Báo ZED/ZCZR không khớp | Dùng đúng profile và `Component config → Zigbee`; đừng bật cả hai |
| Profile cũ ghi đè defaults mới | Kiểm tra `build/<node>/sdkconfig`, defaults không ghi đè lựa chọn đã lưu |
| Không tải được component | Kiểm tra mạng/proxy/registry; không đổi version tùy ý để vượt lỗi |
| Flash được nhưng không thấy log | Kiểm tra cổng native USB so với USB–UART và console selection |
| Port busy | Đóng IDF monitor/capture/serial terminal đang giữ cổng |
| Không join | GW đang mở join; channel/Extended PAN giống nhau; kiểm tra credential mạng cũ |
| Đổi channel nhưng log vẫn channel cũ | Mạng lưu bền đang được khôi phục; cần quy trình commissioning lại |
| `sensor_error` liên tục | Nguồn 3,3 V, GND, chân SDA/SCL, pull-up, địa chỉ SHT40 đã cấu hình, dây và CRC |
| Sensor đã erase mà GW bỏ dữ liệu | Boot counter nguồn reset; reboot GW để xóa cache phiên cũ |
| Node báo TX nhưng không thấy data | Kiểm tra tất cả mảnh/ACK timeout, cluster/profile, mạng, queue và Serial |
| Node có data nhưng không có ACK | Kiểm tra đường về/parent; PDR và ACK ratio là hai chỉ số khác nhau |
| JSON hỏng/thiếu dòng | Parse theo newline; kiểm tra queue đầy, console/log và ứng dụng đang chiếm port |
| ED chọn thẳng GW | Zigbee chọn parent theo khả năng RF; cần đổi bố trí và kiểm chứng parent |

## 12. Kiểm chứng và công việc trên phần cứng

**Trạng thái Windows + ESP-IDF 5.4.5:** xem kết quả mới tại [review 07/12/2026](REVIEW_2026-12-07.md). Chưa nạp bo/đo RF. Không đổi nhãn các kết quả lịch sử bên dưới thành 5.4.5.

**Kết quả lịch sử — ngày 18/11/2026, macOS ARM64, ESP-IDF 5.5.1:**

- **Build và link thành công cả 5 profile** với ESP-IDF 5.5.1, compiler RISC-V Espressif GCC 14.2.0, Zigbee 1.6.8 và ZBOSS 1.6.4. Đã kiểm tra role, Node ID, ZCZR/ZED và flash 8 MB trong từng sdkconfig sinh ra.
- Tạo được bootloader, partition table, ELF và binary ứng dụng cho từng bo; tất cả binary vừa app partition 2 MB. Không phát hiện warning/error biên dịch trong các build log.
- **CTest: 2/2 bộ kiểm thử đạt** (`wsn_core`, `wsn_tools`). Phần C chạy với Clang + AddressSanitizer/UndefinedBehaviorSanitizer, bao gồm 20.000 đầu vào hỏng. Phần công cụ kiểm tra profile tách biệt và Serial nhận dữ liệu theo nhiều chunk, bỏ dòng hỏng/log.
- `dependencies.lock` đã được sinh từ lần resolve thực tế và giữ trong source.

| Profile | Binary ứng dụng | Kích thước xác minh |
|---|---|---:|
| GW | `build/gw/wsn_zigbee_temp_monitor.bin` | 585.984 byte |
| N1 | `build/n1/wsn_zigbee_temp_monitor.bin` | 594.400 byte |
| N2 | `build/n2/wsn_zigbee_temp_monitor.bin` | 594.400 byte |
| N3 | `build/n3/wsn_zigbee_temp_monitor.bin` | 477.920 byte |
| N4 | `build/n4/wsn_zigbee_temp_monitor.bin` | 477.904 byte |

Các file build nằm trong workspace và được gitignore; có thể tái tạo bằng helper. Kích thước có thể thay đổi khi đổi cấu hình hoặc nội dung build. Môi trường SDK dùng cho kiểm tra được đặt trong thư mục tạm `/tmp`; để phát triển lâu dài, cài ESP-IDF theo phần 8, không dựa vào đường dẫn tạm.

Chưa nạp lên bo ESP32-C6 hay đo với SHT40 trong môi trường làm việc này. Các kết quả PDR/RTT/RSSI/LQI, truyền 2-hop, phục hồi tuyến và dòng tiêu thụ cần được ghi nhận theo ma trận trên, không lấy ví dụ JSON/log trong tài liệu làm số đo thực tế.

## 13. Tài liệu tham khảo chính thức

- [ESP-IDF 5.4.5 — bản phát hành chính thức](https://github.com/espressif/esp-idf/releases/tag/v5.4.5).
- [Tài liệu ESP-IDF 5.4.5 cho ESP32-C6](https://docs.espressif.com/projects/esp-idf/en/v5.4.5/esp32c6/get-started/index.html).
- [ESP Zigbee SDK, nhánh API 1.x](https://github.com/espressif/esp-zigbee-sdk/tree/release/v1.0).
- [esp-zigbee-lib 1.6.8](https://components.espressif.com/components/espressif/esp-zigbee-lib/versions/1.6.8/readme).
- [Custom cluster SDK 1.x](https://docs.espressif.com/projects/esp-zigbee-sdk/en/release-v1.0/esp32c6/user-guide/zcl_custom.html).
- [SHT4x datasheet, Sensirion](https://sensirion.com/media/documents/33FD6951/662A593A/HT_DS_Datasheet_SHT4x.pdf).
