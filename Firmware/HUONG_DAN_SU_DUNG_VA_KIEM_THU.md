# Hướng dẫn sử dụng và kiểm thử firmware WSN

Quy trình chính dùng Windows PowerShell và ESP-IDF 5.4.5. Các cấu hình mặc định, vai trò từng profile và định dạng bản tin được mô tả trong [tổng hợp firmware](README.md).

## Chuẩn bị bo và môi trường

1. Dán nhãn năm bo GW, N1–N4. Chỉ N1–N4 cần SHT40. Nối 3V3, GND chung, SDA GPIO6 và SCL GPIO7 theo pinout thực của module. Dùng pull-up ngoài lên 3,3 V trên cả SDA/SCL. Xem [checklist PCB](../Hardware/README.md).
2. Xác nhận mã cảm biến. AD1B dùng `0x44`, BD1B dùng `0x45`, CD1B dùng `0x46`. Chỉnh `WSN_SHT40_I2C_ADDRESS` trong menuconfig khi cần.
3. Dùng bộ ESP-IDF **5.4.5** cho target ESP32-C6. Với VS Code, chọn đúng bộ IDF rồi mở **ESP-IDF: Open ESP-IDF Terminal** và chạy `idf.py --version`. Component Manager lấy Zigbee/ZBOSS theo manifest và lock có sẵn.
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

Chọn run `RF_001` và bấm **Làm mới dữ liệu** trong lúc thử. Dùng Run ID mới cho mỗi lần đo. Dữ liệu lưu vào `wsn.db` và `logs/<run-id>.jsonl`. Giữ timeout PC phù hợp với Offline timeout firmware, mặc định 35 s. Để thử giao diện trước khi nối bo, dùng [demo mô phỏng](../README.md#chạy-demo-dashboard).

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

## Kiểm thử trên bo

| Nhóm | Cách chạy và tiêu chí |
|---|---|
| T0 — Chuẩn bị | Năm profile build được, đúng ID/role/flash và có log COM. Host test và test PC đạt. |
| T1–T2 — SHT40 và 1-hop | Dùng GW + một node, so nhiệt độ với thiết bị tham chiếu, ghi điều kiện đo. Đối chiếu TX/ACK và record tại GW. |
| T3–T4 — Lỗi sensor, Offline, reboot | Ngắt cảm biến có kiểm soát để xem sensor_error/null trong khi GW vẫn nhận report. Tắt node và kiểm Offline sau timeout. Bật lại để kiểm boot mới, Online và dữ liệu phục hồi. Thử reboot GW rồi xác minh node tiếp tục gửi và nhận ACK. |
| T5–T6 — Đủ node và 2-hop | Kiểm đủ N1–N4. Chạy riêng từng nhánh N3→N1→GW và N4→N2→GW. Dùng bố trí/vật cản để tránh ED chọn GW, ghi parent, next hop và capture nếu có. Xác minh cả chặng Router→GW. |
| T7–T9 — Tải, khoảng cách, phục hồi | Đo trong điều kiện và cửa sổ giống nhau. Tắt Router parent, quan sát thời điểm mất và nhận lại report, parent mới và ACK. Muốn tuyên bố Mesh dự phòng, xác minh liên kết thay thế và đường đi thực tế. |
| T10–T11 — PC và chạy bền | Kiểm report/status/null từ Serial tới DB, Dashboard và CSV. Chạy bền với 4 node, để ý queue đầy, phân biệt mất trên radio với mất trên đường Serial. Đọc log WSN_STACK dưới tải và lúc rejoin. |
| T12–T13 — Năng lượng và bàn giao | Đo V, dòng đỉnh và dòng trung bình của Router/ED qua nhiều chu kỳ gửi. Lưu cấu hình, log thô, CSV, minh chứng topology và kết quả theo Run ID. |

### Đo PDR, RTT và năng lượng

1. Bắt đầu ghi log ở nguồn và GW trước cửa sổ đo. Chọn tập khóa **node_id, boot_id, seq_num** từ TX log sau khi mạng ổn định. Tiếp tục ghi ít nhất 10 s sau TX cuối để chờ gói đang xử lý. Ghi lại mọi lần reset và điều kiện bố trí.
2. **PDR ứng dụng (%) = 100 × số khóa TX nhận duy nhất tại GW / số lần thử gửi report trong TX log**. Packet loss (%) = 100 − PDR. Lần gửi lại (RETRY) không tăng mẫu số; ghi riêng số lần gửi lại để báo cáo. Một report lỗi cảm biến vẫn tính là nhận hợp lệ. Ghi số mảnh, chiều dài report và chu kỳ. RX từ file PC có thể thiếu nếu queue Serial đầy. Tỷ lệ theo khoảng sequence trên Dashboard chỉ dùng để quan sát.
3. **RTT** lấy từ ACK tại nguồn, ghi số ACK timeout cùng kết quả. Đối chiếu dữ liệu tại GW để phân biệt ACK mất và report mất. **RSSI/LQI** lấy từ LINK, ghi rõ thiết bị đo và peer. Xác minh tuyến bằng bằng chứng trong cùng cửa sổ đo.
4. **Phục hồi** đo từ lúc ngắt Router đến report và ACK hợp lệ trở lại, kèm log parent mới. Ghi báo cáo riêng nếu chỉ Router tự đổi route hoặc nếu ED phải rejoin.
5. **Năng lượng** đo ở đầu cấp nguồn của bo, thống nhất cách tính phần USB/LED/LDO. Với điện áp ổn định, công suất trung bình bằng V × I trung bình. Ước lượng giờ chạy theo dung lượng pin sử dụng được chia dòng trung bình đo thực tế.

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
