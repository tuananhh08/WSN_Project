#pragma once
#include "wsn_protocol.h"

#define WSN_FRAGMENT_BYTES 40
#define WSN_FRAGMENT_HEADER 12
#define WSN_FRAME_CAPACITY (WSN_FRAGMENT_HEADER + WSN_FRAGMENT_BYTES)
#define WSN_MAX_FRAGMENTS ((WSN_JSON_CAPACITY - 1 + WSN_FRAGMENT_BYTES - 1) / WSN_FRAGMENT_BYTES)
#define WSN_ACK_SIZE 10

typedef struct {
    bool active;
    uint16_t source_addr;
    uint32_t boot_id, seq_num;
    uint8_t node_id, count;
    uint16_t received;
    uint64_t started_ms;
    size_t length;
    char json[WSN_JSON_CAPACITY];
} wsn_assembly_t;

size_t wsn_fragment_encode(const wsn_report_t *report, const char *json, size_t length,
                           uint8_t index, uint8_t *out);
/* -1 invalid, 0 waiting, 1 complete. Call only from one owner task. */
int wsn_fragment_accept(wsn_assembly_t *slot, uint16_t source_addr,
                        const uint8_t *frame, size_t length, uint64_t now_ms,
                        uint32_t timeout_ms, wsn_report_t *out);
void wsn_ack_encode(const wsn_report_t *report, uint8_t out[WSN_ACK_SIZE]);
bool wsn_ack_matches(const uint8_t *frame, size_t length, const wsn_report_t *report);
