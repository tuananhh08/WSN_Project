#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define WSN_MAX_NODES 4
#define WSN_JSON_CAPACITY 384
/* Fragment/ACK framing version; unchanged by the JSON schema version below. */
#define WSN_PROTOCOL_VERSION 1
/* Radio JSON schema: v1 = 10 fields, v2 = v1 + node-side link/ACK telemetry. */
#define WSN_JSON_V1 1
#define WSN_JSON_V2 2
#define WSN_PERIOD_MIN_MS 1000
#define WSN_PERIOD_MAX_MS 3600000

typedef enum { WSN_STATUS_OK, WSN_STATUS_SENSOR_ERROR } wsn_status_t;
/* RAM model only; never cast or memcpy this struct onto the wire.
 * Every has_* flag false (zero-initialised) means "unknown" -> JSON null. */
typedef struct {
    uint8_t version;     /* WSN_JSON_V1 or WSN_JSON_V2 */
    uint8_t node_id;
    uint32_t boot_id;
    uint32_t seq_num;
    uint64_t timestamp; /* sample uptime in ms, NOT Unix time */
    int16_t temperature; /* centidegrees C; ignored on sensor_error */
    wsn_status_t status;
    /* v2 only: measured by the source node itself. */
    uint32_t period_ms;  /* configured report period */
    bool has_parent;     /* next hop of the source: ED parent / router next hop */
    uint16_t parent;     /* short address, 0x0000 = gateway */
    bool has_parent_rssi;
    int8_t parent_rssi;  /* dBm, from the source's neighbor table */
    bool has_parent_lqi;
    uint8_t parent_lqi;
    bool has_rtt;
    uint32_t rtt_ms;     /* RTT of the most recent acknowledged report, same clock */
    uint32_t retx;       /* retransmissions since boot */
    uint32_t ack_fail;   /* reports given up after all retries, since boot */
} wsn_report_t;

bool wsn_report_valid(const wsn_report_t *report);
/* Full JSON including source/destination, unknown hop_count=null. */
size_t wsn_report_encode(const wsn_report_t *report, char *out, size_t capacity);
/* Accepts both v1 and v2; out->version tells which one was received. */
bool wsn_report_decode(const char *json, size_t length, wsn_report_t *out);
