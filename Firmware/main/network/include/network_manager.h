#pragma once
#include "wsn_protocol.h"

typedef struct {
    bool seen, online;
    uint32_t boot_id, highest_seq;
    uint64_t window, last_seen_ms;
    uint64_t unique_count, duplicate_count, stale_count;
    uint32_t period_ms; /* last report period announced by a v2 report, 0 = unknown */
} wsn_node_t;
typedef struct { wsn_node_t nodes[WSN_MAX_NODES]; } wsn_network_t;
typedef enum { WSN_RX_INVALID, WSN_RX_NEW, WSN_RX_DUPLICATE, WSN_RX_STALE } wsn_rx_result_t;

/* Pure state machine. Caller owns all access; no task or timer hidden here. */
wsn_rx_result_t network_manager_update(wsn_network_t *network, const wsn_report_t *report,
                                       uint64_t now_ms, bool *became_online);
/* Offline timeout applied to one node: the configured minimum, stretched to
 * 3 report periods + 5 s for nodes announcing a longer period (T7 runs). */
uint32_t network_manager_timeout(const wsn_node_t *node, uint32_t minimum_ms);
/* Bit n means node (n+1) transitioned to offline, emitted once. */
uint8_t network_manager_expire(wsn_network_t *network, uint64_t now_ms, uint32_t timeout_ms);
