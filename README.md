# WSN Zigbee — Giám sát nhiệt độ đa chặng

Đồ án **EE4552**: xây dựng mạng cảm biến gồm 5 bo ESP32-C6, thu thập nhiệt độ từ 4 cảm biến SHT40 và hiển thị trên Dashboard máy tính. Dự án phục vụ đánh giá truyền thông 1-hop/2-hop, độ tin cậy, phục hồi kết nối và tiêu thụ năng lượng.

**Công nghệ:** ESP-IDF 5.5.1 · ESP Zigbee 1.6.8 · ZBOSS 1.6.4 · Python · SQLite · Streamlit.

> **Kết quả kiểm chứng ngày 15/12/2026:** build ESP-IDF 5.5.1 thành công cho gw, n1, n2, n3 và các biến thể thí nghiệm. **33/33 kiểm thử phần mềm PC**, 6/6 test công cụ và toàn bộ host test C đạt. Telemetry v2, sleepy ED, 2-hop, rejoin và năng lượng cần đo trên bo thật theo [quy trình T1–T8](Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#kiểm-thử-t1t8-trên-bo).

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
    subgraph FIELD [Thiết bị cảm biến]
        S["SHT40"] -->|I²C 100 kHz| MCU["ESP32-C6<br/>Router hoặc End Device"]
    end
    subgraph NETWORK [Mạng Zigbee]
        R["Router trung gian<br/>Chuyển tiếp tầng NWK"]
        R --> GW["ESP32-C6 Coordinator<br/>Ráp gói · kiểm tra · ACK"]
    end
    subgraph PC [Máy tính]
        RX["gateway.py<br/>Kiểm schema · chống trùng"]
        RX --> DB[("SQLite<br/>Report và trạng thái")]
        RX --> LOG["Raw log JSONL"]
        DB --> UI["Streamlit Dashboard<br/>Nhiệt độ · Online · CSV"]
    end
    MCU -->|Report JSON chia mảnh| R
    MCU -.->|Đường trực tiếp nếu có| GW
    GW -->|USB Serial · JSONL| RX
```

**Gateway trên bo** là Zigbee Coordinator. **Receiver trên PC** là chương trình `gateway.py`; chương trình này đọc Serial, không tạo mạng Zigbee. Dashboard đọc SQLite và không trực tiếp điều khiển radio.

## Topology và vai trò

```mermaid
flowchart BT
    N3["N3 · End Device<br/>SHT40 · nguồn pin dự kiến"] -->|Nhánh 2-hop mục tiêu| N1["N1 · Router<br/>SHT40 · nguồn ổn định"]
    N4["N4 · End Device<br/>SHT40 · nguồn pin dự kiến"] -->|Nhánh 2-hop mục tiêu| N2["N2 · Router<br/>SHT40 · nguồn ổn định"]
    N1 -->|1-hop mục tiêu| GW["GW · Coordinator<br/>Node ID 0"]
    N2 -->|1-hop mục tiêu| GW
    N1 -.-|Liên kết dự phòng cần kiểm chứng| N2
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
    ED->>R: Report mỗi 10 s · JSON v2 chia mảnh (kèm RTT report trước, parent, RSSI/LQI)
    R->>GW: Zigbee NWK chuyển tiếp
    Note over GW: Ráp gói trong 3 s, kiểm tra schema và boot/sequence
    GW-->>R: ACK ứng dụng cho report mới hoặc trùng hợp lệ
    R-->>ED: ACK (node chờ tối đa 4 s, đo RTT)
    Note over ED: Hết 4 s chưa có ACK → gửi lại cả report (mặc định tối đa 2 lần), rồi ghi ACK_TIMEOUT
    GW->>PC: Record data mới và các sự kiện status
    PC->>DB: Lưu report và trạng thái, giữ raw log riêng
    UI->>DB: Đọc run được chọn khi tải/làm mới
    DB-->>UI: Nhiệt độ, trạng thái và lịch sử
```

ACK xác nhận report tại GW, **không xác nhận SQLite đã lưu hay Dashboard đã hiển thị**. GW có thể mất record trên đường Serial khi queue đầy. Mất ACK cũng không đồng nghĩa report chưa tới GW.

```mermaid
flowchart TD
    IN["Dòng Serial"] --> RAW["Lưu raw log với thời gian UTC của PC"]
    RAW --> CHECK{"JSON và schema hợp lệ?"}
    CHECK -->|Không| DROP["Ghi lý do bỏ qua · tiếp tục đọc"]
    CHECK -->|Có| TYPE{"Loại record"}
    TYPE -->|status| EVENT["Lưu sự kiện Online hoặc Offline"]
    TYPE -->|data| DEDUP{"Trùng run, node, boot, seq?"}
    DEDUP -->|Có| DUP["Không thêm report hoặc làm mới trạng thái"]
    DEDUP -->|Không| SENSOR{"Trạng thái cảm biến"}
    SENSOR -->|ok| VALUE["Lưu nhiệt độ hợp lệ"]
    SENSOR -->|sensor_error| NULL["Lưu nhiệt độ NULL · node vẫn có thể Online"]
    VALUE --> UI["Dashboard và CSV"]
    NULL --> UI
    EVENT --> UI
```

## Định dạng bản tin

Qua sóng dùng **JSON v2 (17 trường)**: 10 trường cơ bản cộng telemetry do node tự đo. GW vẫn nhận JSON v1 (10 trường) của node chưa nạp lại. GW ráp gói rồi thêm metadata khi xuất Serial. Mỗi record Serial là **một JSON object trên một dòng**. Firmware log có thể xen giữa các dòng JSON.

Ví dụ report từ N3 trước khi GW thêm metadata:

```json
{"v":2,"node_id":3,"boot_id":7,"seq_num":17,"timestamp":120000,"temperature":26.50,"status":"ok","hop_count":null,"source_id":3,"destination_id":0,"period_ms":10000,"parent":49776,"p_rssi":-61,"p_lqi":200,"rtt_ms":85,"retx":2,"ack_fail":1}
```

Ví dụ dòng Serial GW→PC, được receiver hiện tại chấp nhận:

```json
{"v":2,"node_id":3,"boot_id":7,"seq_num":17,"timestamp":120000,"temperature":26.50,"status":"ok","hop_count":null,"source_id":3,"destination_id":0,"period_ms":10000,"parent":49776,"p_rssi":-61,"p_lqi":200,"rtt_ms":85,"retx":2,"ack_fail":1,"type":"data","online":true,"source_addr":31424,"received_ms":121000,"rssi":-37,"lqi":219,"rx_unique":18,"rx_duplicate":0,"rx_stale":0,"route_hops":2,"relay_addr":49776}
```

Khi lỗi cảm biến, cùng schema data sử dụng `"status":"sensor_error"` và `"temperature":null`. Sự kiện mất kết nối là record riêng, không có `v`:

```json
{"type":"status","node_id":3,"online":false,"received_ms":156000}
```

Các ví dụ trên minh họa contract, không phải số đo thực nghiệm.

- `node_id`: 1–4; Python ánh xạ sang N1–N4 để hiển thị. `seq_num → seq`, `temperature → temp_c`, `timestamp → node_uptime_ms` là tên cột nội bộ.
- `boot_id` và `seq_num`: phân biệt phiên khởi động và chống trùng. DB dùng khóa `(run_id, node_id, boot_id, seq)`.
- `timestamp`: uptime lúc lấy mẫu, ms. `received_ms`: uptime GW. `received_at`: UTC do PC tạo; không trừ hai uptime để tính RTT.
- `rssi`, `lqi`: đo tại GW cho **chặng cuối** (node đi qua router thì là link router→GW); null khi chưa có.
- `route_hops`, `relay_addr`: đường đi GW xác định theo thứ tự: (1) node là **child** của GW → 1 hop; (2) report v2 có `parent` → 1 hop nếu `parent` là GW, 2 hop qua `parent` nếu parent là neighbor của GW; (3) node v1 → ước lượng từ bảng neighbor/route của GW (bảng route mô tả chiều GW→node). null khi chưa xác định được. Receiver đổi `relay_addr` thành tên node (`relay_id`: GW, N1, …).
- `parent`, `p_rssi`, `p_lqi`: next hop do **node tự đọc** từ bảng của nó (ED: parent; Router: GW hoặc next hop tới GW) và chất lượng link tới next hop đó. Receiver đổi `parent` thành tên (`parent_id`). Đây là bằng chứng phía nguồn cho đường 2-hop (T3). Link chưa từng đo (ZBOSS điền rssi=127, lqi=0) được gửi và lưu là null; ED có nhiều mục PARENT thì mục có link đo được thắng (mục PARENT cũ từ lần join trước bị bỏ qua).
- `rtt_ms`: RTT của report **trước** (từ lần phát cuối đến ACK, cùng đồng hồ node), null nếu report trước không được ACK. Không phải độ trễ một chiều.
- `retx`, `ack_fail`: bộ đếm tích lũy từ khi boot: số lần gửi lại và số report bỏ cuộc. `period_ms`: chu kỳ gửi đã cấu hình.
- `hop_count` trong report radio vẫn là null. `source_addr` là địa chỉ nguồn report, không phải relay.

Xem [đặc tả Serial v1](Firmware/README.md#serial-v1) để đối chiếu schema và kiểu dữ liệu từng trường.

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

**Kịch bản demo:** 20 chu kỳ, mỗi chu kỳ 10 s; bỏ một report N1; mốc "tat N2" ở chu kỳ 8, N2 ngừng gửi từ đó; N4 mất năm chu kỳ rồi đổi parent N2→N1. Mẫu cuối N3 bị lỗi cảm biến. Có **61 report, 2 sự kiện status và 1 mốc đánh dấu**; bảng sự kiện còn lưu các data event để tính trạng thái.

Dashboard hiển thị:

- Bốn ô node với đúng vai trò: N1/N2 Router; N3/N4 End Device.
- Ở cuối demo: N1 khoảng **28,10 °C**, N2 **Offline** với mẫu cũ **27,70 °C**, N3 **Lỗi cảm biến / --**, N4 khoảng **29,90 °C**.
- Banner cảnh báo Offline/vượt ngưỡng, bảng PDR/RTT/gửi lại/tuyến theo node, bảng T6 (phát hiện và phục hồi theo mốc).
- Biểu đồ nhiệt độ, RSSI, LQI, RTT; lịch sử report, mốc đánh dấu, sự kiện Online/Offline; xuất CSV và Excel.
- Tuyến demo N4 chuyển N2→N1 và mọi số RSSI/RTT đều là dữ liệu kịch bản, không phải đo RF.

Demo dùng thời điểm cuối dữ liệu làm mốc hiển thị để xem lại được kịch bản. Dữ liệu thật dùng giờ hiện tại của PC. Dashboard tự làm mới dữ liệu mỗi 5 s (tắt/bật và đổi chu kỳ ở sidebar); run mới tự xuất hiện trong danh sách và được chọn nếu bạn đang xem run mới nhất.

Muốn demo không mất Router:

```powershell
.\.venv\Scripts\python.exe gateway.py --demo --run-id DEMO_NORMAL_001
```

SQLite nằm tại `Software-Test/wsn.db`; raw log tại `Software-Test/logs/<run-id>.jsonl`. Receiver tự backup DB legacy trước migration; không cần xóa dữ liệu cũ. Đầu vào legacy chỉ nhận khi chọn `--schema legacy`, không tự nhận lẫn với firmware v1.

## Triển khai firmware và kết nối bo

**Phần cứng:** 5 ESP32-C6, 4 SHT40; mặc định flash **4 MB**, SDA GPIO6, SCL GPIO7, bus 100 kHz. Chọn địa chỉ sensor trong menuconfig: AD1B `0x44`, BD1B `0x45`, CD1B `0x46`. Cần pull-up ngoài và kiểm pinout/mạch nguồn theo [checklist PCB](Hardware/README.md).

Trong ESP-IDF Terminal đã kích hoạt **5.5.1**:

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

Chạy hai lệnh trong **hai terminal** vì receiver chạy liên tục. Gõ ghi chú + Enter trong cửa sổ receiver để đánh dấu mốc (ví dụ `tat N1`). Mạng mở join 180 s sau khi GW khởi động; nhấn nút **BOOT** trên GW (GPIO9, cấu hình `WSN_JOIN_BUTTON_GPIO`) để mở lại thêm 180 s. Chu kỳ mặc định lấy mẫu/report/Offline là **5 s / 10 s / 35 s**; GW và Dashboard tự giãn timeout cho node báo chu kỳ dài hơn. Biến thể chu kỳ khác hoặc End Device ngủ: `python tools/build.py n3 --report-ms 60000 --sleepy build` ([bảng biến thể](Firmware/README.md#biến-thể-cho-thí-nghiệm)).

## Thí nghiệm T1–T8

| Mã | Firmware/phần mềm hỗ trợ | Lấy số liệu |
|---|---|---|
| T1 Đo nhiệt độ | Report mỗi chu kỳ, lỗi CRC thành sensor_error | `analyze.py t1 RUN --ref 26.4` |
| T2 1-hop | RTT do node đo, RSSI/LQI hai phía, gửi lại có đếm | `analyze.py summary RUN` |
| T3 2-hop | Parent do node báo + ước lượng tuyến tại GW + log LINK/ROUTE ở relay, capture `--raw` | `analyze.py summary RUN` (cột route) |
| T4 Tải đa nút | Biến thể chu kỳ 2 s, PDR theo seq | `analyze.py summary T4_1N T4_2N T4_3N` |
| T5 Vị trí/vật cản | RSSI/LQI tại GW và tại node, mốc đổi vị trí | `analyze.py summary T5_P1 T5_P2 ...` |
| T6 Lỗi và khôi phục | Status Offline, banner cảnh báo, mốc lỗi/khôi phục | `analyze.py t6 RUN` |
| T7 Năng lượng | Biến thể sleepy ED, 2 chu kỳ, log ENERGY | `analyze.py energy --period 10 60 ...` |
| T8 Tích hợp | Dashboard: nhiệt độ theo node, lịch sử, ngưỡng, Offline, CSV/Excel, tuyến 2-hop | Nút xuất hoặc `analyze.py export RUN --xlsx` |

Thao tác chi tiết, số gói tối thiểu và công thức: [quy trình T1–T8](Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#kiểm-thử-t1t8-trên-bo).

Xem [hướng dẫn triển khai và test plan](Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md) để commissioning, capture log và kiểm thử từng bước.

## Kiểm thử và giới hạn

Tại thư mục gốc, sau khi cài dependency PC:

```powershell
python Firmware/tests/test_tools.py
$env:CJSON_DIR = 'D:/esp/Espressif/frameworks/esp-idf-v5.5.1/components/json/cJSON'
Software-Test/.venv/Scripts/python.exe -m unittest discover -s Software-Test -v
```

Test contract biên dịch encoder C bằng **GCC host**. Đặt `CJSON_DIR` theo máy của bạn và cài Streamlit để chạy đủ các test. Xem [hướng dẫn kiểm thử trên PC và trên bo](Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#kiểm-thử-trên-pc).

**Đã kiểm chứng trên PC:** JSON v1/v2, telemetry node, data/status/null, duplicate/reboot/wrap, buffer Serial, migration DB có backup, mốc đánh dấu, các bảng phân tích (PDR, RTT, T1, T6, năng lượng, Excel), encoder C và 4 kịch bản Dashboard. Chưa kiểm chứng I²C/RF trên hardware.

**Giới hạn cần ghi trong báo cáo:**

- JSON chia mảnh 40 byte payload/mảnh; PDR chịu ảnh hưởng phân mảnh, timeout và tầng truyền. Node gửi lại report tối đa `WSN_ACK_RETRIES` lần (mặc định 2) khi hết ACK; GW chống trùng nên chỉ lưu một lần.
- PDR tính theo cửa sổ seq_num (report đầu đến report cuối nhận được); mất gói trước report đầu hoặc sau report cuối không được đếm. Bắt đầu và kết thúc cửa sổ khi mạng ổn định, ≥100 report mỗi cấu hình.
- Chọn parent không khóa tuyến mesh; mất Router/rejoin cần đo độc lập. Không suy hop từ depth hoặc ID node.
- Profile End Device mặc định luôn bật RX; biến thể `--sleepy` có light sleep nhưng chưa chạy trên bo. Chưa có số đo dòng hoặc cam kết thời lượng pin 18650.
- Log `WSN_STACK` mỗi 30 s hỗ trợ đo mức stack trống nhỏ nhất trên bo; build thành công không chứng minh đủ stack trong mọi kịch bản.

## Cấu trúc repository

```text
Firmware/                 Firmware ESP-IDF, cấu hình 5 bo, host tests và công cụ
  main/                   Sensor, protocol, transport, network, Zigbee, Serial
  config/                 Profile gw, n1..n4 và sleepy.defaults (End Device ngủ)
  tools/                  Build từng bo/biến thể và capture Serial (JSON hoặc --raw)
  tests/                  Test C, fixture encoder, test công cụ Python
Software-Test/            Receiver, SQLite, Dashboard và kiểm thử
  gateway.py              Serial receiver, migration và demo
  protocol.py             Validator Serial v1/legacy và buffer dòng
  dashboard.py            Giao diện Streamlit
  dashboard_logic.py      Logic trạng thái và khoảng sequence
  analyze.py              Bảng số liệu T1-T8, xuất CSV/Excel
Hardware/                 Checklist PCB/BOM; chưa có schematic hoàn chỉnh
docs/PROJECT_PLAN.md      Kế hoạch và phạm vi đồ án lưu trữ
```

## Tài liệu và lộ trình

- [Hướng dẫn triển khai, đo kiểm và nghiệm thu](Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md)
- [Tổng hợp firmware, giao thức và kết quả kiểm chứng](Firmware/README.md)
- [Hướng dẫn phần mềm PC](Software-Test/README.md)
- [Checklist PCB và nguồn](Hardware/README.md)
- [Kế hoạch đồ án và các mốc tuần](docs/PROJECT_PLAN.md)

Bước tiếp theo: nạp lại cả năm bo, chạy T1–T8 theo hướng dẫn; kiểm tra biến thể sleepy ED trên bo trước khi đo T7. Điều khiển commissioning chọn parent, cấu hình từ xa và transport binary chưa được làm.
