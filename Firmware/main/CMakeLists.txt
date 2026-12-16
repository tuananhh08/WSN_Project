idf_component_register(
    SRCS "main.c" "protocol/wsn_protocol.c" "protocol/wsn_transport.c"
         "network/network_manager.c" "sensor/sht40_decode.c"
         "sensor/sensor_sht40.c" "sensor/sensor_task.c"
         "gateway/gateway_serial.c" "zigbee/zigbee_init.c"
    INCLUDE_DIRS "include" "protocol/include" "network/include" "sensor/include"
                 "gateway/include" "zigbee/include"
    REQUIRES esp_driver_i2c esp_driver_gpio esp_timer esp_hw_support esp_pm nvs_flash json
             espressif__esp-zigbee-lib)
