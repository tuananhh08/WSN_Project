#pragma once
#include "esp_err.h"
#include "wsn_protocol.h"
#include "network_manager.h"

/* Gateway-side observations for one report; every field may be unknown. */
typedef struct {
    bool has_rssi;
    int8_t rssi;       /* dBm of the last-hop frame that completed the report */
    int16_t lqi;       /* last-hop LQI from the neighbor table, -1 if unknown */
    uint8_t hops;      /* estimated hops from the GW route table, 0 if unknown */
    int32_t relay;     /* last-hop short address (0 = direct), -1 if unknown */
} wsn_link_t;

esp_err_t gateway_serial_init(void);
/* ESP-IDF reports the minimum free stack in bytes; diagnostic log, not JSON. */
void gateway_serial_log_stack_usage(void);
/* Nonblocking queue, copied values. ESP_ERR_NO_MEM means serial backpressure. */
esp_err_t gateway_serial_send_data(const wsn_report_t *report, uint16_t source_addr,
                                    uint64_t received_ms, const wsn_node_t *node,
                                    const wsn_link_t *link);
esp_err_t gateway_serial_send_status(uint8_t node_id, bool online, uint64_t now_ms);
