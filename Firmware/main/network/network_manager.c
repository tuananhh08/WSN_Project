#include "network_manager.h"

/* RFC1982-style serial arithmetic: differences must be less than 2^31. */
static bool newer(uint32_t a, uint32_t b)
{
    uint32_t distance = a - b;
    return distance != 0 && distance < UINT32_C(0x80000000);
}

wsn_rx_result_t network_manager_update(wsn_network_t *net, const wsn_report_t *r,
                                       uint64_t now, bool *became_online)
{
    if (became_online) *became_online = false;
    if (!net || !wsn_report_valid(r)) return WSN_RX_INVALID;
    wsn_node_t *node = &net->nodes[r->node_id - 1];
    /* An older boot_id is stale only while the node is still online. Once the
     * node has timed out, accept any boot_id: erase-flash resets the NVS boot
     * counter, and the gateway must not reject that node until it reboots. */
    if (node->seen && node->online && r->boot_id != node->boot_id &&
        !newer(r->boot_id, node->boot_id)) {
        node->stale_count++;
        return WSN_RX_STALE;
    }
    if (!node->seen || r->boot_id != node->boot_id) {
        /* Counters are per source boot session, not a lifetime PDR denominator. */
        bool was_online = node->online;
        uint32_t period = node->period_ms;
        *node = (wsn_node_t){.seen = true, .online = was_online, .boot_id = r->boot_id,
                             .highest_seq = r->seq_num, .window = 1, .period_ms = period};
    } else if (newer(r->seq_num, node->highest_seq)) {
        uint32_t distance = r->seq_num - node->highest_seq;
        node->window = distance >= 64 ? 1 : (node->window << distance) | 1;
        node->highest_seq = r->seq_num;
    } else {
        uint32_t age = node->highest_seq - r->seq_num;
        if (age >= 64) {
            node->stale_count++;
            return WSN_RX_STALE;
        }
        uint64_t bit = UINT64_C(1) << age;
        if (node->window & bit) {
            node->duplicate_count++;
            return WSN_RX_DUPLICATE;
        }
        node->window |= bit;
    }
    if (became_online) *became_online = !node->online;
    node->online = true;
    node->last_seen_ms = now;
    node->unique_count++;
    if (r->version == WSN_JSON_V2) node->period_ms = r->period_ms;
    return WSN_RX_NEW;
}

uint32_t network_manager_timeout(const wsn_node_t *node, uint32_t minimum)
{
    if (!node || !node->period_ms) return minimum;
    uint64_t stretched = (uint64_t)node->period_ms * 3 + 5000;
    return stretched > minimum ? (uint32_t)stretched : minimum;
}

uint8_t network_manager_expire(wsn_network_t *net, uint64_t now, uint32_t timeout)
{
    if (!net) return 0;
    uint8_t mask = 0;
    for (unsigned i = 0; i < WSN_MAX_NODES; ++i) {
        wsn_node_t *n = &net->nodes[i];
        if (n->online && now - n->last_seen_ms >= network_manager_timeout(n, timeout)) {
            n->online = false;
            mask |= (uint8_t)(1U << i);
        }
    }
    return mask;
}
