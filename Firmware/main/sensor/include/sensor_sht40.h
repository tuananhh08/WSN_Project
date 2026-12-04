#pragma once
#include <stdint.h>
#include "esp_err.h"
/* Owned exclusively by sensor_task. Safe to retry init after a disconnected sensor. */
esp_err_t sensor_sht40_init(void);
esp_err_t sensor_sht40_read(int16_t *temperature, uint16_t *humidity);
void sensor_sht40_deinit(void);
