#pragma once
#include <stdbool.h>
#include <stdint.h>
/* Validate both CRCs before touching output. Temperature in centidegrees C. */
bool sht40_decode(const uint8_t frame[6], int16_t *temperature, uint16_t *humidity);
