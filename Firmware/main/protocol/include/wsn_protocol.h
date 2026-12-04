#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define WSN_MAX_NODES 4
#define WSN_JSON_CAPACITY 384
#define WSN_PROTOCOL_VERSION 1

typedef enum { WSN_STATUS_OK, WSN_STATUS_SENSOR_ERROR } wsn_status_t;
/* RAM model only; never cast or memcpy this struct onto the wire. */
typedef struct {
    uint8_t node_id;
    uint32_t boot_id;
    uint32_t seq_num;
    uint64_t timestamp; /* sample uptime in ms, NOT Unix time */
    int16_t temperature; /* centidegrees C; ignored on sensor_error */
    wsn_status_t status;
} wsn_report_t;

bool wsn_report_valid(const wsn_report_t *report);
/* Full JSON including source/destination, unknown hop_count=null. */
size_t wsn_report_encode(const wsn_report_t *report, char *out, size_t capacity);
bool wsn_report_decode(const char *json, size_t length, wsn_report_t *out);
