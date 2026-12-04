#pragma once
#include "esp_err.h"
#include "wsn_protocol.h"
esp_err_t zigbee_init(void);
/* Copies report to a one-element queue; one active report, delivery asynchronous. */
esp_err_t zigbee_send_sensor_data(const wsn_report_t *report);
bool zigbee_is_joined(void);
