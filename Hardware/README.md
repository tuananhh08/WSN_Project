# Checklist phần cứng WSN — cập nhật 07/12/2026

Chưa có schematic/PCB trong thư mục này; checklist không xác nhận phần cứng đã hoàn thành. [Kết quả review firmware](../Firmware/REVIEW_2026-12-07.md).

- **Module:** mặc định firmware dùng flash 4 MB, partition kết thúc ở `0x221000`. Chốt mã module thực tế trong BOM; kiểm cả footprint, antenna keep-out và pinout. Dùng N8 không bắt buộc tận dụng toàn bộ 8 MB; build cũ cần kiểm sdkconfig từng node.
- **Sensor:** ưu tiên ghi đầy đủ mã mua hàng. SHT40-AD1B có địa chỉ `0x44`; BD1B `0x45`; CD1B `0x46`. Menuconfig `WSN_SHT40_I2C_ADDRESS` phải khớp IC; không đổi được địa chỉ silicon bằng firmware. [Datasheet Sensirion](https://storage.googleapis.com/com-sensirion-headless-stage/documents/33FD6951/6A7C10A0/HT_DS_Datasheet_SHT4x_V7.3.pdf).
- **I²C:** SDA GPIO6, SCL GPIO7, 100 kHz. Đặt footprint pull-up ngoài lên 3,3 V cho cả hai đường; 4,7 kΩ là điểm bắt đầu, xác nhận rise time theo điện dung bus. Tính cả pull-up có sẵn trên breakout; không trông vào pull-up nội. [Hướng dẫn I²C](https://docs.espressif.com/projects/esp-idf/en/release-v5.4/esp32c6/api-reference/peripherals/i2c.html).
- **Chân:** lưu ý strap GPIO4/5/8/9/15, native USB GPIO12/13, BOOT/RESET và đầu debug. Kiểm xung đột với board đang dùng trước khi đổi GPIO. [Datasheet ESP32-C6](https://www.espressif.com/sites/default/files/documentation/esp32-c6_datasheet_en.pdf).
- **Nguồn SHT40:** 3,3 V, GND chung, tụ decoupling gần IC theo datasheet; xét bố trí tránh tự gia nhiệt từ MCU/LDO.
- **GW/N1/N2:** nguồn ổn định, đáp ứng dòng đỉnh RF. N1/N2 là Router luôn sẵn sàng chuyển tiếp.
- **N3/N4:** ED hiện luôn thức. PCB dùng pin 18650 cần mạch sạc/bảo vệ phù hợp, LDO đủ dòng đỉnh, dropout và Iq phù hợp, điểm đo dòng để tách ảnh hưởng LED/USB/regulator. Chưa cam kết thời lượng pin.
- **Sleepy ED:** là hạng mục firmware chưa triển khai; cần đo baseline rồi kiểm PM/tickless/sleep, RX-off, polling parent, ACK timeout và hoạt động sau mất Router. Chốt ngân sách dòng trước chọn LDO; không chỉ dựa vào cờ PM.

Trước đặt PCB: ghi mã BOM, giá trị pull-up, pin mapping, sơ đồ nguồn và kết quả review vào đây. Trước công bố kết quả: đo trên bo và lưu raw log, cấu hình build và phương pháp đo.
