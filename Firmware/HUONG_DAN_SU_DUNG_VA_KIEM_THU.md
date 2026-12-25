# Hướng dẫn sử dụng và kiểm thử firmware WSN

Quy trình chính dùng Windows PowerShell và ESP-IDF 5.5.1. Các cấu hình mặc định, vai trò từng profile và định dạng bản tin được mô tả trong [tổng hợp firmware](README.md).

## Chuẩn bị bo và môi trường

1. Dán nhãn năm bo GW, N1–N4. Chỉ N1–N4 cần SHT40. Nối 3V3, GND chung, SDA GPIO6 và SCL GPIO7 theo pinout thực của module. Dùng pull-up ngoài lên 3,3 V trên cả SDA/SCL. Xem [checklist PCB](../Hardware/README.md).
2. Xác nhận mã cảm biến. AD1B dùng `0x44`, BD1B dùng `0x45`, CD1B dùng `0x46`. Chỉnh `WSN_SHT40_I2C_ADDRESS` trong menuconfig khi cần.
3. Dùng bộ ESP-IDF **5.5.1** (manifest chấp nhận 5.4.5 đến trước 5.6.0) cho target ESP32-C6. Với VS Code, chọn đúng bộ IDF rồi mở **ESP-IDF: Open ESP-IDF Terminal** và chạy `idf.py --version`. Component Manager lấy Zigbee/ZBOSS theo manifest và lock có sẵn.
4. Xác định cổng COM bằng Device Manager và cáp USB có data. Console mặc định dùng USB Serial/JTAG tích hợp. Bo chỉ có USB–UART cần chọn console UART0 trong menuconfig trước khi build.

## Build, nạp và join mạng

Từ thư mục gốc repository, chạy trong ESP-IDF Terminal:

```powershell
cd Firmware
foreach ($wsnNode in 'gw', 'n1', 'n2', 'n3', 'n4') {
    python tools/build.py $wsnNode build
    if ($LASTEXITCODE -ne 0) { break }
}
```

Helper tách build và sdkconfig trong `build/<profile>/`. Ví dụ, chạy `python tools/build.py n3 menuconfig` để kiểm role, Node ID, variant Zigbee và flash 4 MB. Defaults chỉ áp dụng cho cấu hình mới. Với build cũ, chỉnh flash trong menuconfig của từng profile rồi build lại. Giữ kênh và Extended PAN giống nhau trên tất cả các bo. Offline timeout phải lớn hơn chu kỳ report.

Nạp đúng profile cho từng bo, thay COM bằng cổng thực tế:

```powershell
python tools/build.py gw flash monitor --port COM5
python tools/build.py n1 flash monitor --port COM6
```

Thoát monitor bằng **Ctrl+]**. Thực hiện tương tự cho n2, n3 và n4. Quan sát theo thứ tự:

1. **GW** khởi động và báo Network ready cùng PAN/kênh. Sau đó GW mở cửa sổ join mặc định 180 s.
2. **N1/N2** join và gửi dữ liệu cảm biến. Ở node, tìm log TX và ACK có node/boot/seq khớp. Ở GW, tìm record type=data có đúng Node ID.
3. **N3/N4** join sau khi Router sẵn sàng. Với 2-hop, kiểm parent thực tế tại ED và đường Router→GW. Thứ tự bật bo chỉ hỗ trợ commissioning.
4. Nếu hết cửa sổ join, nhấn nút BOOT trên GW để mở lại 180 s (hoặc reboot GW). Reboot hoặc flash thường giữ mạng đã lưu. Đổi kênh, PAN, role hoặc Node ID có thể cần commissioning sạch theo mục xử lý lỗi.

## Thu Serial và mở Dashboard

Cài [phần mềm PC](../Software-Test/README.md), sau đó đóng monitor trên cổng GW. Chạy receiver và Dashboard trong hai terminal tại Software-Test:

```powershell
.\.venv\Scripts\python.exe gateway.py --port COM5 --baud 115200 --run-id RF_001
```

```powershell
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

Chọn run `RF_001`; Dashboard tự làm mới mỗi 5 s. Dùng Run ID mới cho mỗi lần đo. Dữ liệu lưu vào `wsn.db` và `logs/<run-id>.jsonl`. Giữ timeout PC phù hợp với Offline timeout firmware, mặc định 35 s. Để thử giao diện trước khi nối bo, dùng [demo mô phỏng](../README.md#chạy-demo-dashboard).

Có thể thu riêng các dòng JSON từ cổng GW bằng serial_capture.py trong môi trường Python có pyserial. Ví dụ từ thư mục Firmware:

```powershell
..\Software-Test\.venv\Scripts\python.exe tools/serial_capture.py COM5 --output gateway.jsonl
```

Công cụ này lọc để chỉ giữ JSON có type=data hoặc type=status. Để đo mạng, lưu thêm console nguồn và GW có TX, ACK, ACK_TIMEOUT, LINK, ROUTE, WSN_STACK và cảnh báo queue. Mỗi COM chỉ dành cho một chương trình đọc tại một thời điểm.

## Kiểm thử trên PC

Tại thư mục Firmware, dùng CMake, GCC/Clang **host** và thư mục cJSON chứa cJSON.c/cJSON.h. Ví dụ Windows PowerShell:

```powershell
cmake -S tests -B build/host-test -G Ninja "-DCJSON_DIR=$env:IDF_PATH/components/json/cJSON"
cmake --build build/host-test
ctest --test-dir build/host-test --output-on-failure
```

Chạy ở môi trường PC có compiler host, tránh chọn compiler RISC-V bằng CC/CXX. Trên Linux có thể thêm -DWSN_SANITIZERS=ON. CTest chạy wsn_core và wsn_tools. Kiểm thử receiver và Dashboard theo [hướng dẫn phần mềm PC](../Software-Test/README.md#kiểm-thử).

## Kiểm thử T1–T8 trên bo

Phần này theo bảng T1–T8 của đề bài EE4552. Nạp lại **cả năm bo** bằng firmware hiện tại để report mang RTT, parent, RSSI/LQI phía node (JSON v2).

### Chuẩn bị chung cho mọi bài

1. **Một Run ID cho mỗi cấu hình**, ví dụ `T2_1HOP`, `T4_2N`, `T5_P3`. Ghi phiếu cấu hình theo mục 10 của template: kênh 13, công suất phát mặc định của SDK, vị trí/phòng, khoảng cách, vật cản, chu kỳ gửi, nguồn cấp, thời gian đo.
2. **Receiver** trong Software-Test: `.\.venv\Scripts\python.exe gateway.py --port COM5 --run-id T2_1HOP`. Gõ một ghi chú rồi Enter ngay trong cửa sổ đó để **đánh dấu thời điểm**, ví dụ `bat dau`, `tat N1`, `bat lai N1`, `N3 sang phong 202`. Từ terminal khác: `gateway.py --run-id T2_1HOP --mark "tat N1"`.
3. **Log thô của node** (nguồn hoặc relay) có giờ PC, chạy trong thư mục Firmware:

   ```powershell
   ..\Software-Test\.venv\Scripts\python.exe tools/serial_capture.py COM8 --raw --output ..\Software-Test\logs\T3_N3.log
   ```

   Log GW nằm sẵn trong `Software-Test/logs/<run-id>.jsonl` (cả JSON lẫn log ESP-IDF, kèm mốc đánh dấu).
4. **≥100 report nguồn mỗi cấu hình.** Ở 10 s cần khoảng 17 phút. Để nhanh hơn, nạp biến thể 2 s: `python tools/build.py n1 --report-ms 2000 flash --port COM6`, tức khoảng 4 phút cho 100 report.
5. **Bảng kết quả:** `.\.venv\Scripts\python.exe analyze.py summary <RUN> [<RUN> ...]` cho PDR, RTT, gửi lại, RSSI/LQI và tuyến. Thêm `--since "2026-12-15 14:05" --until ...` để chỉ lấy cửa sổ ổn định, `--csv file.csv` để lưu cho báo cáo. Dashboard hiển thị cùng bảng.

| Mã | Cấu hình và thao tác | Lệnh lấy số liệu | Minh chứng |
|---|---|---|---|
| **T1** Đo nhiệt độ | Đặt các node và nhiệt kế tham chiếu sát nhau, cùng độ cao, tránh nắng/quạt. Chờ ổn định 15 phút rồi ghi ≥30 report/node. Lặp ở mức nhiệt thứ hai nếu có thể. Ghi tên, độ chính xác thiết bị tham chiếu. | `analyze.py t1 T1_A --ref 26.4`, hoặc `--ref-csv ref.csv` (cột `time,ref_c`, giờ máy) khi đọc tham chiếu nhiều lần | bias, MAE, sai số lớn nhất, std (độ lặp lại); ảnh bố trí |
| **T2** 1-hop | Chỉ GW + N1 (hoặc ED gần GW có parent = GW). Kiểm `route = N1 -> GW`, `hops_gw = 1`. Chạy ≥100 report. | `analyze.py summary T2_1HOP` | Log TX/ACK của node (`--raw`), JSON tại GW; PDR, RTT mean/median/p95/max, retx, ack_fail, RSSI tại GW (`gw_rssi`) và tại node (`parent_rssi`) |
| **T3** 2-hop | N3 ở phòng khác/sau tường so với GW, N1 nằm giữa, để N3 chọn parent N1. Capture đồng thời N3 (nguồn), N1 (relay) và GW. Quay video Dashboard + bo. | `analyze.py summary T3_2HOP T2_1HOP` để so RTT/PDR 1-hop và 2-hop | Tuyến `N3 -> N1 -> GW` do N3 tự báo; log LINK của N1 thấy N3 với relationship=1 (child), đây là bằng chứng chính; GW tự ước lượng `hops_gw = 2` qua N1 và `route_check = ok` (trống nếu GW chưa có route tới N3); sơ đồ tuyến. Nếu `route_check` báo lệch (như RF_004: N3 báo N1 nhưng GW nghe N3 trực tiếp, RSSI khác hẳn N1) thì N3 vẫn là child của GW: erase-flash N3 tại vị trí mới hoặc đưa N3 ra xa GW rồi đo lại |
| **T4** Tải đa nút | Giữ nguyên vị trí và chu kỳ (nên dùng biến thể 2 s). Ba run: chỉ N1 bật (`T4_1N`), N1+N2 (`T4_2N`), N1+N2+N3 (`T4_3N`). Mỗi run ≥100 report/node. | `analyze.py summary T4_1N T4_2N T4_3N --csv T4.csv` | Bảng PDR, RTT, retx theo số nút phát; nhận xét va chạm/hàng đợi |
| **T5** Vị trí, vật cản | Một cặp node cố định, đổi vị trí: P1 cùng phòng 1 m, P2 5 m, P3 qua một tường, P4 khác tầng hoặc hai tường. Một run mỗi vị trí, hoặc một run có mốc `N3 sang P3`. | `analyze.py summary T5_P1 T5_P2 T5_P3 T5_P4` | RSSI/LQI hai phía, PDR, RTT, tuyến có đổi không; sơ đồ mặt bằng |
| **T6** Lỗi và khôi phục | Mạng ổn định, N3 đi qua N1. Gõ `tat N1` rồi rút nguồn N1. Chờ GW báo Offline (banner đỏ trên Dashboard). Cắm lại N1, gõ `bat lai N1`. Lặp ≥3 lần. Làm thêm lỗi liên kết: che N3 bằng hộp kim loại hoặc đưa ra xa. | `analyze.py t6 T6_A` | `detect_s` (offline − mốc lỗi), `data_gap_s`, `recover_s` (report đầu tiên − mốc khôi phục), parent trước/sau, có reboot không; video |
| **T7** Năng lượng | Đo dòng ở đầu nguồn của bo (USB không nối PC, hoặc nguồn lab/pin qua shunt + dao động ký/máy đo dòng có lấy mẫu). So hai chu kỳ: profile n3 thường (RX luôn bật) và biến thể `--sleepy`, mỗi loại với 10 s và 60 s. Đo dòng sleep, dòng mỗi lần poll, dòng active (đọc SHT40) và đỉnh TX cùng thời lượng của chúng. Router đo dòng trung bình liên tục. | `analyze.py energy --period 10 60 --idle-ma 0.15 --report active=22@40 --report tx=75@25 --report rx=70@150 --poll poll=70@8 --poll-s 3 --battery-mah 2000` (thay số đo thật) | Bảng dòng theo trạng thái, duty cycle, I trung bình, tuổi thọ; log ENERGY (thời gian ngủ thực tế) |
| **T8** Tích hợp đầu-cuối | GW + ≥3 node, trong đó ≥1 đường 2-hop. Trên Dashboard: nhiệt độ theo node, đồ thị lịch sử, đặt ngưỡng thấp hơn nhiệt độ phòng để thấy cảnh báo, rút một node để thấy cảnh báo Offline, xuất CSV và Excel. | Nút xuất trên Dashboard, hoặc `analyze.py export T8 --xlsx T8.xlsx` | Video, file CSV/Excel |

Biến thể build cho T4/T7 có trong [tổng hợp firmware](README.md#biến-thể-cho-thí-nghiệm). Với T3, nếu N3 vẫn chọn GW làm parent: đưa N3 xa GW hơn hoặc thêm vật cản, `erase-flash` N3 rồi nạp lại để nó join lại khi đã ở vị trí mới, kiểm tra cột route trên Dashboard trước khi bắt đầu đo. Với T6 trong cây, node con có thể ở Offline đến khi relay trở lại; nếu stack tự chọn parent khác thì đó là kết quả mesh tự phục hồi và cột `parent_after` cho thấy điều đó.

### Công thức và cách đọc số liệu

1. **PDR (%) = 100 × rx_unique / tx_window.** `tx_window` là số report nguồn đã phát trong cửa sổ, đếm theo seq_num từ report đầu đến report cuối nhận được, tách theo boot. Firmware chỉ tăng seq_num khi report thực sự được đưa vào hàng gửi (report bị bỏ do đang chờ ACK được ghi `SKIP` và không tăng seq_num), nên khoảng seq chính là số report nguồn. Packet loss = 100 − PDR. Report sensor_error vẫn tính là nhận được.
2. **RTT** do node đo trên đồng hồ của nó: từ lần phát cuối của report đến khi nhận ACK của GW. Giá trị được gửi kèm report kế tiếp (`rtt_ms`). Đây là RTT ứng dụng qua toàn tuyến, không phải độ trễ một chiều. Không chia đôi.
3. **retx** là số lần gửi lại, **ack_fail** là số report bỏ cuộc sau tất cả lượt gửi lại, đều tính trong cửa sổ. Một report có ack_fail vẫn có thể đã tới GW (mất ACK), nên PDR và ack_fail khác nhau.
4. **RSSI/LQI:** `gw_rssi`, `gw_lqi` đo tại GW cho chặng cuối (với N3 qua N1, đó là link N1→GW). `parent_rssi`, `parent_lqi` do node tự đọc cho link tới next hop của nó (N3→N1).
5. **Phục hồi (T6):** `detect_s` = lúc GW báo Offline − mốc lỗi; phụ thuộc timeout (35 s hoặc 3 × chu kỳ + 5 s). `recover_s` = report đầu tiên sau lỗi − mốc khôi phục (hoặc mốc lỗi nếu không có).
6. **Năng lượng (T7):** I_tb = Σ(I_trạng thái × t_trạng thái) / chu kỳ; tuổi thọ ≈ dung lượng khả dụng / I_tb (mặc định khả dụng 80 %). Nêu rõ giả thiết: phần LED/LDO/USB của bo, điện áp, nhiệt độ, tự xả pin.

## Xử lý lỗi thường gặp

- **Sai IDF hoặc build nhầm role:** mở lại ESP-IDF Terminal và xác nhận version. Dùng helper cho cả build lẫn flash. Kiểm build/<profile>/sdkconfig, không dùng chung sdkconfig giữa các bo.
- **ldgen lỗi WinError 87 với objdump rỗng:** khi đã có cache GW, cấu hình lại bằng đúng objdump của terminal IDF:

  ```powershell
  $wsnObjdump = (Get-Command riscv32-esp-elf-objdump.exe).Source.Replace('\', '/')
  python "$env:IDF_PATH/tools/idf.py" -B build/gw -D "CMAKE_OBJDUMP=$wsnObjdump" reconfigure build
  ```

- **COM bận hoặc nạp không được:** xác nhận cổng, cáp data, console native USB/UART0 và đóng chương trình đang giữ cổng. Thao tác BOOT/RESET theo hướng dẫn của bo nếu cần.
- **Sensor lỗi:** kiểm 3V3/GND, pull-up, GPIO, mã linh kiện/địa chỉ và dây. Xem status=sensor_error cùng log I²C/CRC.
- **Node không join:** kiểm cửa sổ join, Extended PAN/kênh, và mạng đã lưu. Nếu cần đổi mạng hoặc role, backup log rồi commissioning sạch có chủ đích. Ví dụ `python tools/build.py n3 erase-flash --port COM8` xóa toàn bộ flash, gồm mạng và boot counter. Nạp lại đúng profile. Không cần khởi động lại GW: sau khi node bị đánh Offline (35 s), GW chấp nhận boot counter mới; nhấn BOOT trên GW nếu cửa sổ join đã đóng.
- **GW báo Online nhưng không thấy report trên PC:** kiểm port, schema mặc định firmware-v1, raw log, cảnh báo queue, Run ID và bộ lọc Dashboard. Khi kiểm đường 2-hop, dựa vào log parent/route hoặc capture thay vì chỉ nhìn trạng thái Online.
