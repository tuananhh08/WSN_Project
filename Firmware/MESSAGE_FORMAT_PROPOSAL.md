# Contract Serial v1 — phương án A đã được duyệt

Ngày cập nhật: **07/12/2026**. Người dùng đã **duyệt phương án A** trong chat. Receiver, SQLite, Dashboard và demo đã triển khai theo quyết định này; JSON qua sóng và output Serial firmware giữ nguyên. Các phần 1–3 dưới đây lưu **khác biệt trước khi sửa**, không mô tả parser Python mới. Nguồn hiện tại: [protocol Python](../Software-Test/protocol.py), [receiver](../Software-Test/gateway.py), [Dashboard](../Software-Test/dashboard.py), [encoder C](main/protocol/wsn_protocol.c).

## 1. Ba lớp dữ liệu cần phân biệt

- **Qua Zigbee:** JSON v1 đúng 10 trường, được chia thành các fragment có header nhị phân. Decoder C chỉ nhận schema này.
- **GW → PC:** GW thêm metadata vào report thành record `type=data`; ngoài ra phát record `type=status` riêng. Không đưa nguyên record Serial trở lại decoder 10 trường.
- **Trong PC:** receiver hiện nhận schema khác và lưu SQLite. Có thể chuyển đổi tại biên nhận mà không đổi schema qua sóng.

## 2. Ví dụ hiện tại, cùng một phép đo minh họa

Firmware GW xuất:

```json
{"v":1,"node_id":3,"boot_id":7,"seq_num":17,"timestamp":120000,"temperature":26.50,"status":"ok","hop_count":null,"source_id":3,"destination_id":0,"type":"data","online":true,"source_addr":31424,"received_ms":121000,"rssi":null,"lqi":null,"rx_unique":18,"rx_duplicate":0,"rx_stale":0}
```

Software-Test hiện chấp nhận:

```json
{"node_id":"N3","boot_id":"7","seq":17,"temp_c":26.5,"node_uptime_ms":120000,"route_hops":null,"relay_id":null,"rssi":null,"rtt_ms":null}
```

Firmware còn xuất trạng thái, ví dụ:

```json
{"type":"status","node_id":3,"online":false,"received_ms":156000}
```

Các giá trị trên là ví dụ, không phải số đo RF. Parser Python hiện từ chối cả record data và status của firmware vì `node_id` không thuộc các chuỗi `N1..N4`. Đổi riêng Node ID vẫn chưa đủ: còn thiếu `seq` và `temp_c` mà parser yêu cầu.

## 3. Khác biệt chi tiết

1. **ID node:** firmware dùng integer `1..4`; PC dùng string `N1..N4`. GW là `0` trên firmware; không phải sensor trong DB.
2. **Version và loại record:** firmware data có `v=1`, `type=data`; status chưa có `v`. PC chưa phân nhánh theo `type` hoặc kiểm tra `v`, coi mọi object là phép đo.
3. **Sequence:** `seq_num` uint32 (có thể bắt đầu 0 và wrap) đối lập `seq` integer không âm, chưa giới hạn trên ở PC.
4. **Boot:** firmware bắt buộc `boot_id` uint32 khác 0, lưu counter qua NVS; PC chuyển bất kỳ giá trị nào thành chuỗi và mặc định `UNKNOWN` khi thiếu. Ví dụ `B001`/`DEMO_B01` là ID mô phỏng, không do firmware phát.
5. **Nhiệt độ:** `temperature` °C đối lập `temp_c` °C. Firmware cho phép `null` khi `status=sensor_error`; parser PC luôn đòi số hữu hạn trong [-40,125], cột DB `temp_c` còn là `NOT NULL`.
6. **Trạng thái:** firmware phân biệt lỗi cảm biến và mất kết nối. `sensor_error` vẫn là report nhận thành công và node vẫn Online. PC chưa lưu trạng thái cảm biến, chưa nhận sự kiện Online/Offline từ GW.
7. **Thời gian:** `timestamp` là uptime lúc lấy mẫu (ms), tương ứng `node_uptime_ms`; `received_ms` là uptime của GW lúc nhận; `received_at` do PC tạo là UTC. Hai uptime thuộc hai đồng hồ khác nhau, không được trừ để tính độ trễ một chiều/RTT.
8. **Tuyến:** firmware `hop_count=null`; PC `route_hops` có thể null hoặc số >=1. Firmware có `source_id`, `destination_id`, `source_addr` (địa chỉ NWK của nguồn gốc report), chưa có `relay_id`. Không được coi `source_addr` là Router chặng cuối hay tự gán tuyến theo Node ID.
9. **RSSI/LQI:** firmware Serial hiện đều null; PC nhận `rssi` tùy chọn, chưa lưu `lqi`. Header ZCL của component **1.6.8 đã tải** có `info.header.rssi`, không có `header.lqi`. RSSI đó là thông tin của frame nhận tại GW, không phải chất lượng toàn tuyến.
10. **RTT:** PC có `rtt_ms` tùy chọn; firmware chỉ ghi RTT tại node gửi khi nhận ACK, không có trong data GW. Không thể điền từ `received_ms - timestamp`.
11. **Bộ đếm:** firmware có `rx_unique`, `rx_duplicate`, `rx_stale`; PC chưa lưu. Các counter GW là trạng thái RAM, không tự tương đương tổng TX ở sensor.
12. **Độ chặt parser:** C bắt đúng 10 trường ở lớp qua sóng, loại key trùng/nested/extra; PC cho phép trường dư, chưa kiểm tra key trùng/version. Ràng buộc của hai lớp không giống nhau.
13. **Topology trong demo:** firmware/README dùng N1,N2 Router và N3,N4 ED. Demo/Dashboard hiện ghi N1 ED, N4 Router, cho N1 đi qua N2 rồi N4 khi failover. N4 không thể relay khi chạy profile ED hiện tại.
14. **Online/PDR:** GW timeout mặc định 35 s, Dashboard suy Online từ 2,5 × period (mặc định 25 s). PDR Dashboard suy mẫu số từ min/max sequence nhận được, bỏ sót mất gói ở hai đầu cửa sổ và chưa xử lý wrap; đây không phải PDR thực nghiệm dựa trên TX log.

## 4. Phương án A đã duyệt: lấy Serial firmware v1 làm chuẩn

Giữ nguyên JSON qua sóng và output Serial hiện tại. Điều chỉnh Software-Test theo contract đã có; không cần nâng `v` chỉ để đổi tên cột nội bộ của Python.

### Quy tắc nhận và chuyển đổi

- Data bắt buộc `type=data`, `v=1`, các ID/sequence/temperature/status hợp lệ. Status nhận theo đúng 4 trường hiện có (`type`, `node_id`, `online`, `received_ms`); **không tự thêm `v` vào status trong đợt này**. Tách validator Serial khỏi decoder JSON qua sóng.
- Ánh xạ `node_id:3 → N3`, `boot_id:7 → "7"`, `seq_num → seq`, `temperature → temp_c`, `timestamp → node_uptime_ms`, `hop_count → route_hops`. Giữ nguyên ý nghĩa và null.
- Lưu thêm version, status, source/destination/address, thời gian GW, LQI và counters để tra cứu. `relay_id` và `rtt_ms` để null trên dữ liệu thật khi chưa có nguồn đo đáng tin cậy.
- Tạo migration SQLite có backup; cho phép nhiệt độ null, giữ dữ liệu cũ và khóa chống trùng theo `(run_id,node_id,boot_id,seq)`. Tách status events khỏi packets; không tăng bộ đếm nhận phép đo cho event status.
- Dashboard hiện “Lỗi cảm biến” thay vì coi là Offline hoặc biến null thành 0 °C. Dùng status GW kết hợp timeout nhận trên PC để tránh Online mãi khi USB/GW ngừng hoạt động. Cấu hình timeout phải theo chu kỳ report thực tế.
- Sửa demo và nhãn vai trò về N1/N2 Router, N3/N4 ED. Failover mô phỏng N4 mất N2 rồi rejoin qua N1; phải ghi là dữ liệu giả lập, không chứng minh firmware đã làm được.
- Đánh dấu phép tính min/max sequence là ước lượng khoảng sequence, không công bố là PDR thực nghiệm. PDR chính thức cần cửa sổ đo và TX log; report `sensor_error` vẫn được tính là nhận qua mạng.
- Giữ khả năng đọc DB cũ sau migration; định dạng đầu vào legacy chỉ qua chế độ chọn rõ ràng, không tự đoán rồi nhận lẫn hai schema trong một lần chạy.

### Kiểm chứng sau khi được duyệt

Test tích hợp bằng dòng do encoder C thực sự sinh ra, kiểm data hợp lệ, lỗi cảm biến, status, sai version/kiểu/range, key trùng, duplicate/reboot/wrap, log console xen JSON, JSON bị chia qua các lần đọc Serial, migration DB và Dashboard hiển thị null. Kiểm tra demo không dùng ED làm Router. Giữ raw log và thời gian PC để truy vết.

## 5. Các thay đổi chưa nằm trong phương án A

- **RSSI từng report:** đề xuất sau khi duyệt semantics: dùng RSSI của fragment làm hoàn tất việc ráp report, chặng nhận cuối tại GW; không gọi là RSSI nguồn hay RSSI trung bình toàn tuyến. LQI giữ null khi callback không cung cấp. Cần test trên bo/sniffer để xác minh metadata SDK.
- **Topology telemetry v2:** nếu bổ sung `parent_addr`, `network_depth` hoặc đổi null thành số đo hop, thiết kế schema version mới. Depth không thay thế hop_count. Giữ riêng version transport/Serial nếu sau này tách hai lớp.
- **Payload nhị phân:** là thay đổi transport qua sóng; cần chốt byte order, độ rộng timestamp/counters, status, version và kiểm thử encode/decode/reassembly/ACK. Không cam kết vừa 20 byte nếu chưa tính các trường bắt buộc. GW vẫn có thể xuất JSON, không buộc Dashboard đọc binary.
- **Phương án B:** đổi firmware sang schema PC cũ. Không khuyến nghị vì schema PC chưa thể diễn đạt đầy đủ lỗi cảm biến/status/metadata và topology demo còn lệch; vẫn phải sửa PC đáng kể.

**Quyết định đã thực hiện:** A. Schema mặc định `firmware-v1`; đầu vào cũ qua `--schema legacy`. Migration tự backup DB trên đĩa, giữ dữ liệu cũ; counters uint64 và uptime GW lưu TEXT thập phân để tránh mất độ chính xác trong SQLite. Bộ kiểm thử gồm parser/storage/Serial, encoder C và 4 kịch bản Streamlit. Test encoder C dùng report thật từ `wsn_report_encode`, envelope GW được harness bổ sung; chưa thay thế test Serial trên bo.
