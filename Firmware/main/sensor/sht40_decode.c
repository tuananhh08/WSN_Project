#include "sht40_decode.h"

static uint8_t crc8(const uint8_t *p)
{
    uint8_t crc = 0xff;
    for (unsigned i = 0; i < 2; ++i) {
        crc ^= p[i];
        for (unsigned bit = 0; bit < 8; ++bit)
            crc = (uint8_t)((crc & 0x80) ? (crc << 1) ^ 0x31 : crc << 1);
    }
    return crc;
}
bool sht40_decode(const uint8_t p[6], int16_t *temperature, uint16_t *humidity)
{
    if (!p || !temperature || !humidity || crc8(p) != p[2] || crc8(p + 3) != p[5]) return false;
    uint32_t t = (uint32_t)p[0] << 8 | p[1];
    uint32_t h = (uint32_t)p[3] << 8 | p[4];
    int32_t tc = -4500 + (int32_t)((17500 * t + 32767) / 65535);
    int32_t rh = -600 + (int32_t)((12500 * h + 32767) / 65535);
    *temperature = (int16_t)tc;
    *humidity = (uint16_t)(rh < 0 ? 0 : rh > 10000 ? 10000 : rh);
    return true;
}
