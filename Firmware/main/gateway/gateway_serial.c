#include "gateway_serial.h"
#include <inttypes.h>
#include <stdio.h>
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"

typedef struct {
    bool is_status, online;
    uint8_t node_id;
    uint16_t source_addr;
    uint64_t received_ms;
    wsn_report_t report;
    wsn_node_t counters;
} serial_item_t;
static QueueHandle_t queue;
static TaskHandle_t serial_task_handle;

void gateway_serial_log_stack_usage(void)
{
    if (serial_task_handle)
        ESP_LOGI("WSN_STACK", "task=serial min_free_bytes=%u",
                 (unsigned)uxTaskGetStackHighWaterMark(serial_task_handle));
}

static void serial_task(void *arg)
{
    (void)arg;
    serial_item_t item;
    char json[WSN_JSON_CAPACITY];
    char line[768];
    for (;;) {
        if (xQueueReceive(queue, &item, portMAX_DELAY) != pdTRUE) continue;
        if (item.is_status) {
            snprintf(line, sizeof(line),
                "{\"type\":\"status\",\"node_id\":%u,\"online\":%s,\"received_ms\":%" PRIu64 "}",
                item.node_id, item.online ? "true" : "false", item.received_ms);
        } else {
            size_t n = wsn_report_encode(&item.report, json, sizeof(json));
            if (!n) continue;
            json[n - 1] = 0; /* Extend the validated object with gateway metadata. */
            int written = snprintf(line, sizeof(line),
                "%s,\"type\":\"data\",\"online\":true,\"source_addr\":%u,"
                "\"received_ms\":%" PRIu64 ",\"rssi\":null,\"lqi\":null,"
                "\"rx_unique\":%" PRIu64 ",\"rx_duplicate\":%" PRIu64 ",\"rx_stale\":%" PRIu64 "}",
                json, item.source_addr, item.received_ms, item.counters.unique_count,
                item.counters.duplicate_count, item.counters.stale_count);
            if (written < 0 || written >= (int)sizeof(line)) continue;
        }
        /* One stdout lock covers the entire record and newline. */
        flockfile(stdout);
        fprintf(stdout, "%s\n", line);
        fflush(stdout);
        funlockfile(stdout);
    }
}

esp_err_t gateway_serial_init(void)
{
    queue = xQueueCreate(16, sizeof(serial_item_t));
    if (!queue) return ESP_ERR_NO_MEM;
    if (xTaskCreate(serial_task, "serial", 4096, NULL, 3, &serial_task_handle) != pdPASS) {
        vQueueDelete(queue); queue = NULL;
        return ESP_ERR_NO_MEM;
    }
    return ESP_OK;
}
esp_err_t gateway_serial_send_data(const wsn_report_t *r, uint16_t source,
                                    uint64_t now, const wsn_node_t *node)
{
    if (!queue || !r || !node) return ESP_ERR_INVALID_ARG;
    serial_item_t item = {.report = *r, .source_addr = source, .received_ms = now, .counters = *node};
    return xQueueSend(queue, &item, 0) == pdTRUE ? ESP_OK : ESP_ERR_NO_MEM;
}
esp_err_t gateway_serial_send_status(uint8_t id, bool online, uint64_t now)
{
    if (!queue) return ESP_ERR_INVALID_STATE;
    serial_item_t item = {.is_status = true, .node_id = id, .online = online, .received_ms = now};
    return xQueueSend(queue, &item, 0) == pdTRUE ? ESP_OK : ESP_ERR_NO_MEM;
}
