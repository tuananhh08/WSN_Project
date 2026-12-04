# Hướng dẫn sử dụng và kiểm thử WSN Zigbee cho người mới bắt đầu

> Môi trường chính: **Windows 10/11 + Visual Studio Code + ESP-IDF 5.4.5**. Đi từ máy tính chưa có môi trường đến mạng 5 bo, kiểm chứng đa chặng, tích hợp hiển thị và thu số liệu báo cáo.
>
> Tài liệu được đối chiếu với [README.md](../README.md), [Firmware_Summary.md](Firmware_Summary.md), cấu hình và mã nguồn hiện có ngày **04/12/2026**. Các ví dụ nhiệt độ, địa chỉ và số đo bên dưới chỉ dùng minh họa.

## Mục lục

1. [Đích đến và những điều cần hiểu trước](#1-đích-đến-và-những-điều-cần-hiểu-trước)
2. [Chuẩn bị phần cứng và nối dây](#2-chuẩn-bị-phần-cứng-và-nối-dây)
3. [Cài ESP-IDF và VS Code](#3-cài-esp-idf-và-vs-code)
4. [Cấu hình từng bo](#4-cấu-hình-từng-bo)
5. [Build, nạp code và cho các node vào mạng](#5-build-nạp-code-và-cho-các-node-vào-mạng)
6. [Xem dữ liệu và lưu bằng chứng](#6-xem-dữ-liệu-và-lưu-bằng-chứng)
7. [Tích hợp phần mềm máy tính và Dashboard](#7-tích-hợp-phần-mềm-máy-tính-và-dashboard)
8. [Project test plan: từng bước đến nghiệm thu](#8-project-test-plan-từng-bước-đến-nghiệm-thu)
9. [Tính PDR, packet loss, RTT và các chỉ số khác](#9-tính-pdr-packet-loss-rtt-và-các-chỉ-số-khác)
10. [Commissioning lại và vận hành hằng ngày](#10-commissioning-lại-và-vận-hành-hằng-ngày)
11. [Xử lý lỗi thường gặp](#11-xử-lý-lỗi-thường-gặp)
12. [Checklist bàn giao và kịch bản demo cuối](#12-checklist-bàn-giao-và-kịch-bản-demo-cuối)
13. [Tài liệu tham chiếu](#13-tài-liệu-tham-chiếu)

## 1. Đích đến và những điều cần hiểu trước

### 1.1. Sản phẩm cuối cùng

Bạn cần xây dựng được hệ thống:

```text
N3 (End Device + SHT40) -> N1 (Router + SHT40) --+
                                              +-> GW -> USB Serial -> PC/Dashboard
N4 (End Device + SHT40) -> N2 (Router + SHT40) --+
```

Mục tiêu nghiệm thu:

- Bốn node N1–N4 đo nhiệt độ và gửi đúng ID về GW.
- N1/N2 có kết quả truyền trực tiếp 1-hop; N3/N4 có bằng chứng truyền 2-hop qua Router tương ứng.
- PC hiển thị được nhiệt độ, lỗi cảm biến, Online/Offline và lưu dữ liệu.
- Có số liệu PDR/packet loss, RTT, chất lượng liên kết, phục hồi và dòng tiêu thụ.
- Nếu kết luận mạng có Mesh dự phòng, có thêm bằng chứng đường thay thế hoạt động khi đường cũ mất.

### 1.2. Từ vựng cần biết

- **Build:** biên dịch mã C thành firmware chạy trên ESP32-C6.
- **Flash/nạp code:** ghi firmware từ máy tính vào flash của bo.
- **Monitor:** đọc log do bo xuất qua Serial để kiểm tra hoạt động.
- **Profile:** bộ cấu hình dành cho một bo, ví dụ `gw`, `n1` hoặc `n3`.
- **Commissioning/join:** tạo mạng và cho thiết bị tham gia mạng.
- **Parent:** thiết bị cha mà End Device kết nối vào. Zigbee tự lựa chọn parent theo trạng thái mạng và liên kết RF.
- **1-hop/2-hop:** một/hai chặng vô tuyến từ nguồn tới GW.
- **Reboot/reset:** khởi động lại; thông tin mạng đã lưu thường được giữ.
- **Erase-flash:** xóa flash, bao gồm thông tin mạng và boot counter; khác với reboot.

### 1.3. Hiện trạng của phiên bản firmware này

- Cùng một mã nguồn cho cả 5 bo, nhưng phải build và nạp đúng profile cho từng bo.
- GW: `gw`, ID 0, Coordinator, thư viện Zigbee **ZCZR**.
- N1/N2: `n1`/`n2`, ID 1/2, Router + SHT40, thư viện **ZCZR**.
- N3/N4: `n3`/`n4`, ID 3/4, End Device + SHT40, thư viện **ZED**.
- End Device hiện **luôn thức**. Tiết kiệm điện bằng Sleepy End Device là công việc phát triển tiếp theo.
- `hop_count`, `rssi`, `lqi` trong bản tin data Serial hiện bằng `null`. Chất lượng liên kết được xem qua log `LINK`; tuyến được đối chiếu qua parent/route và sniffer khi cần.
- Bật N1 trước N3 không bảo đảm N3 chọn N1. Cần kiểm chứng parent thực tế.
- Tài liệu firmware ghi nhận đã build/host test trên môi trường trước đây, nhưng chưa xác nhận vận hành trên bo thật. Bạn phải thực hiện các phép thử phần cứng trong tài liệu này.

**Lộ trình nên theo:** cài môi trường → nối dây → GW + N1 → cảm biến và lỗi → 5 bo → 1-hop/2-hop → phục hồi → Dashboard → đánh giá định lượng → bàn giao. Chỉ chuyển mốc khi đã lưu bằng chứng mốc trước.

## 2. Chuẩn bị phần cứng và nối dây

### 2.1. Danh sách chuẩn bị

- 5 bo phát triển hoặc PCB ESP32-C6 dùng module **ESP32-C6-WROOM-1-N8**, flash 8 MB.
- 4 SHT40/breakout, dây ngắn và điện trở pull-up nếu breakout chưa có.
- Cáp USB truyền được dữ liệu; hub có nguồn phù hợp nếu kết nối nhiều bo.
- Nguồn ổn định cho GW và Router, máy tính Windows có cổng USB.
- Thiết bị đo dòng cho giai đoạn đánh giá năng lượng.
- Tùy mục tiêu chứng minh: sniffer IEEE 802.15.4/Zigbee cùng phần mềm giải mã phù hợp.

Tên module chưa xác định được pinout, USB bridge, nút BOOT/RESET và mạch nguồn của bo. Xem đúng sơ đồ bo bạn đang cầm trước khi đấu dây.

### 2.2. Dán nhãn và nối SHT40

1. Dán nhãn vật lý **GW, N1, N2, N3, N4** lên từng bo.
2. Ngắt nguồn khi đấu dây.
3. Với mỗi bo N1–N4, nối:

   ```text
   SHT40 VCC/VDD -> ESP32-C6 3V3
   SHT40 GND     -> ESP32-C6 GND
   SHT40 SDA     -> GPIO6
   SHT40 SCL     -> GPIO7
   ```

4. GW không cần cảm biến.
5. Kiểm tra SDA/SCL có pull-up lên 3,3 V. Nếu chưa có, giá trị khởi đầu thường dùng trong tài liệu firmware là 4,7 kΩ; điều chỉnh theo thiết kế bus thực tế.
6. Nếu GPIO6/7 không phù hợp bo đang dùng, chọn chân khác theo pinout và đổi cấu hình ở mục 4.
7. Giữ GPIO12/13 cho USB native khi sử dụng USB Serial/JTAG. Kiểm tra xung đột chân strap/JTAG/ngoại vi.
8. Cấp nguồn và kiểm tra không có đấu ngược/chập trước khi nạp.

Firmware dùng I²C 100 kHz, địa chỉ SHT40 **0x44**, kiểm tra CRC. Không phải cấu hình địa chỉ I²C bằng địa chỉ Zigbee.

### 2.3. Xác định USB native hay USB–UART

- Mặc định project xuất log bằng **USB Serial/JTAG tích hợp** ESP32-C6.
- Nếu bo có hai đầu USB, đọc sơ đồ/nhãn để tìm đầu USB native. Nạp qua USB–UART có thể thành công nhưng không thấy log vì log đang đi qua đầu USB còn lại.
- Nếu bo chỉ có USB–UART bridge, cần đổi console sang **UART0**, baud **115200**, cho profile của bo đó trước khi build.
- Nếu Windows không thấy thiết bị, kiểm tra cáp trước, rồi nhận diện chip USB bridge và cài driver từ nhà sản xuất tương ứng khi cần.

**Điều kiện hoàn thành:** có 5 bo được gắn nhãn, 4 cảm biến nối đúng, và biết loại kết nối Serial của từng bo.

## 3. Cài ESP-IDF và VS Code

### 3.1. Cài đúng bộ công cụ

Môi trường triển khai thống nhất theo máy bạn đang dùng:

```text
ESP-IDF                  5.4.5
Target                   esp32c6
espressif/esp-zigbee-lib  1.6.8
espressif/esp-zboss-lib   1.6.4
Flash                    8 MB
```

Hai thư viện Zigbee đã khóa trong `Firmware/main/idf_component.yml`; giữ cả `Firmware/dependencies.lock`. Không tự nâng SDK Zigbee sang 2.x hoặc IDF sang 6.x trong lần thiết lập này.

Nếu đã cài ESP-IDF 5.4.5, giữ nguyên bộ đó và chuyển sang mục 3.2 để chọn đúng môi trường; không cần cài thêm 5.5.1. Nếu máy mới chưa cài, thực hiện các bước sau.

1. Cài [Visual Studio Code](https://code.visualstudio.com/).
2. Mở Extensions bằng **Ctrl+Shift+X**, cài extension **ESP-IDF** của **Espressif Systems**.
3. Theo [trang phát hành ESP-IDF 5.4.5 chính thức](https://github.com/espressif/esp-idf/releases/tag/v5.4.5), dùng bộ cài chính thức, chọn **v5.4.5** cùng công cụ cho ESP32-C6. Bộ cài chuẩn bị Python, Git và toolchain cần thiết.
4. Dùng đường dẫn công cụ ngắn, không dấu, không khoảng trắng, ví dụ `C:\Espressif`.
5. Sau khi cài, mở **ESP-IDF PowerShell** hoặc **ESP-IDF Command Prompt** và xác nhận:

   ```powershell
   idf.py --version
   python --version
   ```

   Kết quả IDF cần là **5.4.5**. Không tiếp tục nếu đang dùng nhầm phiên bản.

### 3.2. Mở đúng project trong VS Code

1. Chọn **File → Open Folder**, mở:

   ```text
   D:\Downloads\WSN_Project-main\Firmware
   ```

   Nếu lưu project ở nơi khác, thay đường dẫn tương ứng.

2. Nhấn **Ctrl+Shift+P**, chạy **ESP-IDF: Select Current ESP-IDF Version**, chọn bộ **5.4.5** đã cài.
3. Extension mới có lệnh **ESP-IDF: Open ESP-IDF Installation Manager** để cài thêm bộ IDF nếu cần; vẫn chọn 5.4.5. Extension cũ có thể dùng giao diện **Configure ESP-IDF Extension** để trỏ tới bộ đã cài.
4. Chạy **ESP-IDF: Doctor Command** nếu extension không nhận môi trường.

Tên lệnh và cách chọn bộ IDF được mô tả trong [tài liệu extension Espressif](https://docs.espressif.com/projects/vscode-esp-idf-extension/en/latest/installation.html); giao diện có thể thay đổi theo phiên bản extension.

### 3.3. Mở terminal có môi trường ESP-IDF

1. Trong Command Palette, chạy **ESP-IDF: Open ESP-IDF Terminal**. Terminal này nạp môi trường framework, tools và Python của IDF theo [tài liệu ESP-IDF Terminal](https://docs.espressif.com/projects/vscode-esp-idf-extension/en/latest/additionalfeatures/esp-terminal.html).
2. Các ví dụ dưới dùng **PowerShell**. Nếu terminal mở dạng Command Prompt, dùng ESP-IDF PowerShell từ Start Menu hoặc cấu hình shell PowerShell rồi mở lại ESP-IDF Terminal.
3. Chạy:

   ```powershell
   Set-Location "D:\Downloads\WSN_Project-main\Firmware"
   idf.py --version
   python -c "import sys; print(sys.executable)"
   Get-Location
   python tools/build.py gw build --dry-run
   ```

4. Kiểm tra dry-run có `IDF_TARGET=esp32c6`, thư mục `build/gw`, `build/gw/sdkconfig` và `config/gw.defaults`.

Mỗi terminal mới dùng để build phải kích hoạt IDF. Terminal PowerShell thông thường có thể không tìm thấy `idf.py` hoặc đang dùng Python khác.

### 3.4. Quy ước chạy lệnh của hướng dẫn

- Trừ khi ghi rõ thư mục khác, chạy lệnh tại **`Firmware`**.
- Dùng `python tools/build.py <profile> ...` để cấu hình/build/flash/monitor. Helper tự chọn target ESP32-C6 và tách cấu hình từng bo.
- Trong lần làm quen, thực hiện các thao tác này ở terminal; các nút Build/Flash/Menuconfig mặc định của extension chưa chắc trỏ đúng profile.
- Không cần chạy thêm `idf.py set-target esp32c6` ở thư mục build mặc định. Helper đã truyền target cho từng profile.
- Mọi `COM5`, `COM6`… bên dưới là ví dụ; thay bằng cổng đã xác nhận trên máy bạn.

**Điều kiện hoàn thành môi trường:** IDF đúng 5.4.5, terminal đang ở `Firmware`, helper dry-run chọn đúng profile. Trước khi chạy `menuconfig` hoặc build thật, thực hiện mục 3.5 để xử lý ràng buộc phiên bản của project.

### 3.5. Chuẩn bị manifest và dependency cho ESP-IDF 5.4.5

**ESP-IDF 5.4.5 có thể dùng để thực hiện dự án này.** Hai thư viện [Zigbee 1.6.8](https://components.espressif.com/components/espressif/esp-zigbee-lib/versions/1.6.8/dependencies?language=en) và [ZBOSS 1.6.4](https://components.espressif.com/components/espressif/esp-zboss-lib/versions/1.6.4/dependencies?language=en) công bố yêu cầu IDF `>=5.0`. Khi đã build và kiểm thử đạt, tiếp tục dùng 5.4.5 bình thường; không phải nâng IDF chỉ vì hướng dẫn cũ dùng 5.5.1.

Cần xử lý ràng buộc do project đang đặt trước khi build. Hiện `main/idf_component.yml` có:

```yaml
idf: ">=5.5.1,<5.6.0"
```

Ràng buộc này loại ESP-IDF 5.4.5, nên `menuconfig`/build có thể dừng ngay ở bước giải dependency. `dependencies.lock` hiện cũng ghi môi trường đã resolve là 5.5.1. Đổi version trong VS Code không tự thay hai điều này.

Để dùng bộ 5.4.5 bạn đã cài, làm lần lượt tại `Firmware`:

1. Sao lưu manifest và lock trước khi thay đổi:

   ```powershell
   Copy-Item main/idf_component.yml main/idf_component.yml.before-idf545
   Copy-Item dependencies.lock dependencies.lock.before-idf545
   ```

   Nếu đã có backup, giữ nó và chọn tên khác thay vì ghi đè.

2. Mở `main/idf_component.yml`, chỉ mở rộng điều kiện IDF để nhận 5.4.5; giữ nguyên hai phiên bản Zigbee:

   ```yaml
   dependencies:
     espressif/esp-zigbee-lib: "1.6.8"
     espressif/esp-zboss-lib: "1.6.4"
     idf: ">=5.4.5,<5.6.0"
   ```

   Đây là bước cho phép Component Manager resolve/build bằng 5.4.5; điều kiện version được đáp ứng chưa thay thế kiểm chứng build và hoạt động trên bo của bản firmware cụ thể. [Release notes Espressif](https://github.com/espressif/esp-zigbee-sdk/blob/release/v1.0/RELEASE_NOTES.md) ghi Zigbee SDK 1.6.8 dựa trên IDF 5.5.1; vẫn cần kiểm tra trên 5.4.5.

3. Nếu trước đây đã build bằng IDF khác, đổi tên từng thư mục `build/gw`, `build/n1`… thành backup theo mục 4.4 trước khi tạo lại. Việc này chỉ đổi dữ liệu build trên PC, không erase bo.
4. Mở ESP-IDF Terminal 5.4.5, chạy `python tools/build.py gw build`. Component Manager cần resolve lại theo manifest và IDF hiện dùng. **Không sửa tay** version/hash trong `dependencies.lock`. Nếu công cụ vẫn báo lock cũ không hợp lệ sau khi manifest đã đúng, giữ backup rồi đổi tên lock hiện tại để resolve mới:

   ```powershell
   Rename-Item -LiteralPath dependencies.lock -NewName dependencies.lock.idf551.saved
   python tools/build.py gw build
   ```

   Chỉ đổi tên khi file tồn tại và tên backup chưa dùng. Đọc lỗi thực tế trước khi thao tác; lỗi Internet không được xử lý bằng cách thay version thư viện.

5. Khi GW build đạt, cấu hình/build thêm N1–N4 theo mục 4–5. Kiểm tra lock mới ghi IDF 5.4.5, Zigbee 1.6.8, ZBOSS 1.6.4, target esp32c6.
6. Nếu gặp lỗi compile/link hoặc dependency không hỗ trợ, lưu nguyên log đầu tiên và đánh dấu **BLOCKED tương thích 5.4.5**. Không tự hạ/nâng thư viện Zigbee hoặc bỏ kiểm tra cấu hình để ép build. Khi đã sửa nguyên nhân, chạy lại đủ 5 profile và các test liên quan.
7. Chỉ sau khi cả 5 profile build thành công mới chuyển sang nạp bo và kiểm thử RF. Kết quả build trước đây trên 5.5.1 không thay cho kết quả 5.4.5 trên Windows.

**Phạm vi cập nhật tài liệu:** hướng dẫn này đã đổi môi trường đích sang Windows + ESP-IDF 5.4.5; các thay đổi manifest/lock ở trên là thao tác cần thực hiện khi chuyển project. Tài liệu không tự sửa các file đó và chưa xác nhận build/nạp với 5.4.5.

## 4. Cấu hình từng bo

### 4.1. Hiểu nơi lưu cấu hình

```text
sdkconfig.defaults          -> mặc định dùng chung
config/gw.defaults          -> mặc định riêng của GW
config/n1.defaults          -> mặc định riêng của N1, tương tự N2–N4
build/gw/sdkconfig          -> cấu hình thực tế đã lưu của GW
build/n1/sdkconfig          -> cấu hình thực tế đã lưu của N1
```

`*.defaults` chỉ khởi tạo những lựa chọn chưa có. Khi `build/<profile>/sdkconfig` đã tồn tại, sửa defaults không tự ghi đè cấu hình cũ. Đổi một cấu hình chung phải kiểm tra trên tất cả profile liên quan.

### 4.2. Kiểm tra GW

Chạy:

```powershell
python tools/build.py gw menuconfig
```

Trong menu **WSN Zigbee Configuration**, kiểm tra:

- Device role: **Coordinator / Gateway**.
- Node ID: **0**.
- Zigbee channel: **13** cho lần chạy baseline.
- PAN ID used for NEW network formation: **0x1234**.
- Extended PAN ID upper/lower: **0x57534e54** và **0x454d5001**.
- Join window on coordinator boot: **180 giây**.
- Offline timeout: **35000 ms**.

Trong **Component config → Zigbee**, dùng **Coordinator or Router / ZCZR**. Flash phải là **8 MB**, partition dùng `partitions.csv` của project.

Nếu bo chỉ có USB–UART, đổi **Component config → ESP System Settings → Channel for console output → UART0**, baud **115200**. Tên lựa chọn cụ thể có thể khác nhẹ.

Dùng phím mũi tên/Enter để chọn, **S** để lưu cấu hình và **Q** để thoát; xác nhận tên file cấu hình vẫn thuộc `build/gw/sdkconfig`.

### 4.3. Kiểm tra N1–N4

Chạy từng lệnh, lưu và thoát menu trước khi chạy lệnh kế tiếp:

```powershell
python tools/build.py n1 menuconfig
python tools/build.py n2 menuconfig
python tools/build.py n3 menuconfig
python tools/build.py n4 menuconfig
```

Kiểm tra trên từng profile:

- `n1`: Router, Node ID **1**, Zigbee **ZCZR**.
- `n2`: Router, Node ID **2**, Zigbee **ZCZR**.
- `n3`: End Device, Node ID **3**, Zigbee **ZED**.
- `n4`: End Device, Node ID **4**, Zigbee **ZED**.
- Cùng channel **13** và Extended PAN ID với GW.
- Sample period **5000 ms**, report period **10000 ms**.
- SDA **GPIO6**, SCL **GPIO7**, hoặc cặp GPIO thực tế đã đấu.
- Console đúng loại USB của từng bo.

Giữ `sample interval ≤ report interval`, `offline timeout > report interval`, và SDA khác SCL. Với test tải thay đổi chu kỳ, phải kiểm tra lại các ràng buộc này.

### 4.4. Kiểm tra cấu hình sau khi lưu

Ví dụ N3:

```powershell
Select-String -Path build/n3/sdkconfig -Pattern 'CONFIG_IDF_TARGET=|CONFIG_DEVICE_ROLE_|CONFIG_WSN_NODE_ID=|CONFIG_ZB_ZED=|CONFIG_ZB_ZCZR=|CONFIG_WSN_ZIGBEE_CHANNEL=|CONFIG_WSN_I2C_|CONFIG_ESP_CONSOLE_|CONFIG_ESPTOOLPY_FLASHSIZE='
```

Bạn cần thấy target `esp32c6`, End Device, ID 3, `CONFIG_ZB_ZED=y`, chân và console đúng; `ZCZR` không được bật cho ED. Làm tương tự trên các profile còn lại.

Nếu cần khởi tạo lại cấu hình N3 từ defaults, đóng các build đang chạy, đổi tên thư mục bằng Explorer hoặc PowerShell rồi cấu hình lại:

```powershell
Rename-Item -LiteralPath build/n3 -NewName ("n3_backup_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
python tools/build.py n3 menuconfig
```

Thao tác này giữ bản backup trên PC, không xóa flash trên bo.

**Điều kiện hoàn thành:** 5 profile có đúng role/ID, chung tham số mạng, đúng chân I²C và console.

## 5. Build, nạp code và cho các node vào mạng

### 5.1. Build lần lượt 5 profile

Trong ESP-IDF Terminal:

```powershell
python tools/build.py gw build
python tools/build.py n1 build
python tools/build.py n2 build
python tools/build.py n3 build
python tools/build.py n4 build
```

Chạy từng lệnh và chỉ tiếp tục nếu lệnh trước thành công. Build đầu cần Internet để Component Manager tải dependency. Giữ nguyên manifest/lock khi gặp lỗi tải; xử lý mạng/proxy trước.

Kết quả nằm riêng tại `build/gw`, `build/n1`… Mỗi thư mục có firmware `wsn_zigbee_temp_monitor.bin`, bootloader, partition table, ELF và sdkconfig. Dùng helper để nạp đủ các phần với đúng offset; không kéo thả riêng file `.bin` ở offset tùy ý.

Muốn xem dung lượng, ví dụ:

```powershell
python tools/build.py n1 size
```

### 5.2. Lập danh sách cổng COM

1. Mở **Device Manager → Ports (COM & LPT)**.
2. Cắm từng bo một, xem cổng mới xuất hiện và ghi lại cùng nhãn bo.
3. Có thể liệt kê bằng:

   ```powershell
   python -m serial.tools.list_ports -v
   ```

4. Ghi mapping, ví dụ GW=COM5, N1=COM6, N2=COM7, N3=COM8, N4=COM9. Cắm lại có thể làm thay đổi cổng; kiểm tra trước mỗi phiên.

**Một cổng chỉ có một chương trình đọc:** không mở đồng thời IDF Monitor, `serial_capture.py` và `gateway.py` trên cùng cổng.

### 5.3. Nạp GW trước

Chỉ cấp nguồn GW và N1 cho lần đầu, giữ các bo khác tắt. Nạp GW:

```powershell
python tools/build.py gw flash monitor --port COM5
```

Kỳ vọng trong log:

```text
role=0 node=0 channel=13; JSON protocol v1
Network ready: addr=0x0000 PAN=... channel=13
Permit join: 180 seconds
```

GW có thể tạo mạng mới hoặc khôi phục mạng đã lưu. Khởi động ban đầu cũng có các record trạng thái Offline cho ID 1–4, đây là hành vi bình thường.

`monitor` giữ terminal cho tới khi thoát. Dùng **Ctrl+]** để thoát; không dùng Ctrl+C như cách thoát mặc định của IDF Monitor.

Nếu không vào download mode, kiểm tra hướng dẫn bo. Với bo có BOOT/RESET, quy trình thường là giữ BOOT, nhấn/thả RESET rồi thả BOOT để thử nạp lại; sau nạp có thể cần RESET để chạy ứng dụng.

### 5.4. Nạp N1 và xác nhận chuỗi đầu tiên

Mở một **ESP-IDF Terminal mới**, chuyển về `Firmware` rồi chạy:

```powershell
python tools/build.py n1 flash monitor --port COM6
```

Kỳ vọng:

- N1 log `role=1 node=1`, join thành công và có `Network ready: addr=0x....`.
- Sau khi node sẵn sàng, thấy `TX node=1 boot=... seq=...`, khoảng mỗi 10 giây ở cấu hình mặc định.
- N1 có `ACK ... rtt_ms=...` khi nhận phản hồi khớp từ GW.
- GW có data ID 1, nhiệt độ hợp lý và `online:true`.

Nếu hết cửa sổ 180 giây trước khi N1 join, nhấn RESET của GW để mở lại. Không cần erase để mở cửa sổ join.

Giữ GW + N1 chạy ít nhất 5 phút và xử lý lỗi trước khi thêm bo khác.

### 5.5. Thêm N2, N3, N4

Nạp đúng nhãn, lần lượt:

```powershell
python tools/build.py n2 flash monitor --port COM7
python tools/build.py n3 flash monitor --port COM8
python tools/build.py n4 flash monitor --port COM9
```

Mỗi lệnh monitor chạy ở một terminal riêng hoặc thoát bằng Ctrl+] trước lệnh kế tiếp. Cấp nguồn liên tục cho bo đã nạp; mở lại join trên GW nếu cần.

Thứ tự đưa vào mạng: **GW → N1/N2 → N3/N4**. Để gần nhau ở giai đoạn kiểm tra chức năng; giai đoạn 2-hop mới bố trí xa/vật cản. Khi tất cả ở gần GW, ED có thể join trực tiếp GW.

**Điều kiện hoàn thành:** GW nhận đủ ID 1–4, mỗi bo có role đúng, chưa cần kết luận số hop.

## 6. Xem dữ liệu và lưu bằng chứng

### 6.1. Thu JSON nhanh bằng công cụ có sẵn

Đóng monitor trên cổng GW. Trong `Firmware`:

```powershell
python -m pip install pyserial
New-Item -ItemType Directory -Force -Path ../Test_Results/T1_SMOKE_R01
python tools/serial_capture.py COM5 --baud 115200 --output ../Test_Results/T1_SMOKE_R01/gateway.jsonl
```

Dừng capture bằng **Ctrl+C**. Script append vào file và lọc dòng JSON `data`/`status`; dùng run ID/thư mục mới cho lần đo mới.

Ví dụ record data rút gọn:

```json
{"type":"data","node_id":1,"boot_id":7,"seq_num":42,"timestamp":215000,"temperature":25.5,"status":"ok","online":true,"hop_count":null}
```

Ví dụ sự kiện mất kết nối:

```json
{"type":"status","node_id":1,"online":false,"received_ms":35000}
```

Cần hiểu:

- `boot_id` tăng khi nguồn khởi động lại; `seq_num` bắt đầu từ 0 trong boot đó.
- `timestamp` là uptime nguồn tính bằng ms; `received_ms` là uptime GW. Hai đồng hồ chưa đồng bộ.
- `status=sensor_error`, `temperature=null` nhưng `online=true` nghĩa mạng vẫn nhận report, cảm biến đang lỗi.
- Không chuyển `null` thành 0 °C; không đổi `hop_count:null` thành 2 vì node là ED.
- Script capture chỉ lọc theo loại record và cú pháp JSON, không thay thế bộ kiểm tra schema đầy đủ.

### 6.2. Lưu log thô cho phép đo chính thức

Capture JSON bỏ qua log stack và lỗi queue. Khi đo PDR, RTT, parent, route hoặc phục hồi, ưu tiên lưu **log thô của GW và log nguồn**:

1. Tạo thư mục riêng, ví dụ `Test_Results/T2_1HOP_R01` ở gốc project.
2. Dừng `serial_capture.py`/`gateway.py` nếu đang giữ cổng.
3. Mở monitor cho GW và từng node tham gia, ví dụ:

   ```powershell
   python tools/build.py gw monitor --port COM5
   ```

   Ở terminal khác:

   ```powershell
   python tools/build.py n1 monitor --port COM6
   ```

4. Trong mỗi monitor, nhấn **Ctrl+T**, thả tay, rồi **Ctrl+L** để bắt đầu ghi file. Theo dõi thông báo đường dẫn file. Cơ chế này được mô tả trong [IDF Monitor 5.4.5](https://docs.espressif.com/projects/esp-idf/en/v5.4.5/esp32c6/api-guides/tools/idf-monitor.html).
5. Monitor có thể reset bo khi mở: thiết lập xong tất cả monitor rồi chờ mạng ổn định khoảng 1 phút; kiểm tra lại parent/address trước khi bắt đầu cửa sổ đo.
6. Ghi thời điểm bắt đầu, sự kiện lỗi và kết thúc theo đồng hồ PC. Chụp màn hình hoặc quay video có đồng hồ chung khi đo phục hồi.
7. Giữ log nguồn có các dòng `TX`, `ACK`, `ACK_TIMEOUT`, `LINK`, `ROUTE`; giữ log GW gồm cả JSON và cảnh báo queue/Serial.
8. Kết thúc đo, tiếp tục ghi thêm ít nhất **10 giây** để các report của cửa sổ đo hoàn tất rồi Ctrl+] từng monitor.
9. Sao chép file log vào thư mục run và đổi tên rõ ràng: `gw_raw.log`, `n1_raw.log`… Không đổi tên file khi monitor còn đang ghi.

Muốn trích JSON từ `gw_raw.log` sau phép đo, chạy trong `Firmware`:

```powershell
$runDir = "../Test_Results/T2_1HOP_R01"
$records = @(foreach ($line in Get-Content "$runDir/gw_raw.log" -Encoding utf8) {
    $start = $line.IndexOf('{')
    if ($start -lt 0) { continue }
    try {
        $record = $line.Substring($start) | ConvertFrom-Json -ErrorAction Stop
        if ($record.type -in @('data', 'status')) {
            $record | ConvertTo-Json -Compress -Depth 8
        }
    } catch { continue }
})
$records | Set-Content "$runDir/gateway.jsonl" -Encoding utf8
```

Giữ nguyên log gốc để kiểm tra các dòng không trích được. Không bật thêm timestamp hoặc định dạng màu cho dữ liệu xuất nếu nó làm hỏng việc trích JSON; kiểm tra một vài record sau khi trích.

### 6.3. Hồ sơ tối thiểu của mỗi lần thử

Tạo `notes.md` trong thư mục run, ghi:

```text
Run ID: T2_1HOP_R01
Ngày giờ và múi giờ: ... (UTC+7)
Người thực hiện: ...
Phiên bản code/commit hoặc bản ZIP: ...
ESP-IDF / Zigbee / ZBOSS: 5.4.5 / 1.6.8 / 1.6.4
Node, role, cổng COM và nguồn cấp: ...
Channel / PAN / Extended PAN: ...
Chu kỳ sample/report/offline: ...
Vị trí, khoảng cách từng liên kết, tường và nhiễu Wi-Fi: ...
Short address và parent/next hop đã quan sát: ...
Thời điểm bắt đầu, gây lỗi, khôi phục, kết thúc: ...
Khóa TX/boot/seq được chọn làm tập đo: ...
File log và ảnh/video: ...
Tiêu chí đạt trước khi đo: ...
Kết quả: PASS / FAIL / BLOCKED / NOT RUN
Sai lệch, lỗi queue/Serial và việc cần làm: ...
```

Lưu thêm bản sao `build/<profile>/sdkconfig` cho các bo tham gia. Nếu chưa khởi tạo Git, ghi tên gói nguồn và ngày sao lưu để có thể tái lập.

## 7. Tích hợp phần mềm máy tính và Dashboard

### 7.1. Điểm chưa tương thích cần xử lý

**Hiện không thể chỉ chạy `Software-Test/gateway.py --port ...` rồi kỳ vọng Dashboard nhận đúng firmware này.** Đối chiếu mã hiện có:

- Firmware gửi `node_id` dạng số `1..4`, `seq_num`, `temperature`, `timestamp`, `hop_count`.
- `Software-Test/gateway.py` đang đòi `node_id` dạng chuỗi `N1..N4`, `seq`, `temp_c`, `node_uptime_ms`, `route_hops`.
- Firmware có record `type=status` và `temperature=null` khi lỗi; validator/SQLite hiện tại của phần Software chưa lưu được đầy đủ hai trường hợp này (`temp_c` đang `NOT NULL`).
- `NODE_ROLES` trong `Software-Test/dashboard.py` đang ghi vai trò khác firmware; phải sửa thành **N1/N2 Router, N3/N4 End Device**.
- Dashboard đang suy PDR từ dải sequence đã nhận và dùng ngưỡng Online `2.5 × period` (mặc định 25 giây), khác timeout GW 35 giây.
- Giao diện hiện cập nhật bằng nút làm mới; cần kiểm tra/bổ sung cập nhật định kỳ nếu nghiệm thu gần thời gian thực.

Trong khi chờ đồng bộ, dùng mục 6 để xem/lưu dữ liệu thật và tiếp tục kiểm thử mạng. Đánh dấu test Dashboard **BLOCKED**; không dùng dữ liệu demo để vượt mốc này.

### 7.2. Các bước đồng bộ trước khi test toàn hệ thống

Đây là **các thay đổi phần Software cần thực hiện**, chưa được triển khai bởi tài liệu này:

1. Thống nhất schema firmware v1 làm đầu vào. Tại lớp nhận, nếu giữ tên cột hiện tại thì ánh xạ:

   ```text
   node_id: 1       -> node_id: "N1" (tương tự 2–4)
   seq_num          -> seq
   temperature      -> temp_c
   timestamp        -> node_uptime_ms
   hop_count        -> route_hops (giữ null khi chưa đo)
   boot_id          -> boot_id (giữ giá trị để dedup)
   ```

2. Xử lý riêng `type=data` và `type=status`; lưu cả `online` và `status`. Cho phép nhiệt độ null khi `sensor_error`; thực hiện migration hoặc dùng DB mới có schema phù hợp, giữ bản sao dữ liệu cũ.
3. Lưu raw log và thời điểm PC nhận. Dedup theo `(run_id, node_id, boot_id, seq)`; gói đến trễ không được ghi đè mẫu mới hơn của cùng boot trên ô nhiệt độ hiện tại.
4. Hiển thị lỗi cảm biến riêng với mất kết nối. Theo dõi status GW và có timeout PC cho trường hợp GW/Serial mất hoàn toàn.
5. Sửa nhãn role, thống nhất offline timeout, bổ sung cập nhật giao diện định kỳ theo yêu cầu demo.
6. Thay PDR suy từ `max(seq)-min(seq)+1` bằng phép đối chiếu log TX trong mục 9, hoặc gắn rõ nhãn chỉ số ước lượng. RTT lấy từ log ACK nguồn; RSSI/LQI lấy từ liên kết thực tế. Không tạo số hop/RTT giả để lấp ô trống.
7. Test parser với: data hợp lệ, status Offline, sensor_error/null, trùng, boot mới, gói đảo thứ tự và dòng log không phải JSON. Chỉ sau đó mới chạy với cổng thật.

### 7.3. Cài và chạy phần Software

Mở **PowerShell thông thường** riêng; dùng môi trường Python tách biệt với ESP-IDF. Chạy tại thư mục `Software-Test` thực tế trong repo:

```powershell
Set-Location "D:\Downloads\WSN_Project-main\Software-Test"
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Muốn chỉ kiểm tra giao diện hiện có bằng dữ liệu giả lập:

```powershell
.\.venv\Scripts\python.exe gateway.py --demo --run-id DEMO_UI_001
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

Mở URL do Streamlit in ra, thường là `http://localhost:8501`. Demo không chứng minh đường Zigbee, khả năng phục hồi hoặc hiệu năng thực tế; topology trong demo hiện cũng khác phân vai firmware.

**Sau khi hoàn tất mục 7.2**, dừng chương trình đang giữ cổng GW rồi chạy receiver thật:

```powershell
.\.venv\Scripts\python.exe gateway.py --port COM5 --baud 115200 --run-id T10_SYSTEM_R01
```

Ở terminal khác, cùng thư mục:

```powershell
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

Chọn đúng run ID và kiểm tra đủ 4 node. Dữ liệu nằm ở `Software-Test/wsn.db`, log ở `Software-Test/logs/`; xuất CSV trên Dashboard và giữ raw log. Mỗi lần thử dùng run ID mới; tách rõ DEMO với REAL.

## 8. Project test plan: từng bước đến nghiệm thu

### 8.1. Cách dùng kế hoạch

- **SV1:** nối dây, nguồn, cảm biến, đo năng lượng. **SV2:** môi trường, firmware, mạng và log nguồn. **SV3:** receiver, Dashboard, dữ liệu và tổng hợp số đo. Khi làm một mình, đi theo cùng thứ tự.
- Mỗi test cần đủ: điều kiện đầu vào → thao tác → kết quả mong đợi → bằng chứng → PASS/FAIL/BLOCKED/NOT RUN.
- Chạy kiểm tra chức năng trước; chỉ chạy đánh giá dài khi hệ thống đã ổn định.
- Với phép đo hiệu năng, bắt đầu từ **ít nhất 100 TX ứng dụng/node/cấu hình**; ở chu kỳ 10 giây cần khoảng 16 phút 40 giây, chưa tính warm-up và mất kết nối. Khuyến nghị lặp **3 lần** cho mỗi cấu hình chính.
- README chưa quy định ngưỡng PDR/RTT/phục hồi cố định. Các ngưỡng số dưới đây là **đề xuất của kế hoạch**, cần ghi nhận trước khi đo và không sửa ngưỡng sau khi thấy kết quả.

### T0 — Môi trường, cấu hình và kiểm thử trên PC

**Đầu vào:** đã cài IDF, chưa cần cắm bo. **Phụ trách:** SV2.

1. Xác nhận `idf.py --version` là 5.4.5 và đã xử lý manifest/lock theo mục 3.5.
2. Dry-run các profile, ví dụ `python tools/build.py n3 build --dry-run`; kiểm tra defaults và build path riêng.
3. Tại `Firmware`, chạy bộ test công cụ sẵn có:

   ```powershell
   python tests/test_tools.py
   ```

   **Lỗi đã tái hiện trên Windows khi soạn hướng dẫn:** test `test_node_profiles_and_default_action` có thể FAIL ở phép so sánh đường dẫn: helper in danh sách argument bằng `repr`, làm dấu `\` được biểu diễn thành `\\`, còn test tìm chuỗi đường dẫn chưa escape. Đây là lỗi assertion của test, chưa phải bằng chứng helper build sai. Không sửa đường dẫn project để né lỗi này.

   Khi gặp đúng lỗi trên: lưu output, đánh dấu test profile tự động **BLOCKED trên Windows**, đối chiếu dry-run **cả 5 profile** bằng tay (target, build directory, sdkconfig và defaults riêng), rồi chạy đầy đủ test trong WSL theo mục 8.2 hoặc sửa test ở một công việc riêng. Test capture Serial có thể chạy độc lập:

   ```powershell
   python tests/test_tools.py ToolTests.test_capture_split_and_invalid_records
   ```

4. Build cả 5 profile theo mục 5.1, kiểm tra role/ID trong sdkconfig sinh ra.
5. Nếu có môi trường host C, chạy thêm bộ C ở mục 8.2 trước khi sửa protocol hoặc dedup.

**Đạt phần môi trường/build:** 5 profile build thành công, đúng target/role/ID; test capture báo OK. Ghi riêng trạng thái test profile: PASS nếu chạy đạt, hoặc BLOCKED cùng kết quả đối chiếu dry-run nếu vướng lỗi Windows nêu trên; không ghi toàn bộ suite PASS khi còn assertion lỗi. **Lưu:** console test/build và sdkconfig. Build đạt chưa xác nhận RF hay I²C.

### T1 — SHT40 và chuỗi dữ liệu đầu tiên GW + N1

**Đầu vào:** GW + N1 gần nhau, nguồn ổn định; SHT40 N1 nối đúng. **Phụ trách:** SV1 + SV2.

1. Nạp GW/N1 và mở join.
2. Chờ `Network ready` trên hai bo; xem TX/ACK và data ID 1.
3. Chạy 5 phút, kiểm tra chu kỳ gửi khoảng 10 giây khi mạng ổn định.
4. Thay đổi nhẹ môi trường quanh cảm biến, tránh chạm nguồn nhiệt mạnh; quan sát nhiệt độ thay đổi hợp lý.
5. Khi lắp đủ 4 cảm biến, đặt cạnh nhau trong điều kiện ổn định 5–10 phút để so sánh. Ghi sai khác từng cảm biến; nếu muốn kết luận độ chính xác, dùng thiết bị tham chiếu có thông số phù hợp và tiêu chí được chốt trước.

**Đạt:** có dữ liệu thật, đúng ID, trạng thái `ok`, không lặp reset/lỗi đọc liên tục. **Lưu:** log nguồn/GW, ảnh nối dây và quan sát nhiệt độ.

### T2 — Truyền trực tiếp 1-hop làm baseline

**Đầu vào:** đã đạt T1. **Phụ trách:** SV2 + SV3.

1. Chạy GW + N1, tắt N2–N4; bố trí N1 trong vùng kết nối trực tiếp tốt.
2. Đối chiếu bảng neighbor/route hoặc sniffer để xác nhận đường trực tiếp. Không chỉ suy từ việc hai bo đặt gần.
3. Lưu raw log nguồn/GW theo mục 6.2, chọn ít nhất 100 TX sau warm-up; giữ capture thêm 10 giây sau TX cuối được chọn.
4. Tính PDR/PLR, RTT và ghi `LINK` quan sát tại từng phía.
5. Lặp với N2, sau đó chạy N1 + N2 cùng lúc; dùng run ID riêng cho mỗi cấu hình.

**Đạt chức năng:** nhận được dữ liệu trực tiếp đúng nguồn. **Ngưỡng baseline đề xuất:** PDR từ log PC **≥95%** trong liên kết tốt, không có lỗi queue/Serial; RTT có thống kê và tỷ lệ ACK timeout được báo cáo. Nếu có nghẽn Serial, chưa dùng kết quả để kết luận mất RF.

**Lưu:** ít nhất 100 khóa TX/node, JSON nhận, log ACK, topology và 3 lần lặp nếu đủ thời gian.

### T3 — Lỗi cảm biến và tự phục hồi cảm biến

**Đầu vào:** GW + N1 chạy ổn định. **Phụ trách:** SV1 + SV2.

1. Ghi lại data bình thường.
2. Với breakout/đồ gá cho phép ngắt kết nối an toàn, ngắt SHT40 mà vẫn giữ nguồn ESP32 và log thời điểm; không chập SDA/SCL/VCC. Nếu phải tắt cả bo để tháo dây, ghi rõ đây là test khởi động thiếu cảm biến, chưa kiểm chứng lỗi cảm biến khi đang Online.
3. Quan sát các chu kỳ lấy mẫu/gửi tiếp theo.
4. Nối lại qua đồ gá phù hợp và theo dõi quá trình driver thử khởi tạo lại. Nếu cần tắt nguồn để nối, tách riêng kết quả reboot với phục hồi nóng.

**Đạt test lỗi khi đang chạy:** N1 vẫn Online khi report tiếp tục đến, `temperature=null`, `status=sensor_error`; không phát lại nhiệt độ cũ như mẫu mới. Khi bus hoạt động lại, trở về `ok` ở các chu kỳ sau mà không phải reboot toàn mạng.

**Lưu:** log trước/lỗi/phục hồi, ghi rõ có hay không ngắt nguồn bo trong phép thử.

### T4 — Offline, reboot nguồn và khôi phục GW

**Đầu vào:** GW + N1 đã có data ổn định. **Phụ trách:** SV2 + SV3.

1. Ghi thời điểm report mới cuối cùng GW nhận, rồi tắt nguồn N1.
2. Quan sát GW phát status `online:false` sau **35 giây tính từ report mới cuối**, không tính cứng từ lúc bạn rút nguồn. Mục tiêu kiểm tra trong lab ít tải: khoảng 35–40 giây; ghi thời gian thực tế.
3. Giữ N1 tắt thêm 1 phút: không mong đợi GW lặp Offline liên tục.
4. Bật N1: kiểm tra `boot_id` tăng, sequence bắt đầu lại và GW chấp nhận dữ liệu/Online trở lại.
5. Reboot GW **không erase**: kiểm tra mạng cũ được khôi phục, các node tiếp tục gửi; trạng thái ban đầu Offline rồi được cập nhật là bình thường.

**Đạt:** Offline/Online đúng điều kiện; boot mới không bị hiểu là gói cũ; reboot GW không yêu cầu xóa toàn mạng.

**Lưu:** status, boot/seq trước và sau reboot, thời gian phục hồi. Thời gian phục hồi đo được chưa phải cam kết cho mọi môi trường.

### T5 — Tích hợp đủ 5 bo và dữ liệu theo ID

**Đầu vào:** các bo đạt bước riêng lẻ. **Phụ trách:** cả nhóm.

1. Bật GW, N1/N2 rồi N3/N4; mở lại cửa sổ join nếu cần.
2. Đọc log startup từng bo, đối chiếu profile/role/ID trên nhãn.
3. Chạy ít nhất 10 phút, thay đổi nhẹ nhiệt độ quanh từng cảm biến một.
4. Kiểm tra chỉ dữ liệu node tương ứng phản ánh thay đổi, không có hai bo dùng chung ID.
5. Tắt/bật riêng một ED và quan sát ba node còn lại.

**Đạt:** GW nhận đủ 4 nguồn, phân biệt đúng dữ liệu và lỗi của từng node. **Lưu:** raw log 5 bo, ảnh bố trí và danh sách address/parent.

### T6 — Kiểm chứng 2-hop từng nhánh

**Đầu vào:** T5 đạt, có khả năng bố trí node và đọc diagnostics. **Phụ trách:** SV2.

1. Bắt đầu với GW, N1, N3; tắt nhánh còn lại để dễ phân tích.
2. Bố trí N1 liên lạc được với GW; N3 liên lạc được N1 nhưng không có đường trực tiếp khả dụng tới GW. Ghi khoảng cách/vật cản thay vì chỉ vẽ sơ đồ mong muốn.
3. Với ED đang lưu parent khác, thử bố trí/rejoin; chỉ commissioning lại ED khi thực sự cần theo mục 10. Nếu erase ED, reboot GW để xóa cache boot cũ.
4. Ghi địa chỉ short của N1 và N3 từ `Network ready`. Đọc `LINK` N3 mỗi khoảng 30 giây: entry `relationship=0` là parent theo SDK đang dùng; đối chiếu `peer` với địa chỉ N1.
5. Đối chiếu thêm `ROUTE`/neighbor hoặc sniffer. Kiểm tra nguồn N3 vẫn đến GW; ứng dụng N1 không nhất thiết có callback data cho gói mà nó chỉ chuyển tiếp ở NWK.
6. Làm đối chứng: tắt N1 trong topology đã kiểm soát để xem N3 mất đường; ghi cả trường hợp N3 tự tìm được đường khác. Đối chứng này hỗ trợ kết luận, không thay bằng chứng parent/tuyến.
7. Khôi phục và thu ít nhất 100 TX N3. Lặp tương tự với N4 → N2 → GW.
8. Bật lại đủ 5 bo, kiểm tra hai nhánh còn theo topology mong muốn rồi thu phép đo 2-hop đồng thời.

**Đạt:** có dữ liệu N3/N4 tại GW và bằng chứng kỹ thuật đường qua Router tương ứng. Nếu chỉ có data mà chưa xác minh parent/tuyến, ghi **chưa đủ bằng chứng 2-hop**.

`source_addr` ở GW là nguồn ứng dụng, không phải Router cuối. `depth` hoặc `hop_count:null` không chứng minh hai chặng. Bảng route là snapshot; nếu cần kết luận đường đi của từng frame, dùng sniffer và đối chiếu frame/địa chỉ/sequence. Một report có nhiều mảnh có thể được route độc lập.

### T7 — Tải mạng, khoảng cách và vật cản

**Đầu vào:** có baseline T2 và 2-hop T6. **Phụ trách:** SV2 + SV3.

1. Tạo các run với lần lượt **1, 2, 3, 4 nguồn gửi**. Ghi rõ node nào bật, node nào cần giữ làm Router; nếu tắt Router, topology thay đổi và phải xác minh lại.
2. Giữ chu kỳ report 10 giây và cùng channel khi so sánh số node. Muốn chỉ đổi tải ứng dụng nhưng giữ topology, cần cách ngừng report mà Router vẫn định tuyến; firmware hiện chưa có nút điều khiển riêng cho việc này. Ghi rõ hạn chế nếu dùng bật/tắt bo.
3. Với cấu hình cố định, tăng khoảng cách từng bước; ghi khoảng cách từng liên kết, không chỉ khoảng cách nguồn–GW.
4. Thử trong cùng phòng, qua một tường rồi điều kiện nhiều vật cản phù hợp địa điểm thực tế.
5. Mỗi cấu hình thu ít nhất 100 TX/node, lặp 3 lần nếu có thể; chỉ đổi một yếu tố mỗi lượt và kiểm tra lại route.
6. Có thể thêm chu kỳ report 5/10/30 giây; sample không lớn hơn report và offline timeout phải lớn hơn report. Lưu sdkconfig của từng run.

**Đạt kế hoạch đo:** có bộ số liệu so sánh PDR/PLR, RTT, LINK và topology cho các cấu hình. Ở biên vùng phủ, PDR giảm là kết quả khảo sát; đối chiếu ngưỡng mục tiêu đã chốt, không bỏ các lần đo xấu.

### T8 — Mất parent và phục hồi End Device

**Đầu vào:** N3 đang có parent N1; GW/N2 còn hoạt động. **Phụ trách:** SV2 + SV3.

1. Thu baseline ít nhất 2 phút và xác minh parent N3.
2. Ghi `t_fault` theo đồng hồ PC, tắt N1; giữ N3 và N2 có nguồn. Để có cơ hội chọn parent thay thế, bố trí N3 còn có thể liên lạc N2.
3. Quan sát **180 giây** trước mọi can thiệp thủ công; đây là cửa sổ quan sát đề xuất, không phải thời gian phục hồi được firmware bảo đảm.
4. Ghi Offline, commissioning/rejoin, parent mới và thời điểm dữ liệu N3 trở lại. Phân biệt report quay lại trước khi bật N1 với quay lại sau khi bật N1.
5. Nếu chưa phục hồi, ghi FAIL theo mục tiêu đã chốt, sau đó bật lại N1 để đo phục hồi khi parent cũ trở lại.
6. Lặp ít nhất 3 lượt; ghi rõ mọi reboot/erase/chỉnh vị trí. Phục hồi nhờ thao tác tay không được ghi là tự phục hồi.

**Đạt chức năng dự phòng parent:** N3 tự có dữ liệu trở lại qua parent thay thế trong lúc N1 vẫn tắt, có bằng chứng parent mới. **Mục tiêu thời gian đề xuất:** ≤120 giây; vẫn ghi đầy đủ nếu vượt ngưỡng hoặc không phục hồi.

Đây là phép thử **rejoin/đổi parent của ED**; không tự đủ để kết luận đã đo NWK route repair giữa các Router.

### T9 — Đường thay thế giữa Router, khi tuyên bố Mesh dự phòng

**Đầu vào:** đã kiểm chứng được liên kết N1–N2 và N2–GW. **Phụ trách:** SV2.

1. Tạo baseline có N1 liên lạc trực tiếp GW, N3 là con N1; N2 có thể làm đường thay thế.
2. Thay bố trí/vật cản để đường N1–GW không còn khả dụng nhưng vẫn giữ N1–N2 và N2–GW; **giữ N1 có nguồn**. Firmware hiện không có lệnh giả lập ngắt riêng một RF link.
3. Lưu route/neighbor trước và sau; xác minh dữ liệu N1/N3 tới GW qua N2 bằng bằng chứng tuyến, dùng sniffer khi cần xác nhận từng frame.
4. Đo thời gian gián đoạn, PDR và RTT trong sự cố; khôi phục đường cũ và lặp lại.

**Đạt:** tuyến thay thế thực sự được quan sát cùng dữ liệu phục hồi. Nếu không tạo được điều kiện RF chọn lọc hoặc chưa thu đủ bằng chứng, đánh dấu BLOCKED/chưa chứng minh; mô tả kết quả đã có là mạng Zigbee đa chặng dạng cây. Hai nhánh 2-hop độc lập chưa chứng minh Mesh dự phòng.

### T10 — Nghiệm thu PC/Dashboard với dữ liệu thật

**Đầu vào:** hoàn tất đồng bộ ở mục 7.2. Nếu chưa, test này **BLOCKED**. **Phụ trách:** SV3.

1. Chạy receiver thật và Dashboard bằng run ID riêng, không chạy capture/monitor khác trên cổng GW.
2. Kiểm tra đủ 4 node, đúng role, đúng nhiệt độ, có lịch sử và cập nhật theo chu kỳ đã chốt.
3. Gây lỗi cảm biến theo quy trình T3: giao diện hiển thị lỗi/null, không hiện 0 °C hoặc mẫu cũ như dữ liệu mới.
4. Tắt ED: hiển thị Offline phù hợp chính sách 35 giây; bật lại: hiển thị boot mới và Online.
5. Rút kết nối hoặc tắt GW: PC phải báo mất Gateway/Serial hoặc dữ liệu quá hạn; không giữ Online vô hạn.
6. Kiểm tra gói trùng, reboot GW và gói đảo thứ tự không làm nhân đôi dữ liệu hoặc làm lùi mẫu mới nhất.
7. Xuất CSV, đối chiếu ID/boot/seq/nhiệt độ với raw log; các trường chưa đo như hop/RSSI phải giữ chưa xác định.

**Đạt:** hiển thị và lưu dữ liệu thật đúng nghĩa; không dùng PDR suy từ dải seq trên Dashboard làm kết quả chính thức.

### T11 — Chạy bền và ảnh hưởng của đường Serial

**Đầu vào:** T5/T6 ổn định; có thể kết hợp T10. **Phụ trách:** SV2 + SV3.

1. Chạy đủ 5 bo liên tục **ít nhất 1 giờ**, khuyến nghị 2–4 giờ nếu thời gian cho phép.
2. Giữ vị trí/nguồn/cấu hình cố định; thu log và kiểm tra reset bất thường, data gap, queue đầy, mất node.
3. Trong run riêng, kiểm tra PC đọc chậm hoặc ngắt kết nối Serial. Nếu ngắt USB cũng làm mất nguồn GW, ghi đây là test mất GW, không kết luận riêng về nghẽn Serial.
4. Kết nối lại receiver, kiểm tra phần mềm phục hồi và lưu được các bản tin mới; firmware hiện không có cơ chế tự phát lại toàn bộ lịch sử bị mất trên PC.

**Đạt chạy bền:** không có reset ngoài kế hoạch, không có lỗi queue/Serial ở tải bình thường, dữ liệu và PDR đáp ứng ngưỡng đã chốt. **Đạt xử lý sự cố PC:** ghi nhận đúng mất kết nối và tiếp tục thu được khi kết nối lại; thống kê rõ khoảng mất dữ liệu.

### T12 — Dòng tiêu thụ và năng lượng

**Đầu vào:** mạch nguồn đã kiểm tra; có thiết bị đo phù hợp. **Phụ trách:** SV1.

1. Đo riêng GW, Router và ED ở trạng thái khởi động/join, hoạt động ổn định và đo/gửi dữ liệu.
2. Ghi điểm đo (đầu vào bo hay rail 3,3 V), điện áp, ngoại vi/LED/USB đang nối, chu kỳ report và cấu hình firmware.
3. Kiểm tra không có đường USB/nguồn khác cấp điện vòng qua thiết bị đo, làm sai dòng đo.
4. Với hoạt động ổn định, đo đủ nhiều chu kỳ để lấy dòng trung bình; nếu thiết bị đo hỗ trợ, ghi cả xung dòng gửi và tổng năng lượng.
5. Chỉ ước lượng pin từ dòng và năng lượng đo thực tế theo mục 9.4. Ghi riêng overhead của bo phát triển/LDO.

**Đạt:** có số liệu theo từng role và điều kiện đo, không suy rằng ED đã tiết kiệm điện do chỉ gửi mỗi 10 giây. Nếu mục tiêu bổ sung yêu cầu Sleepy ED/thời lượng pin cụ thể, phải phát triển và kiểm thử lại tính năng ngủ trước khi nghiệm thu mục tiêu đó.

### T13 — Chốt bộ kết quả và demo

**Đầu vào:** các mốc cốt lõi đạt; các mốc chưa đạt có trạng thái và lý do rõ ràng. **Phụ trách:** cả nhóm.

1. Tổng hợp kết quả theo từng run, node, topology và điều kiện môi trường.
2. So sánh 1-hop với 2-hop, tải ít với nhiều node, không vật cản với có vật cản.
3. Liệt kê lỗi còn lại và giới hạn: đường thay thế, rejoin, Serial, Dashboard, Sleepy ED.
4. Thực hiện checklist và kịch bản mục 12.

### 8.2. Kiểm thử logic C trên máy tính — bổ sung cho người phát triển firmware

Các test trong `Firmware/tests` chạy logic JSON, chia/ghép mảnh, ACK, dedup, boot/sequence wrap, Offline và CRC SHT40, gồm dữ liệu hỏng. Chúng không mô phỏng radio hoặc I²C thật.

Toolchain RISC-V của ESP-IDF tạo chương trình cho ESP32-C6, không phải compiler để chạy test trên PC. CMake test hiện dùng cờ GCC/Clang; không dùng nguyên lệnh này với MSVC mặc định.

Nếu có **Linux/Ubuntu trong WSL2**, cách chạy độc lập như sau. Đây là terminal Bash trong WSL, khác terminal PowerShell dùng để flash:

```bash
sudo apt-get update
sudo apt-get install -y build-essential cmake git python3
cd /mnt/d/Downloads/WSN_Project-main/Firmware
git clone --branch v1.7.19 --depth 1 https://github.com/DaveGamble/cJSON.git /tmp/wsn-cjson-1.7.19
cmake -S tests -B build-host-wsl -DCJSON_DIR=/tmp/wsn-cjson-1.7.19 -DWSN_SANITIZERS=ON
cmake --build build-host-wsl
ctest --test-dir build-host-wsl --output-on-failure
```

Chỉ clone nếu thư mục đích chưa tồn tại; nếu đã có thì kiểm tra đúng phiên bản trước khi dùng. Có thể thay `CJSON_DIR` bằng thư mục `components/json/cJSON` của ESP-IDF đã cài và có đủ `cJSON.c`, `cJSON.h`.

**Mong đợi:** `wsn_core` và `wsn_tools` đều đạt (2/2 CTest). Windows thuần có thể chạy bằng GCC/Clang cho host nếu đã cài đúng môi trường, nhưng đây là tuyến bổ sung; các bước cấu hình/nạp bo chính vẫn dùng Windows + ESP-IDF.

## 9. Tính PDR, packet loss, RTT và các chỉ số khác

### 9.1. Chọn đúng đơn vị và cửa sổ đo

Một **gói ứng dụng** trong báo cáo này là một report nhiệt độ hoàn chỉnh, định danh bằng:

```text
(node_id, boot_id, seq_num)
```

Firmware chia một report thành nhiều mảnh Zigbee, dữ liệu mỗi mảnh tối đa 40 byte. Không tính từng mảnh, ACK hoặc retry tầng dưới thành một report mới.

Quy trình đo cho từng node:

1. Bắt đầu ghi GW trước khi chọn TX nguồn; ghi đầy đủ nguồn và GW trong cả run.
2. Sau warm-up, chọn một tập khóa TX cụ thể, ví dụ 100 dòng `TX` liên tiếp của N3 trong một boot. Lưu danh sách/tên file của tập đo. Có thể dùng cửa sổ thời gian nhưng vẫn phải xác định khóa TX thuộc cửa sổ.
3. Tiếp tục ghi ít nhất 10 giây sau TX cuối của tập đo để report/ACK đang xử lý có thể hoàn tất.
4. Đối chiếu khóa nguồn với các record `type=data` hợp lệ ở GW; loại trùng, chỉ đếm khóa thuộc tập TX đã chọn.
5. Khi nguồn/GW reboot, ghi sự kiện và tách giai đoạn hoặc dùng khóa boot đầy đủ. Không erase giữa run.

`seq_num` được cấp lúc enqueue nên không dùng `max(seq)+1` làm mẫu số. Khi mất mạng, nguồn có thể không enqueue/TX; số lần đo nhiệt độ dự kiến không bằng số report thực sự thử gửi.

### 9.2. PDR và packet loss

Đặt:

- `N_tx`: số khóa report duy nhất trong log `TX` nguồn thuộc tập đo.
- `N_rx`: số khóa trong tập đó được GW nhận hợp lệ, duy nhất, hoàn chỉnh.
- `N_lost = N_tx - N_rx`.

```text
PDR (%)         = 100 × N_rx / N_tx
Packet loss (%) = 100 × (N_tx - N_rx) / N_tx = 100 - PDR
```

Nếu `N_tx=0`, chỉ số không xác định, không ghi 0% hay 100%. Ví dụ gửi 100 report, GW nhận duy nhất 97 report thì PDR=97%, packet loss=3%.

**Phân biệt ba lớp kết quả:**

- GW nhận hoàn chỉnh: chỉ số truyền ứng dụng nguồn → GW.
- Nguồn nhận ACK: xác nhận phản hồi đường về; ACK timeout không chứng minh report bị mất ở GW.
- PC lưu được record: còn chịu lỗi Serial/queue/receiver. Nếu lấy `gateway.jsonl` làm đầu vào, gọi rõ là **PDR quan sát tại PC**; chỉ quy cho RF khi đã loại trừ mất trên đường Serial.

Report `sensor_error` vẫn là report truyền thành công; thống kê tỷ lệ đo nhiệt độ hợp lệ thành chỉ số riêng. Trong thời gian node ngừng TX do mất parent, PDR trên các TX đã phát có thể vẫn cao; cần báo cáo thêm thời gian gián đoạn, data gap và số report thực nhận trong thời gian thử.

**Ví dụ tính trên PowerShell, không cần thêm thư viện:** giả sử đã tạo `n1_tx_cohort.log` chỉ chứa log của đoạn đo đã chọn và `gateway.jsonl` trích từ toàn bộ raw GW. Chạy tại `Firmware`:

```powershell
$runDir = "../Test_Results/T2_1HOP_R01"
$nodeId = 1
$sentKeys = @(Get-Content "$runDir/n1_tx_cohort.log" -Encoding utf8 | ForEach-Object {
    if ($_ -match 'TX node=(\d+) boot=(\d+) seq=(\d+)') {
        if ([int]$Matches[1] -eq $nodeId) {
            '{0}:{1}:{2}' -f $Matches[1], $Matches[2], $Matches[3]
        }
    }
} | Select-Object -Unique)
$receivedKeys = @(Get-Content "$runDir/gateway.jsonl" -Encoding utf8 | ForEach-Object {
    $record = $_ | ConvertFrom-Json
    if ($record.type -eq 'data' -and $record.node_id -eq $nodeId) {
        '{0}:{1}:{2}' -f $record.node_id, $record.boot_id, $record.seq_num
    }
} | Select-Object -Unique)
if ($sentKeys.Count -eq 0) { throw 'Khong co TX trong tap do; kiem tra log nguon.' }
$matchedKeys = @($sentKeys | Where-Object { $receivedKeys -contains $_ })
[pscustomobject]@{
    Node = $nodeId
    TX = $sentKeys.Count
    RX_unique_PC = $matchedKeys.Count
    Lost = $sentKeys.Count - $matchedKeys.Count
    PDR_percent = [math]::Round(100.0 * $matchedKeys.Count / $sentKeys.Count, 2)
    Packet_loss_percent = [math]::Round(100.0 * ($sentKeys.Count - $matchedKeys.Count) / $sentKeys.Count, 2)
}
```

Tạo cohort bằng cách sao chép đoạn raw log đúng sau warm-up vào file mới và giữ raw gốc; kiểm tra có đủ ít nhất 100 TX duy nhất. Với node khác, thay cả tên file và `$nodeId`. Lệnh trên không tự xác nhận log PC có bị mất dữ liệu do Serial hay không.

Khi tổng hợp nhiều node, báo cáo từng node trước. PDR toàn mạng là `100 × tổng N_rx / tổng N_tx`; không lấy trung bình các phần trăm khi số TX khác nhau.

### 9.3. RTT, RSSI/LQI và thời gian phục hồi

**RTT:** lấy `rtt_ms` từ `ACK node=... boot=... seq=... rtt_ms=...` tại nguồn, khớp với tập TX đã chọn. Đây là RTT ứng dụng gồm chia/gửi mảnh, truyền mạng, ghép report và ACK. Báo cáo số mẫu ACK, trung bình, median, p95, min/max và số/tỷ lệ `ACK_TIMEOUT`. Report timeout không có RTT hợp lệ; không gán nó bằng 0 hoặc 4000 ms để tính trung bình.

Deadline ACK hiện **4000 ms**, timeout ghép mảnh **3000 ms**. Không đổi các giá trị này giữa các cấu hình so sánh mà không ghi rõ. Không lấy `received_ms - timestamp` làm độ trễ một chiều vì đồng hồ nguồn/GW chưa đồng bộ.

**RSSI/LQI:** đọc `LINK node=... peer=... relationship=... depth=... rssi=... lqi=...`. Ghi rõ node quan sát, peer, thời điểm, chiều liên kết và điều kiện bố trí. Đây là dữ liệu bảng neighbor, không mặc định là phép đo cho từng report hay chất lượng end-to-end. Không quy đổi LQI thành RSSI bằng công thức tự đặt.

**Phục hồi:** dùng mốc trên cùng đồng hồ PC/video để so sánh:

```text
T_phuc_hoi = thời điểm PC nhận report hợp lệ đầu tiên sau lỗi - t_fault
Data_gap  = thời điểm report đầu sau lỗi - thời điểm report cuối trước lỗi
```

Ghi thêm thời gian tới khi hệ thống ổn định lại, ví dụ nhận liên tiếp 3 report; một report lẻ chưa chứng minh đường đã ổn định. Thời điểm PC quan sát bao gồm cả vận chuyển Serial; ghi độ phân giải/cách đo. Phân biệt phát hiện Offline, ED rejoin và Router route repair.

### 9.4. Dòng trung bình và ước lượng pin

Nếu đo được các đoạn dòng theo thời gian:

```text
I_avg = tổng(I_i × thời_gian_i) / tổng(thời_gian_i)
Thời lượng pin lý tưởng (giờ) = dung lượng khả dụng (mAh) / I_avg (mA)
```

Chỉ dùng công thức dung lượng/dòng nếu cùng phía pin hoặc đã quy đổi phù hợp. Với bộ chuyển đổi điện áp và hiệu suất, dùng năng lượng Wh và công suất W, ghi điều kiện đo, điện áp cắt và tổn hao. Kết quả lý tưởng chưa thay cho phép thử xả pin thực tế.

ED luôn thức hiện tại là baseline; chu kỳ lấy mẫu/gửi không phải thời gian radio ngủ.

## 10. Commissioning lại và vận hành hằng ngày

### 10.1. Khi nào chỉ reboot hoặc flash lại?

- Hết cửa sổ join: reboot GW để mở lại, giữ mạng.
- Sửa logic nhưng giữ role/network/partition: build và flash lại đúng profile; không mặc định erase.
- Khởi động hệ thống bình thường: cấp nguồn GW → Router → ED, kiểm tra data; không cần nạp lại mỗi lần dùng.
- Muốn đổi chân/chu kỳ/console: menuconfig đúng profile → build → flash → kiểm thử lại phần liên quan.

### 10.2. Khi nào commissioning sạch?

Cân nhắc khi đổi role của một bo, đổi network identity/channel của mạng đã lưu, đổi layout partition hoặc làm sạch thiết bị chứa mạng cũ. Mạng lưu bền có thể ưu tiên hơn giá trị mới trong menuconfig.

Ví dụ làm sạch **một ED N3**:

1. Sao lưu cấu hình/log cần giữ, xác nhận đúng bo và cổng.
2. Chạy:

   ```powershell
   python tools/build.py n3 erase-flash --port COM8
   python tools/build.py n3 flash monitor --port COM8
   ```

3. Reboot GW để xóa cache boot cũ trong RAM và mở cửa sổ join.
4. Cho N3 join lại, xác nhận data/ACK và kiểm tra lại parent.

Nếu chủ đích tạo **mạng mới cho cả bộ**:

1. Chốt tham số mạng mới và cập nhật/build các profile liên quan.
2. Tắt các node, erase rồi flash đúng profile cho từng bo cần làm sạch; thao tác từng bo đã xác nhận COM.
3. Khởi động GW để tạo mạng mới, rồi Router, rồi ED; mở lại join nếu thao tác quá 180 giây.
4. Thu lại address/parent, chạy smoke test và test 2-hop. Thông tin mạng/khóa cũ không còn là bằng chứng cho run mới.

`erase-flash` xóa cả boot counter. Sau erase sensor, GW còn cache boot lớn hơn có thể loại report như phiên cũ; đó là lý do cần reboot GW. Không dùng erase như thao tác retry join thường xuyên.

## 11. Xử lý lỗi thường gặp

### Không tìm thấy `idf.py` hoặc sai version

Mở lại ESP-IDF Terminal/ESP-IDF PowerShell và chọn bộ 5.4.5. Chạy `idf.py --version` cùng lệnh in `sys.executable`; không dựa vào Python toàn hệ thống để suy môi trường IDF đã hoạt động.

### Extension build được nhưng sai role/ID

Chuyển sang helper. Kiểm tra `build/<profile>/sdkconfig` và profile đã nạp. Nút build mặc định và CMake Tools có thể dùng build directory khác. Lưu cấu hình bằng đúng lệnh `python tools/build.py <profile> menuconfig`.

### Lỗi thư viện ZED/ZCZR hoặc target

GW/Router dùng ZCZR, ED dùng ZED, tất cả target `esp32c6`. Xem lựa chọn đã lưu, không chỉ nhìn defaults. Nếu cần tái tạo cấu hình, backup thư mục profile rồi tạo lại theo mục 4.4.

### Báo project yêu cầu IDF >=5.5.1 trong khi đang dùng 5.4.5

Đây là ràng buộc trong manifest hiện có, không phải VS Code chưa nhận ESP-IDF. Thực hiện mục 3.5, để Component Manager sinh lock theo môi trường mới rồi build kiểm chứng. Chỉ sửa số version trong phần mô tả hoặc sửa tay lock không giải quyết được tính tương thích.

### Không tải được component

Kiểm tra Internet, proxy và thông báo Component Manager. Giữ phiên bản Zigbee/ZBOSS đã khóa; không đổi sang bản mới để né lỗi tải.

### Port busy / Access denied / nạp không kết nối

Đóng mọi monitor/capture/receiver đang giữ cổng; kiểm tra COM sau khi cắm lại, cáp dữ liệu, nguồn và download mode. Xác nhận bo thực tế trước khi nạp/erase.

### Nạp xong không có log

Kiểm tra cổng USB native so với USB–UART và lựa chọn console. UART0 cần baud 115200; native USB có thể xuất hiện lại với COM khác sau reset. Kiểm tra pin GPIO12/13 có bị dùng vào ngoại vi khác không.

### Node không join hoặc vẫn chạy channel cũ

Kiểm tra `Network ready` của GW, cửa sổ join, channel và Extended PAN ID trên các profile. Reboot GW để mở lại join. Mạng lưu bền không tự chuyển theo menuconfig; chỉ commissioning sạch khi cần đổi mạng hoặc loại credential cũ.

### `sensor_error` liên tục

Kiểm tra 3V3/GND, SDA/SCL thực tế so với cấu hình, pull-up, dây ngắn, địa chỉ 0x44 và lỗi CRC/I²C. Node vẫn có thể Online trong khi cảm biến lỗi.

### Có TX nhưng không có data, hoặc có data nhưng ACK timeout

So sánh khóa node/boot/seq nguồn và GW. Kiểm tra join, mảnh thiếu, queue đầy, mạng và đường Serial. ACK có thể mất chiều về dù data đã tới GW; tính riêng PDR và tỷ lệ ACK.

### ED đi thẳng GW thay vì qua Router

Đây có thể là lựa chọn parent hợp lệ của Zigbee. Thay bố trí RF, kiểm tra `LINK` parent và kiểm chứng lại. Bật Router trước không ép được tuyến cố định.

### Dashboard báo bỏ qua gói hoặc không có nhiệt độ

Đối chiếu schema mục 7; `node_id=1` khác `node_id="N1"`, `seq_num` khác `seq`. Kiểm tra xử lý null/status và DB schema trước khi kết luận firmware không gửi.

### Kết quả PDR cao nhưng dữ liệu gián đoạn dài

Xem log TX: nguồn mất mạng có thể ngừng thử gửi nên mẫu số PDR giảm. Báo cáo thêm data gap/availability, thời gian Offline và số report trong toàn thời gian thử. Kiểm tra Dashboard có đang ước lượng sai mẫu số từ sequence đã nhận không.

## 12. Checklist bàn giao và kịch bản demo cuối

### 12.1. Điều kiện hoàn thành cốt lõi

- [ ] 5 bo gắn nhãn đúng; có sơ đồ nối 4 SHT40 và phương án nguồn.
- [ ] Có cấu hình và firmware tái lập cho GW/N1/N2/N3/N4.
- [ ] T1/T3/T4 đạt: đo nhiệt độ, lỗi cảm biến, Online/Offline và reboot hoạt động đúng.
- [ ] T2/T5 đạt: truyền trực tiếp và đủ 4 nguồn cùng hoạt động.
- [ ] T6 đạt: có bằng chứng N3 → N1 → GW và N4 → N2 → GW.
- [ ] T10 đạt bằng dữ liệu thật: PC/Dashboard hiển thị, lưu và xuất được dữ liệu, xử lý mất GW.
- [ ] Có PDR/PLR với mẫu số TX nguồn, RTT cùng đồng hồ nguồn và log LINK theo từng peer nếu thu được.
- [ ] Có khảo sát tải, khoảng cách/vật cản và thử mất nút/phục hồi.
- [ ] Có số đo dòng/năng lượng theo từng role và giới hạn ước lượng pin.
- [ ] Có log thô, cấu hình, notes từng run, kết quả PASS/FAIL và các giới hạn còn lại.
- [ ] T8/T9 có bằng chứng tương ứng nếu tuyên bố tự phục hồi/Mesh dự phòng; nếu chưa đạt, ghi đúng phạm vi đã chứng minh.
- [ ] Có ảnh/video demo, CSV, báo cáo và bản sao mã nguồn.

### 12.2. Thư mục bằng chứng gợi ý

```text
WSN_Project-main/
└── Test_Results/
    ├── T0_BUILD_R01/
    ├── T2_1HOP_R01/
    │   ├── notes.md
    │   ├── gw_raw.log
    │   ├── n1_raw.log
    │   ├── n1_tx_cohort.log
    │   ├── gateway.jsonl
    │   ├── sdkconfig_gw.txt
    │   ├── sdkconfig_n1.txt
    │   └── ket_qua.csv
    ├── T6_2HOP_R01/
    ├── T8_REJOIN_R01/
    ├── T9_ROUTE_REPAIR_R01/
    ├── T10_SYSTEM_R01/
    ├── T12_ENERGY_R01/
    └── Final_Demo/
```

Đây là cấu trúc sẽ tạo khi thực hiện phép thử, không phải dữ liệu đã có. Log `*.log` đang bị `.gitignore` bỏ qua; sao lưu bộ bằng chứng riêng và kiểm tra file thực sự đi kèm gói bàn giao.

### 12.3. Kịch bản trình diễn khoảng 10–15 phút

1. Giới thiệu bo và role, sơ đồ mạng, cấu hình đã dùng.
2. Bật GW → Router → ED, mở receiver/Dashboard và hiển thị đủ bốn nhiệt độ.
3. Thay đổi môi trường tại một cảm biến để thấy đúng node cập nhật.
4. Trình bày bằng chứng parent/route của thử nghiệm 2-hop đã lưu; không dùng số hop tự gán trên Dashboard.
5. Tắt một ED để thấy Offline sau timeout, bật lại để thấy boot mới/Online.
6. Nếu đã đạt test dự phòng, trình diễn đúng kịch bản đã đo và thời gian chờ tương ứng; nếu chưa, nêu rõ kết quả đã chứng minh.
7. Mở bộ kết quả PDR/PLR, RTT, RSSI/LQI, năng lượng và so sánh 1-hop/2-hop; giải thích cửa sổ đo.
8. Xuất CSV và chỉ vị trí lưu raw log, cấu hình, báo cáo/video.

## 13. Tài liệu tham chiếu

- [README dự án](../README.md): mục tiêu, mốc 13 tuần và tiêu chí sản phẩm cuối.
- [Firmware_Summary](Firmware_Summary.md): kiến trúc firmware, protocol, log và phạm vi đã kiểm chứng.
- [Helper build từng bo](tools/build.py), [capture Serial](tools/serial_capture.py), [Kconfig](main/Kconfig.projbuild): lệnh và cấu hình thực tế.
- [README Software-Test](../Software-Test/README.md), [receiver](../Software-Test/gateway.py), [Dashboard](../Software-Test/dashboard.py): đối chiếu phần cần đồng bộ ở mục 7.
- [ESP-IDF 5.4.5, bản phát hành chính thức](https://github.com/espressif/esp-idf/releases/tag/v5.4.5).
- [ESP-IDF extension cho VS Code](https://docs.espressif.com/projects/vscode-esp-idf-extension/en/latest/installation.html).
- [ESP-IDF Terminal](https://docs.espressif.com/projects/vscode-esp-idf-extension/en/latest/additionalfeatures/esp-terminal.html).
- [IDF Monitor 5.4.5](https://docs.espressif.com/projects/esp-idf/en/v5.4.5/esp32c6/api-guides/tools/idf-monitor.html).
- [cJSON upstream](https://github.com/DaveGamble/cJSON/tree/v1.7.19): nguồn host test tùy chọn.
