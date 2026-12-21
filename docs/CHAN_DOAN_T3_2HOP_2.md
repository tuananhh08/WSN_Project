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

## Cách xác nhận lần đo lại

1. Dùng chung một Run ID mới cho lần đo và lần xuất. Thu Serial thô Gateway, N1 và N4 trước khi reset N4 để giữ mốc commissioning. `gateway.py` ghi Serial của Gateway vào `Software-Test/logs/<run-id>.jsonl`. Dùng `serial_capture.py --raw` cho N1 và N4. [Hướng dẫn thu log](../Firmware/HUONG_DAN_SU_DUNG_VA_KIEM_THU.md#kiểm-thử-t1t8-trên-bo) · [Công cụ thu Serial](../Firmware/tools/serial_capture.py#L12)
2. Giữ N1 ở vị trí liên lạc được với Gateway. Bắt đầu với N4 gần N1 và ở vị trí khó bắt trực tiếp Gateway. Với lần join mới, mở cửa sổ join khi N1 đã online và đối chiếu `Permit join` trên N1. Ghi lại địa chỉ NWK của cả hai bo từ dòng `Network ready`. [Log khi gia nhập mạng](../Firmware/main/zigbee/zigbee_init.c#L155)
3. Đối chiếu **ba dấu hiệu cho cùng lần chạy**. N4 báo parent là địa chỉ N1. N1 ghi `LINK` với địa chỉ N4 và `relationship=1`. Gateway xuất `type=data`, `node_id=4`, đồng thời N4 ghi `ACK` khớp `boot_id` và `seq_num`. Nếu `route_hops=2` và `relay_addr` khớp N1, dùng chúng để đối chiếu thêm vì Gateway ước lượng tuyến từ bảng mạng và telemetry của node. [Log LINK](../Firmware/main/zigbee/zigbee_init.c#L33) · [Cách Gateway ước lượng tuyến](../Firmware/main/zigbee/zigbee_init.c#L313)

Nếu chỉ còn bản Excel hiện tại, kết luận có thể ghi trong báo cáo là **chặng N1 → Gateway hoạt động trong cửa sổ quan sát, còn tuyến N4 → N1 → Gateway chưa được xác nhận**. Log quyết định là `STEERING`/`TX` tại N4 và `LINK` tại N1, đối chiếu với Serial Gateway của cùng Run ID.
