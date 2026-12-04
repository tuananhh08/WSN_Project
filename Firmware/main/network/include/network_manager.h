#pragma once
#include "wsn_protocol.h"

typedef struct {
    bool seen, online;
    uint32_t boot_id, highest_seq;
    uint64_t window, last_seen_ms;
    uint64_t unique_count, duplicate_count, stale_count;
} wsn_node_t;
typedef struct { wsn_node_t nodes[WSN_MAX_NODES]; } wsn_network_t;
typedef enum { WSN_RX_INVALID, WSN_RX_NEW, WSN_RX_DUPLICATE, WSN_RX_STALE } wsn_rx_result_t;

/* Pure state machine. Caller owns all access; no task or timer hidden here. */
wsn_rx_result_t network_manager_update(wsn_network_t *network, const wsn_report_t *report,
                                       uint64_t now_ms, bool *became_online);
/* Bit n means node (n+1) transitioned to offline, emitted once. */
uint8_t network_manager_expire(wsn_network_t *network, uint64_t now_ms, uint32_t timeout_ms);
