/* Fixture generator uses the actual radio JSON encoder, not a Python copy. */
#include <stdio.h>
#include "wsn_protocol.h"

int main(void)
{
    char json[WSN_JSON_CAPACITY];
    /* v2 with full node-side telemetry: ED N3 behind router 0x1001. */
    wsn_report_t report = {.version = WSN_JSON_V2, .node_id = 3, .boot_id = 7, .seq_num = 17,
        .timestamp = 120000, .temperature = 2650, .status = WSN_STATUS_OK, .period_ms = 10000,
        .has_parent = true, .parent = 0x1001, .has_parent_rssi = true, .parent_rssi = -61,
        .has_parent_lqi = true, .parent_lqi = 200, .has_rtt = true, .rtt_ms = 85, .retx = 2,
        .ack_fail = 1};
    if (!wsn_report_encode(&report, json, sizeof(json))) return 1;
    puts(json);
    /* v2 sensor error, nothing known about the link yet. */
    report = (wsn_report_t){.version = WSN_JSON_V2, .node_id = 3, .boot_id = 7, .seq_num = 18,
        .timestamp = 130000, .status = WSN_STATUS_SENSOR_ERROR, .period_ms = 60000};
    if (!wsn_report_encode(&report, json, sizeof(json))) return 1;
    puts(json);
    /* v1, as sent by node firmware older than the T1-T8 update. */
    report = (wsn_report_t){.version = WSN_JSON_V1, .node_id = 1, .boot_id = 2, .seq_num = 3,
        .timestamp = 4000, .temperature = -125, .status = WSN_STATUS_OK};
    if (!wsn_report_encode(&report, json, sizeof(json))) return 1;
    puts(json);
    return 0;
}
