#include "sensor_task.h"
#include "sensor_sht40.h"
#include "wsn_config.h"
#include "zigbee_init.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "nvs.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static uint32_t boot_id;
static uint64_t now_ms(void) { return (uint64_t)esp_timer_get_time() / 1000; }

static void sensor_task(void *arg)
{
    (void)arg;
    /* Link/ACK fields are filled by the transport just before sending. */
    wsn_report_t latest = {.version = WSN_JSON_V2, .node_id = CONFIG_WSN_NODE_ID, .boot_id = boot_id,
                           .status = WSN_STATUS_SENSOR_ERROR, .period_ms = CONFIG_WSN_REPORT_INTERVAL_MS};
    bool ready = false;
    uint64_t next_sample = 0, next_report = now_ms() + CONFIG_WSN_REPORT_INTERVAL_MS;
    for (;;) {
        uint64_t now = now_ms();
        if (now >= next_sample) {
            esp_err_t err = ready ? ESP_OK : sensor_sht40_init();
            ready = err == ESP_OK;
            uint16_t humidity;
            if (ready) err = sensor_sht40_read(&latest.temperature, &humidity);
            if (err == ESP_OK && (latest.temperature < -4000 || latest.temperature > 12500))
                err = ESP_ERR_INVALID_RESPONSE;
            latest.timestamp = now_ms();
            if (err == ESP_OK) {
                latest.status = WSN_STATUS_OK;
            } else {
                latest.status = WSN_STATUS_SENSOR_ERROR;
                ready = false;
                ESP_LOGW("SENSOR", "SHT40 sample invalid: %s", esp_err_to_name(err));
            }
            next_sample = now + CONFIG_WSN_SAMPLE_INTERVAL_MS;
        }
        if (now >= next_report) {
            /* No sequence increment while disconnected or queue occupied. */
            esp_err_t sent = zigbee_send_sensor_data(&latest);
            if (sent == ESP_OK) latest.seq_num++;
            else ESP_LOGW("SENSOR", "SKIP report: %s (previous report still pending or not joined)",
                          esp_err_to_name(sent));
            next_report = now + CONFIG_WSN_REPORT_INTERVAL_MS;
        }
        /* Block until the next deadline instead of polling, so a sleepy End
         * Device can stay in light sleep between samples. */
        uint64_t next = next_sample < next_report ? next_sample : next_report;
        uint64_t after = now_ms();
        vTaskDelay(pdMS_TO_TICKS(next > after ? next - after : 1) + 1);
    }
}

esp_err_t sensor_task_start(void)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open("wsn", NVS_READWRITE, &handle);
    if (err != ESP_OK) return err;
    err = nvs_get_u32(handle, "boot_id", &boot_id);
    /* After erase-flash, start from a random value so (boot_id, seq_num) of the
     * new session does not repeat keys already stored on the PC for this run. */
    if (err == ESP_ERR_NVS_NOT_FOUND) { boot_id = esp_random(); err = ESP_OK; }
    if (err == ESP_OK) {
        if (++boot_id == 0) boot_id = 1;
        err = nvs_set_u32(handle, "boot_id", boot_id);
    }
    if (err == ESP_OK) err = nvs_commit(handle);
    nvs_close(handle);
    if (err != ESP_OK) return err;
    return xTaskCreate(sensor_task, "sensor", 4096, NULL, 4, NULL) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}
