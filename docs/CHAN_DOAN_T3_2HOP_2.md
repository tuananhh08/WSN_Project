# Chẩn đoán thực nghiệm Zigbee 2 hop N4 → N1 → Gateway

**Kết luận hiện tại.** Gateway nhận liên tục 28 bản tin do N1 tự phát. Bản xuất Excel chỉ có dữ liệu của N1, nên chưa thể xác định N4 dừng ở bước gia nhập mạng, chưa chọn đúng parent, hay đã phát nhưng bản tin chưa được Gateway ghi nhận. Điểm cần kiểm tra đầu tiên là N4 có thực sự là node con của N1 trong lần đo hay chưa.

## Dữ liệu quan sát được

| Vị trí trong Excel | Kết quả |
| --- | --- |
| `summary_T2-T5!A2:T2` | Run ID `T2_2HOP_2`, node `N1`, chu kỳ 10 s, `tx_window=28`, `rx_unique=28`, tuyến `N1 -> GW`, 1 hop. |
| `packets!B2:AE29` | 28 bản tin N1, `seq=166–193` liên tục, cùng `boot_id`. `parent_id=GW`, `route_hops=1`, địa chỉ NWK của N1 là `49776` (`0xC270`). |
| `packets!B2:B29` | Cửa sổ ghi nhận từ 11:09:31.405 đến 11:14:00.603 UTC ngày 18/12/2026, khoảng 4 phút 29 giây. |
| `summary_T2-T5!L2:N2`, `U2:X2` | RTT trung bình của N1 là 261,3 ms. RSSI tại Gateway trung bình −73 dBm, thấp nhất −78 dBm. LQI trung bình 35,3, thấp nhất 10. Đây là số liệu của chặng N1 ↔ Gateway. |
| `packets!AD2:AE29` | Bộ đếm tích lũy của N1 giữ nguyên ở `tx_retx=44` và `ack_fail=21`. Bảng tổng hợp tính phần tăng trong cửa sổ, nên cả hai chỉ số ở bảng tổng hợp đều bằng 0. |
| `events!C2:E29` | 28 sự kiện `data` của N1. |

Tên file bắt đầu bằng `T3`, còn các dòng dữ liệu mang Run ID `T2_2HOP_2`. Cần đối chiếu Run ID lúc thu với Run ID lúc xuất. Excel lấy bảng gói tin và sự kiện từ SQLite. `tx_window` được suy ra từ dải `seq` giữa các bản tin đã nhận, nên 28/28 chỉ mô tả cửa sổ quan sát của N1. Với N4, chưa có mẫu số để tính PDR hoặc xác định chặng mất bản tin. [File Excel](../Firmware/T3_2HOP_2.xlsx) · [Cách tính bộ đếm](../Software-Test/analyze.py#L84) · [Cách tính PDR](../Software-Test/analyze.py#L122) · [Mã xuất Excel](../Software-Test/analyze.py#L297)

## Luồng truyền trong firmware

1. **N4 phát về Gateway.** N4 được cấu hình là Zigbee End Device và N1 là Router. Firmware chia bản tin thành các mảnh, rồi gửi từng mảnh tới địa chỉ đích `0x0000`. Nếu N1 là parent của N4, Zigbee stack chuyển tiếp gói qua N1 ở tầng mạng. `fill_parent()` đọc bảng neighbor để điền telemetry. Một mục parent cũ có thể còn trong bảng, nên cần kiểm tra quan hệ cha–con từ cả hai bo. [Profile N4](../Firmware/config/n4.defaults#L1) · [Profile N1](../Firmware/config/n1.defaults#L1) · [Đọc parent](../Firmware/main/zigbee/zigbee_init.c#L413) · [Gửi mảnh dữ liệu](../Firmware/main/zigbee/zigbee_init.c#L541)
2. **N1 cũng phát dữ liệu cảm biến của chính nó.** Vì vậy, dù N4 chưa tham gia mạng hoặc không truyền được tới parent, Gateway vẫn có thể nhận report `node_id=1`. Khi chuyển tiếp thành công dữ liệu của N4, report đến Gateway mang `node_id=4`. [Tạo bản tin cảm biến](../Firmware/main/sensor/sensor_task.c#L15) · [Chuyển tiếp ở tầng mạng](../Firmware/README.md#kiến-trúc-và-trạng-thái-mạng)
3. **Gateway gửi ACK ứng dụng sau khi ráp và chấp nhận report.** Report hợp lệ mới hoặc trùng đều có thể được ACK. Chỉ report mới được phát ra Serial dưới dạng `type=data`. `ACK_TIMEOUT` ở N4 vì thế có thể xuất hiện khi mất dữ liệu chiều đi hoặc mất ACK chiều về. [Ráp bản tin và gửi ACK](../Firmware/main/zigbee/zigbee_init.c#L359) · [Xử lý timeout tại nguồn](../Firmware/main/zigbee/zigbee_init.c#L481)

## Giả thuyết và cách kiểm chứng

| Ưu tiên | Giả thuyết | Dấu hiệu cần tìm |
| --- | --- | --- |
| 1 | **N4 chưa join.** N1 đã ở trong mạng và vẫn gửi được, trong khi cửa sổ `permit join` có thể đã hết lúc N4 khởi động. | N4 lặp `SKIP report: ESP_ERR_INVALID_STATE` hoặc `STEERING` báo lỗi. Khi mở lại cửa sổ bằng nút BOOT trên Gateway, kiểm tra `Permit join` trên N1 và đối chiếu PAN, kênh với log khởi động. [Kiểm tra trạng thái join trước khi gửi](../Firmware/main/zigbee/zigbee_init.c#L556) · [Cửa sổ join mặc định 180 s](../Firmware/main/Kconfig.projbuild#L26) · [Log permit join](../Firmware/main/zigbee/zigbee_init.c#L232) |
| 2 | **N4 khôi phục thông tin mạng đã lưu hoặc chọn nhầm parent.** Nhánh reboot của firmware giữ thông tin mạng đã lưu, nên sau khi di chuyển, N4 có thể vẫn gắn với Gateway hoặc một router khác. | N4 báo `parent=0x0000` hoặc địa chỉ khác N1. Đối chiếu với `Network ready: addr=...` của N1 trong lần đo mới. Trường `parent=0xFFFF` trong dòng `TX` biểu thị firmware chưa điền được parent. Nếu N4 giữ parent cũ, cho N4 gia nhập lại tại vị trí thử nghiệm. [Khôi phục mạng khi reboot](../Firmware/main/zigbee/zigbee_init.c#L180) · [Dòng log TX](../Firmware/main/zigbee/zigbee_init.c#L534) |
| 3 | **N4 đã là node con của N1 nhưng report hoặc ACK bị mất.** Một mảnh bị mất là đủ để Gateway không ráp được report. | N4 có `TX`, sau đó `RETRY` hoặc `ACK_TIMEOUT`, đồng thời N1 có `LINK` cho đúng địa chỉ N4 với `relationship=1`. Nếu Gateway có `type=data` của cùng `boot_id` và `seq_num`, kiểm tra đường ACK về N4. Nếu thiếu bản tin hoàn chỉnh, tìm `Invalid report fragment` hoặc `RX queue full` ở Gateway. Nếu log vẫn chưa xác định được chặng lỗi, cần thêm trace của stack hoặc capture RF. [Ráp mảnh](../Firmware/main/protocol/wsn_transport.c#L39) · [Xử lý nhận tại Gateway](../Firmware/main/zigbee/zigbee_init.c#L368) |
| 4 | **Gateway đã xuất dữ liệu nhưng bản xuất Excel thiếu N4.** Run ID khác nhau hoặc bản tin bị loại trên đường ghi SQLite đều có thể làm bảng thiếu dòng. | Nếu Serial thô Gateway có JSON `type=data`, `node_id=4`, đối chiếu `boot_id`, `seq_num` và Run ID với bảng `packets`. Kiểm tra thông báo từ chương trình nhận Serial và bộ lọc khi xuất. [Chương trình nhận Serial](../Software-Test/gateway.py#L114) · [Bộ lọc báo cáo](../Software-Test/analyze.py#L352) |

## Quy trình thực nghiệm tiếp theo

### 1. Chuẩn bị bo, vị trí và cổng COM

1. Ghi lại phiên bản/profile đang nạp, vị trí từng bo, khoảng cách, vật cản, nguồn cấp và chu kỳ report của lần lỗi. Giữ trạng thái mạng đã lưu để tái hiện trước khi nạp lại hoặc xóa flash.
2. Kiểm tra cổng COM bằng Device Manager. Ví dụ trong hướng dẫn này dùng `COM5` cho Gateway, `COM6` cho N1 và `COM8` cho N4. Dùng cùng PC để có mốc thời gian chung. Đóng ESP-IDF Monitor hoặc terminal Serial khác trên ba cổng trước khi mở bộ thu.
3. Trong các phép thử có kiểm soát, dùng ba profile `gw`, `n1`, `n4` thường, cùng kênh và Extended PAN. Nếu lần lỗi có dùng biến thể `--sleepy` hay có N2/N3 tham gia, giữ nguyên khi tái hiện và ghi lại. Khi dựng tuyến thử có kiểm soát, tắt N2/N3 và dùng N4 thường để giảm số parent có thể được chọn và loại biến số do radio ngủ. [Cấu hình và nạp profile](../Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#build-nạp-và-join-mạng) · [Biến thể sleepy](../Firmware/README.md#biến-thể-cho-thí-nghiệm)

### 2. Thu đồng thời log Gateway, N1 và N4

Mở ba cửa sổ PowerShell tại thư mục gốc repository. Các lệnh dùng Python trong môi trường `Software-Test/.venv`. Thay các cổng COM theo máy của bạn. Mỗi phép thử bên dưới dùng một Run ID riêng. Khi đổi phép thử, dừng các phiên thu bằng `Ctrl+C`, đổi Run ID giống nhau trong cả ba cửa sổ rồi mở lại. [Cài môi trường Python](../Software-Test/README.md#cài-đặt-và-demo) · [Công cụ thu Serial thô](../Firmware/tools/serial_capture.py#L12)

**Cửa sổ Gateway**

```powershell
$wsnRun = 'T3_N4_N1_ASIS_01'
New-Item -ItemType Directory -Force -Path .\Software-Test\logs | Out-Null
.\Software-Test\.venv\Scripts\python.exe .\Software-Test\gateway.py --port COM5 --run-id $wsnRun --echo-log
```

**Cửa sổ N1**

```powershell
$wsnRun = 'T3_N4_N1_ASIS_01'
.\Software-Test\.venv\Scripts\python.exe .\Firmware\tools\serial_capture.py COM6 --raw --output ".\Software-Test\logs\${wsnRun}_N1.log"
```

**Cửa sổ N4**

```powershell
$wsnRun = 'T3_N4_N1_ASIS_01'
.\Software-Test\.venv\Scripts\python.exe .\Firmware\tools\serial_capture.py COM8 --raw --output ".\Software-Test\logs\${wsnRun}_N4.log"
```

Gõ ghi chú rồi Enter trong cửa sổ Gateway để lưu mốc, ví dụ `bat dau`, `nhan BOOT GW`, `reset N4`, `doi vi tri N4`. Nếu USB ngắt khi reset một bo và bộ thu dừng, mở lại bộ thu với cùng Run ID và ghi mốc. Gateway lưu `logs/<run-id>.jsonl` với thời gian UTC. Log N1 và N4 dùng giờ địa phương của PC. Khi so sánh ba log, quy về cùng múi giờ và ghép theo `boot_id`/`seq`. [Mốc đo và log Gateway](../Software-Test/README.md#nhận-từ-bo) · [Cách gắn giờ vào log node](../Firmware/tools/serial_capture.py#L42)

### 3. Tái hiện trước, sau đó thay từng điều kiện

| Phép thử | Thao tác | Dấu hiệu để quyết định bước tiếp theo |
| --- | --- | --- |
| **A. Tái hiện lỗi** `T3_N4_N1_ASIS_01` | Giữ vị trí và trạng thái mạng của lần lỗi. Sau khi bộ thu đã chạy, quan sát N1 và N4 trước khi nhấn BOOT hoặc reset. Ghi xem Gateway có tiếp tục nhận khoảng 5 bản tin liên tiếp của N1, rồi quan sát N4 qua ít nhất hai chu kỳ log `LINK` của N1, khoảng 60–90 s. Nếu cần xem commissioning của N4, đánh dấu rồi reset riêng N4. | N4 lặp `SKIP ... ESP_ERR_INVALID_STATE` thì kiểm tra join. N4 có `TX` thì ghi địa chỉ `parent`, `boot`, `seq` và kết quả `ACK`/`RETRY`/`ACK_TIMEOUT`. Nếu Gateway cũng bắt đầu mất bản tin N1, ghi nhận lỗi chặng N1 → Gateway trước khi quy lỗi cho N4. |
| **B. Thử với N4 gần N1** `T3_N4_N1_NEAR_01` | Giữ N1 và Gateway cố định. Tắt N2/N3 nếu có. Đặt N4 cách N1 khoảng 1–2 m, ở phía khó nghe Gateway trực tiếp, ví dụ N4 sau tường so với Gateway nhưng cùng phía tường với N1. Dùng N4 thường. Nếu N4 cần join mới, thực hiện mục 4. Ghi ít nhất 10 dòng `TX node=4` và tối thiểu hai chu kỳ `LINK` sau khi tuyến ổn định. | Muốn xác nhận 2 hop, cần N4 báo parent là N1, N1 có `LINK` của N4 với `relationship=1`, và Gateway nhận được bản tin N4 khớp `boot_id`/`seq` với log N4. Nếu đủ ba dấu hiệu, sang C. Nếu N4 không có `TX`, ưu tiên xử lý join. Nếu có `TX` nhưng chưa thấy dữ liệu tới Gateway, đọc theo mục 5 ngay tại vị trí gần. |
| **C. Thử tại vị trí lỗi** `T3_N4_N1_TARGET_01` | Sau khi B chạy được, chỉ di chuyển N4 tới vị trí ban đầu. Giữ N4 có nguồn và tiếp tục ghi log. Giữ nguyên vị trí Gateway/N1, kênh, firmware và chu kỳ gửi. Đánh dấu lúc rời vị trí gần và lúc tới đích. Lấy khoảng 10 lần `TX` tại đích hoặc giữ log ít nhất 2 phút nếu N4 ngừng phát. Có thể đưa N4 về lại vị trí B để xem lỗi có biến mất. | Nếu chỉ mất ở vị trí đích, N1 vẫn gửi ổn định và N4 vẫn là con của N1, dữ liệu nghiêng về chất lượng đường truyền phụ thuộc vị trí. Nếu N4 mất hoặc đổi parent, theo dõi chuỗi mất liên kết và rejoin trước khi quy lỗi cho từng chặng RF. |
| **D. Đối chứng một hop của N4, khi cần** `T3_N4_GW_DIRECT_01` | Dùng nếu B vẫn thất bại dù N1 → Gateway tốt. Tắt N1 và các router khác, đặt N4 gần Gateway rồi cho N4 join trực tiếp theo mục 4 nếu cần. Chạy sau các phép thử 2 hop vì phép này có thể thay đổi parent đã lưu. | Xác nhận `parent=0x0000`, Gateway có dữ liệu N4 và N4 có ACK khớp. Nếu D chạy nhưng B thất bại, tập trung vào join qua N1, chuyển tiếp hoặc đường ACK của cấu hình 2 hop. Nếu D cũng lỗi, kiểm tra profile, commissioning, nguồn và đường Serial của N4 trước. |

Các số 5 và 10 là mốc lấy mẫu để khoanh vùng nhanh. Với chu kỳ report mặc định 10 s, 10 report mất khoảng 2 phút nếu đường truyền ổn định. Nếu N4 đang retry thì dùng số dòng `TX` thực tế và giữ cả các dòng `SKIP`. Sau khi tìm ra nguyên nhân, chạy lại tuyến ổn định với tối thiểu 100 report nguồn nếu dùng kết quả cho bài T3. [Chu kỳ report](../Firmware/main/Kconfig.projbuild#L64) · [Nhịp ghi LINK/ROUTE](../Firmware/main/zigbee/zigbee_init.c#L33) · [Yêu cầu đo T3](../Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#kiểm-thử-t1t8-trên-bo)

### 4. Kiểm tra join hoặc cho N4 gia nhập lại

1. Ghi địa chỉ N1 và N4 từ `Network ready: addr=...`, PAN và kênh trong **lần chạy hiện tại**. Nếu không có log khởi động của N1, lấy `source_addr` từ bản tin `node_id=1` ở Gateway. Địa chỉ `0xC270` là dữ liệu lần cũ.
2. Với phép thử N4 qua N1, chờ N1 gửi được về Gateway rồi nhấn **BOOT trên Gateway khi bo đang chạy**. Kiểm tra `Join window opened for ... s` tại Gateway và tìm `Permit join: ... seconds` với số giây khác 0 tại N1. Mở bộ thu N4 trước khi cho N4 join trong cửa sổ này. Ghi `STEERING`, `Network ready`, `SKIP` và dòng `TX` đầu tiên. Nếu chỉ thu được dòng mở cửa sổ của Gateway, trạng thái permit join của N1 vẫn cần xác minh. Với phép D, Gateway là thiết bị nhận join trực tiếp. [Mở cửa sổ join](../Firmware/main/zigbee/zigbee_init.c#L93) · [Khởi động và steering](../Firmware/main/zigbee/zigbee_init.c#L169)
3. Nếu N4 không có `TX` và lặp `SKIP ... ESP_ERR_INVALID_STATE`, kiểm tra PAN/kênh và thử lại khi đã ghi được cửa sổ join. Nếu N4 khôi phục parent cũ hoặc cấu hình mạng cũ sau reset, giữ log vừa thu. Khi cần xóa trạng thái, thực hiện trên **riêng bo đã xác nhận là N4**. `erase-flash` xóa mạng và các dữ liệu flash của bo. Dừng bộ thu trên COM của N4 rồi chạy lệnh xóa từ ESP-IDF Terminal tại gốc repository. Sau khi xóa thành công, chạy lệnh nạp. Khi nạp xong, mở lại thu log, mở cửa sổ join khi N1 sẵn sàng rồi reset N4 để ghi lần gia nhập. [Hướng dẫn commissioning sạch](../Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#xử-lý-lỗi-thường-gặp)

   ```powershell
   python .\Firmware\tools\build.py n4 erase-flash --port COM8
   python .\Firmware\tools\build.py n4 flash --port COM8
   ```

4. Trên N4, tìm `TX node=4 ... parent=<địa chỉ N1>` và `LINK node=4 peer=<địa chỉ N1> relationship=0`. Trên N1, tìm `LINK node=1 peer=<địa chỉ N4> relationship=1`. Đợi ít nhất hai chu kỳ log để có thêm mẫu đối chiếu. Nếu N4 báo `parent=0x0000` hoặc Gateway ghi N4 là con trực tiếp, điều chỉnh bố trí rồi thử lại. `parent=0xFFFF` hoặc `p_rssi=0 p_lqi=0` trong dòng TX có thể biểu thị telemetry còn thiếu. [Log bảng neighbor](../Firmware/main/zigbee/zigbee_init.c#L53) · [Đọc và ghi parent khi phát](../Firmware/main/zigbee/zigbee_init.c#L418)

### 5. Ghép từng bản tin để định vị lỗi

Lấy một dòng `TX node=4`, ghi `boot`, `seq` và giờ PC. Tìm `ACK` hoặc `ACK_TIMEOUT` cùng cặp ở N4. Sau đó tìm JSON `type=data`, `node_id=4` ở Gateway với đúng `boot_id`, `seq_num`. Trong bảng `packets`, trường thứ tự tương ứng là `seq`. Chọn ít nhất một bản tin thành công và một bản tin lỗi nếu có cả hai. So sánh thêm bản tin N1 trong cùng phút để biết chặng N1 → Gateway có còn hoạt động lúc đó.

| Tổ hợp bằng chứng | Kết luận và bước tiếp theo |
| --- | --- |
| N4 có `SKIP ... ESP_ERR_INVALID_STATE`, chưa có `TX` | N4 chưa được firmware cho phát. Dùng `STEERING`, `Permit join`, PAN và kênh để kiểm tra lỗi gia nhập. `SKIP ... ESP_ERR_NO_MEM` trong khi có `RETRY` liên tục lại là dấu hiệu hàng đợi nguồn đang bận. |
| N4 có `TX` nhưng parent khác N1, hoặc chưa có dấu vết cha–con khớp | Tuyến mục tiêu chưa được xác nhận. Đối chiếu bảng `LINK` của hai bo và bố trí lại trước khi đo PDR 2 hop. |
| Gateway có đúng bản tin N4 và N4 có `ACK` khớp | Giao dịch đầu cuối thành công. Nếu bảng parent/child cũng khớp, đây là mẫu đạt cho cấu hình 2 hop. Dùng `route_hops=2` và `relay_addr` khớp N1 để đối chiếu thêm với ước lượng của Gateway. |
| Gateway có đúng bản tin N4 nhưng N4 `ACK_TIMEOUT` | Dữ liệu chiều đi đã tới Gateway. Khoanh vùng đường ACK về N4 hoặc xử lý ACK tại nguồn. Nếu chỉ một số gói lỗi, xem số lần `RETRY` và thời điểm Gateway nhận so với các lần gửi lại. |
| Không có bản tin đầy đủ của N4 trên Serial Gateway, nhưng N4 đã `TX` nhiều lần | Xem Gateway có `Invalid report fragment`, `RX queue full` hay `Serial queue full; data lost on PC path` cùng thời điểm. Lỗi queue Serial đặt điểm mất sau xử lý radio. Nếu Serial không cho biết mảnh dừng ở đâu, cần trace nhận từng mảnh tại Gateway hoặc capture RF ở đúng kênh. Với capture RF, dùng địa chỉ MAC/NWK để đối chiếu frame N4 → N1 và N1 → Gateway. Chọn vị trí bắt được từng chặng; việc một sniffer bỏ sót frame chưa đủ để kết luận frame đã mất. |
| Gateway đã in JSON N4 nhưng bảng Excel thiếu dòng đó | Kiểm tra thông báo `BO QUA` hoặc `DUPLICATE` trong receiver, Run ID và bộ lọc khi xuất. Đối chiếu theo khóa `(node_id, boot_id, seq)` trước khi quy lỗi cho radio. |

Khi kết thúc, chạy bảng tổng hợp và xuất đúng Run ID. Ví dụ tại thư mục gốc, với phép B đã dừng thu:

```powershell
$wsnRun = 'T3_N4_N1_NEAR_01'
.\Software-Test\.venv\Scripts\python.exe .\Software-Test\analyze.py summary $wsnRun
.\Software-Test\.venv\Scripts\python.exe .\Software-Test\analyze.py export $wsnRun --xlsx ".\Software-Test\logs\${wsnRun}.xlsx"
```

Gửi kèm ba log thô, bản Excel, Run ID, sơ đồ vị trí và các cặp `boot_id`/`seq` tiêu biểu. Để tính PDR của N4 trong cửa sổ chẩn đoán, dùng **số report N4 duy nhất Gateway nhận trên số `TX node=4` duy nhất**, ghép theo boot/seq và chờ các lượt retry cuối kết thúc. `RETRY` và `SKIP` không tính thành report mới. Nếu không có `TX`, ghi kết quả là **N4 chưa phát trong cửa sổ đo**, với PDR để trống. Nếu có `TX` mà Gateway không ghi nhận bản tin nào của N4, ghi `0/số TX` kèm phạm vi đo và tình trạng log Serial. [Đếm và ghép dữ liệu ở Gateway](../Software-Test/gateway.py#L133) · [Giới hạn của `tx_window` trong bảng Excel](../Software-Test/analyze.py#L122)
