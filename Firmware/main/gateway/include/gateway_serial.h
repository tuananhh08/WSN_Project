#pragma once
#include "esp_err.h"
#include "wsn_protocol.h"
#include "network_manager.h"
esp_err_t gateway_serial_init(void);
/* ESP-IDF reports the minimum free stack in bytes; diagnostic log, not JSON. */
void gateway_serial_log_stack_usage(void);
/* Nonblocking queue, copied values. ESP_ERR_NO_MEM means serial backpressure. */
esp_err_t gateway_serial_send_data(const wsn_report_t *report, uint16_t source_addr,
                                    uint64_t received_ms, const wsn_node_t *node);
esp_err_t gateway_serial_send_status(uint8_t node_id, bool online, uint64_t now_ms);
