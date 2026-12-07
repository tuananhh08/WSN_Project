/* Fixture generator uses the actual radio JSON encoder, not a Python copy. */
#include <stdio.h>
#include "wsn_protocol.h"

int main(void)
{
    wsn_report_t report = {.node_id = 3, .boot_id = 7, .seq_num = 17,
        .timestamp = 120000, .temperature = 2650, .status = WSN_STATUS_OK};
    char json[WSN_JSON_CAPACITY];
    if (!wsn_report_encode(&report, json, sizeof(json))) return 1;
    puts(json);
    report.seq_num++;
    report.status = WSN_STATUS_SENSOR_ERROR;
    if (!wsn_report_encode(&report, json, sizeof(json))) return 1;
    puts(json);
    return 0;
}
