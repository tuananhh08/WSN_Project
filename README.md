# WSN Zigbee — Giám sát nhiệt độ đa chặng

Đồ án **EE4552**: xây dựng mạng cảm biến gồm 5 bo ESP32-C6, thu thập nhiệt độ từ 4 cảm biến SHT40 và hiển thị trên Dashboard máy tính. Dự án phục vụ đánh giá truyền thông 1-hop/2-hop, độ tin cậy, phục hồi kết nối và tiêu thụ năng lượng.

**Công nghệ:** ESP-IDF 5.4.5 · ESP Zigbee 1.6.8 · ZBOSS 1.6.4 · Python · SQLite · Streamlit.

> **Trạng thái ngày 07/12/2026:** **5/5 profile firmware build/link đạt** trên ESP-IDF 5.4.5, flash 4 MB; đã đồng bộ Serial v1 với phần mềm PC; **18/18** kiểm thử phần mềm đạt, bao gồm Dashboard. Chưa xác nhận hoạt động trên bo thật, 2-hop, rejoin hoặc thời lượng pin. Kết quả build từng profile được ghi tại [nhật ký kiểm chứng](Firmware/REVIEW_2026-12-07.md).

## Nội dung

- [Kiến trúc hệ thống](#kiến-trúc-hệ-thống)
- [Topology và vai trò](#topology-và-vai-trò)
- [Luồng truyền thông](#luồng-truyền-thông)
- [Định dạng bản tin](#định-dạng-bản-tin)
- [Chạy demo Dashboard](#chạy-demo-dashboard)
- [Triển khai firmware và kết nối bo](#triển-khai-firmware-và-kết-nối-bo)
- [Kiểm thử và giới hạn](#kiểm-thử-và-giới-hạn)
- [Cấu trúc repository](#cấu-trúc-repository)

## Kiến trúc hệ thống

```mermaid
flowchart LR
    subgraph FIELD["Thiết bị cảm biến"]
        S["SHT40"] -->|I²C 100 kHz| MCU["ESP32-C6<br/>Router hoặc End Device"]
    end
    subgraph NETWORK["Mạng Zigbee"]
        MCU -->|Report JSON chia mảnh| R["Router trung gian<br/>Chuyển tiếp tầng NWK"]
        R --> GW["ESP32-C6 Coordinator<br/>Ráp gói · kiểm tra · ACK"]
        MCU -. Đường trực tiếp nếu có .-> GW
    end
    subgraph PC["Máy tính"]
        GW -->|USB Serial · JSONL| RX["gateway.py<br/>Kiểm schema · chống trùng"]
        RX --> DB[("SQLite<br/>Report và trạng thái")]
        RX --> LOG["Raw log JSONL"]
        DB --> UI["Streamlit Dashboard<br/>Nhiệt độ · Online · CSV"]
    end
```

**Gateway trên bo** là Zigbee Coordinator. **Receiver trên PC** là chương trình `gateway.py`; chương trình này đọc Serial, không tạo mạng Zigbee. Dashboard đọc SQLite và không trực tiếp điều khiển radio.

## Topology và vai trò

```mermaid
flowchart BT
    N3["N3 · End Device<br/>SHT40 · nguồn pin dự kiến"] -->|Nhánh 2-hop mục tiêu| N1["N1 · Router<br/>SHT40 · nguồn ổn định"]
    N4["N4 · End Device<br/>SHT40 · nguồn pin dự kiến"] -->|Nhánh 2-hop mục tiêu| N2["N2 · Router<br/>SHT40 · nguồn ổn định"]
    N1 -->|1-hop mục tiêu| GW["GW · Coordinator<br/>Node ID 0"]
    N2 -->|1-hop mục tiêu| GW
    N1 <-. Liên kết dự phòng cần kiểm chứng .-> N2
    GW -->|USB Serial| PC["PC · Receiver và Dashboard"]
```

- **GW / profile `gw`:** khởi tạo hoặc khôi phục mạng, nhận report, theo dõi trạng thái và xuất Serial. Không có cảm biến.
- **N1, N2 / `n1`, `n2`:** Router, vừa đo nhiệt độ vừa chuyển tiếp traffic ở tầng Zigbee. Cần nguồn ổn định.
- **N3, N4 / `n3`, `n4`:** End Device, đo và gửi report; không chuyển tiếp dữ liệu của node khác. Hiện vẫn luôn thức, chưa có Sleepy ED.

Các tuyến N3→N1→GW và N4→N2→GW là **topology thí nghiệm mục tiêu**. Firmware chưa ép parent; Zigbee có thể chọn đường khác. Parent/depth không chứng minh số hop của từng report. Muốn công bố 2-hop hoặc Mesh dự phòng phải có log parent/route hoặc packet capture trong cửa sổ đo.

## Luồng truyền thông

```mermaid
sequenceDiagram
    participant S as SHT40
    participant ED as Node cảm biến
    participant R as Router (nếu đa chặng)
    participant GW as Coordinator
    participant PC as Receiver PC
    participant DB as SQLite
    participant UI as Dashboard
    ED->>S: Đọc mẫu I²C, chu kỳ mặc định 5 s
    S-->>ED: Dữ liệu và CRC
    Note over ED: CRC/sensor lỗi → status=sensor_error, temperature=null
    ED->>R: Report mỗi 10 s · JSON v1 chia mảnh
    R->>GW: Zigbee NWK chuyển tiếp
    Note over GW: Ráp gói ≤ 3 s; kiểm schema và boot/sequence
    GW-->>R: ACK ứng dụng cho report mới hoặc trùng hợp lệ
    R-->>ED: ACK (node chờ tối đa 4 s)
    Note over ED: ACK timeout: ghi log, không retry report ở ứng dụng
    GW->>PC: Record data mới và các sự kiện status
    PC->>DB: Lưu report/status; giữ raw log riêng
    UI->>DB: Đọc run được chọn khi tải/làm mới
    DB-->>UI: Nhiệt độ, trạng thái và lịch sử
```

ACK xác nhận report tại GW, **không xác nhận SQLite đã lưu hay Dashboard đã hiển thị**. GW có thể mất record trên đường Serial khi queue đầy. Mất ACK cũng không đồng nghĩa report chưa tới GW.

```mermaid
flowchart TD
    IN["Dòng Serial"] --> RAW["Lưu raw log với thời gian UTC của PC"]
    RAW --> CHECK{JSON và schema hợp lệ?}
    CHECK -->|Không| DROP["Ghi lý do bỏ qua · tiếp tục đọc"]
    CHECK -->|Có| TYPE{Loại record}
    TYPE -->|status| EVENT["Lưu sự kiện Online hoặc Offline"]
    TYPE -->|data| DEDUP{Trùng run, node, boot, seq?}
    DEDUP -->|Có| DUP["Không thêm report hoặc làm mới trạng thái"]
    DEDUP -->|Không| SENSOR{status cảm biến}
    SENSOR -->|ok| VALUE["Lưu nhiệt độ hợp lệ"]
    SENSOR -->|sensor_error| NULL["Lưu nhiệt độ NULL · node vẫn có thể Online"]
    VALUE --> UI["Dashboard và CSV"]
    NULL --> UI
    EVENT --> UI
```

## Định dạng bản tin

Qua sóng dùng **JSON v1 đúng 10 trường**; GW ráp gói rồi thêm metadata khi xuất Serial. Mỗi record Serial là **một JSON object trên một dòng**. Firmware log có thể xen giữa các dòng JSON.

Ví dụ report từ N3 trước khi GW thêm metadata:

```json
{"v":1,"node_id":3,"boot_id":7,"seq_num":17,"timestamp":120000,"temperature":26.50,"status":"ok","hop_count":null,"source_id":3,"destination_id":0}
```

Ví dụ dòng Serial GW→PC, được receiver hiện tại chấp nhận:

```json
{"v":1,"node_id":3,"boot_id":7,"seq_num":17,"timestamp":120000,"temperature":26.50,"status":"ok","hop_count":null,"source_id":3,"destination_id":0,"type":"data","online":true,"source_addr":31424,"received_ms":121000,"rssi":null,"lqi":null,"rx_unique":18,"rx_duplicate":0,"rx_stale":0}
```

Khi lỗi cảm biến, cùng schema data sử dụng `"status":"sensor_error"` và `"temperature":null`. Sự kiện mất kết nối là record riêng, không có `v`:

```json
{"type":"status","node_id":3,"online":false,"received_ms":156000}
```

Các ví dụ trên minh họa contract, không phải số đo thực nghiệm.

- `node_id`: 1–4; Python ánh xạ sang N1–N4 để hiển thị. `seq_num → seq`, `temperature → temp_c`, `timestamp → node_uptime_ms` là tên cột nội bộ.
- `boot_id` và `seq_num`: phân biệt phiên khởi động và chống trùng. DB dùng khóa `(run_id, node_id, boot_id, seq)`.
- `timestamp`: uptime lúc lấy mẫu, ms. `received_ms`: uptime GW. `received_at`: UTC do PC tạo; không trừ hai uptime để tính RTT.
- `hop_count`, `rssi`, `lqi`: hiện null trên Serial khi chưa có phép đo được xác nhận. `source_addr` là địa chỉ nguồn report, không phải relay.
- RTT hiện nằm trong log ACK tại node gửi; Dashboard không tự điền RTT cho dữ liệu thật.

Chi tiết schema, khác biệt trước sửa và quyết định đồng bộ: [Contract Serial v1](Firmware/MESSAGE_FORMAT_PROPOSAL.md).

## Chạy demo Dashboard

Không cần ESP32 hoặc cảm biến. Chạy từ thư mục gốc repository trên Windows PowerShell, dùng Python 3.10 trở lên:

```powershell
cd Software-Test
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe gateway.py --demo-failover --run-id DEMO_README_001
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

Mở địa chỉ do Streamlit hiển thị, thường là [localhost:8501](http://localhost:8501). Chọn run `DEMO_README_001`. Khi chạy demo lần khác, dùng Run ID mới để tránh gộp các lần thử.

**Kịch bản demo:** 20 chu kỳ, mỗi chu kỳ 10 s; bỏ một report N1; N2 ngừng gửi từ chu kỳ 11; N4 mất hai chu kỳ rồi có annotation chuyển parent N2→N1. Mẫu cuối N3 bị lỗi cảm biến. Có **67 report và 2 sự kiện status**; bảng sự kiện còn lưu các data event để tính trạng thái.

Dashboard hiển thị:

- Bốn ô node với đúng vai trò: N1/N2 Router; N3/N4 End Device.
- Ở cuối demo: N1 khoảng **28,10 °C**, N2 **Offline** với mẫu cũ **27,70 °C**, N3 **Lỗi cảm biến / --**, N4 khoảng **29,90 °C**.
- Biểu đồ nhiệt độ hợp lệ, lịch sử report, sự kiện Online/Offline và nút xuất CSV riêng.
- Tuyến demo N4 chuyển N2→N1 được ghi rõ là mô phỏng. Report v1 vẫn giữ `hop_count=null`; annotation chỉ được thêm vào DB demo.

Demo dùng thời điểm cuối dữ liệu làm mốc hiển thị để xem lại được kịch bản. Dữ liệu thật dùng giờ hiện tại của PC. Bấm **Làm mới dữ liệu** để cập nhật trang; Dashboard chưa tự polling.

Muốn demo không mất Router:

```powershell
.\.venv\Scripts\python.exe gateway.py --demo --run-id DEMO_NORMAL_001
```

SQLite nằm tại `Software-Test/wsn.db`; raw log tại `Software-Test/logs/<run-id>.jsonl`. Receiver tự backup DB legacy trước migration; không cần xóa dữ liệu cũ. Đầu vào legacy chỉ nhận khi chọn `--schema legacy`, không tự nhận lẫn với firmware v1.

## Triển khai firmware và kết nối bo

**Phần cứng:** 5 ESP32-C6, 4 SHT40; mặc định flash **4 MB**, SDA GPIO6, SCL GPIO7, bus 100 kHz. Chọn địa chỉ sensor trong menuconfig: AD1B `0x44`, BD1B `0x45`, CD1B `0x46`. Cần pull-up ngoài và kiểm pinout/mạch nguồn theo [checklist PCB](Hardware/README.md).

Trong ESP-IDF Terminal đã kích hoạt **5.4.5**:

```powershell
cd Firmware
python tools/build.py gw build
python tools/build.py n1 build
python tools/build.py n2 build
python tools/build.py n3 build
python tools/build.py n4 build
python tools/build.py gw flash monitor --port COM5
```

Mỗi profile có sdkconfig/build riêng. Với build cũ, vào `python tools/build.py <node> menuconfig` chọn flash 4 MB; sửa defaults không ghi đè sdkconfig đã tồn tại. Thay COM theo Device Manager, nạp đúng profile cho từng bo. Không chạy monitor và receiver cùng một cổng.

Sau khi đóng monitor, mở terminal Python tại `Software-Test`:

```powershell
.\.venv\Scripts\python.exe gateway.py --port COM5 --baud 115200 --run-id RF_001
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

Chạy hai lệnh trong **hai terminal** vì receiver chạy liên tục. Mạng mở join 180 s sau khi GW khởi động; chưa có lệnh Serial mở lại. Chu kỳ mặc định lấy mẫu/report/Offline là **5 s / 10 s / 35 s**. Khi đổi chu kỳ, điều chỉnh timeout firmware và Dashboard tương ứng.

Xem [hướng dẫn triển khai và test plan](Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md) để commissioning, capture log và kiểm thử từng bước.

## Kiểm thử và giới hạn

Tại thư mục gốc, sau khi cài dependency PC:

```powershell
python Firmware/tests/test_tools.py
$env:CJSON_DIR = 'C:/Espressif/frameworks/esp-idf-v5.4.5/components/json/cJSON'
Software-Test/.venv/Scripts/python.exe -m unittest discover -s Software-Test -v
```

Test contract biên dịch encoder firmware C bằng **GCC host**; đặt `CJSON_DIR` theo máy của bạn. Thiếu GCC/cJSON hoặc Streamlit thì test tương ứng báo skip, không được tính là đã kiểm chứng. Host tests C đầy đủ và test trên bo được mô tả trong [Firmware Summary](Firmware/Firmware_Summary.md).

**Đã kiểm chứng trên PC:** parser v1, data/status/null, duplicate/reboot/wrap, buffer Serial, migration có backup, encoder C và 4 kịch bản Dashboard. Chưa kiểm chứng I²C/RF trên hardware.

**Giới hạn cần ghi trong báo cáo:**

- JSON chia mảnh 40 byte payload/mảnh; PDR chịu ảnh hưởng phân mảnh, timeout và tầng truyền. Không tự động retry report ở ứng dụng.
- Tỷ lệ nhận theo khoảng sequence trên Dashboard là **ước lượng**, bỏ sót mất gói ở đầu/cuối cửa sổ. PDR thực nghiệm cần TX log và cửa sổ đo thống nhất.
- Chọn parent không khóa tuyến mesh; mất Router/rejoin cần đo độc lập. Không suy hop từ depth hoặc ID node.
- End Device hiện luôn thức. Chưa có đo dòng hoặc cam kết thời lượng pin 18650.
- Log `WSN_STACK` mỗi 30 s hỗ trợ đo mức stack trống nhỏ nhất trên bo; build thành công không chứng minh đủ stack trong mọi kịch bản.

## Cấu trúc repository

```text
Firmware/                 Firmware ESP-IDF, cấu hình 5 bo, host tests và công cụ
  main/                   Sensor, protocol, transport, network, Zigbee, Serial
  config/                 Profile gw, n1, n2, n3, n4
  tools/                  Build từng bo và capture Serial
  tests/                  Test C, fixture encoder, test công cụ Python
Software-Test/            Receiver, SQLite, Dashboard và kiểm thử
  gateway.py              Serial receiver, migration và demo
  protocol.py             Validator Serial v1/legacy và buffer dòng
  dashboard.py            Giao diện Streamlit
  dashboard_logic.py      Logic trạng thái và khoảng sequence
Hardware/                 Checklist PCB/BOM; chưa có schematic hoàn chỉnh
docs/PROJECT_PLAN.md      Kế hoạch và phạm vi đồ án lưu trữ
```

## Tài liệu và lộ trình

- [Hướng dẫn triển khai, đo kiểm và nghiệm thu](Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md)
- [Kiến trúc firmware](Firmware/Firmware_Summary.md)
- [Contract bản tin đã duyệt](Firmware/MESSAGE_FORMAT_PROPOSAL.md)
- [Nhật ký review và kiểm chứng](Firmware/REVIEW_2026-12-07.md)
- [Hướng dẫn phần mềm PC](Software-Test/README.md)
- [Checklist PCB và nguồn](Hardware/README.md)
- [Kế hoạch đồ án và các mốc tuần](docs/PROJECT_PLAN.md)

Bước tiếp theo: chốt BOM/PCB, chạy chuỗi SHT40→Zigbee→Serial→Dashboard trên bo; xác minh hai nhánh 2-hop trước demo tuần 8; kiểm thử mất Router và đo năng lượng. Sleepy ED, điều khiển commissioning chọn parent và transport binary là hạng mục tiếp theo, chưa được trình bày như tính năng đã hoàn thành.
