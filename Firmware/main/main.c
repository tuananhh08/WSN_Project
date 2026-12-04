#include "esp_log.h"
#include "nvs_flash.h"
#include "wsn_config.h"
#include "zigbee_init.h"
#include "sensor_task.h"
#include "gateway_serial.h"

void app_main(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    ESP_LOGI("WSN", "role=%d node=%d channel=%d; JSON protocol v1",
             WSN_DEVICE_ROLE, CONFIG_WSN_NODE_ID, CONFIG_WSN_ZIGBEE_CHANNEL);
#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR
    ESP_ERROR_CHECK(gateway_serial_init());
#endif
    ESP_ERROR_CHECK(zigbee_init());
#if WSN_DEVICE_ROLE != WSN_ROLE_COORDINATOR
    ESP_ERROR_CHECK(sensor_task_start());
#endif
}
