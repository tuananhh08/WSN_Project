#include "wsn_transport.h"
#include <string.h>

static void put32(uint8_t *p, uint32_t v)
{
    for (unsigned i = 0; i < 4; ++i) p[i] = (uint8_t)(v >> (8 * i));
}
static uint32_t get32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}
void wsn_ack_encode(const wsn_report_t *r, uint8_t out[WSN_ACK_SIZE])
{
    out[0] = WSN_PROTOCOL_VERSION;
    out[1] = r->node_id;
    put32(out + 2, r->boot_id);
    put32(out + 6, r->seq_num);
}
bool wsn_ack_matches(const uint8_t *p, size_t n, const wsn_report_t *r)
{
    return p && r && n == WSN_ACK_SIZE && p[0] == WSN_PROTOCOL_VERSION &&
           p[1] == r->node_id && get32(p + 2) == r->boot_id && get32(p + 6) == r->seq_num;
}
size_t wsn_fragment_encode(const wsn_report_t *r, const char *json, size_t n, uint8_t index, uint8_t *out)
{
    if (!wsn_report_valid(r) || !json || !out || !n || n >= WSN_JSON_CAPACITY) return 0;
    size_t count = (n + WSN_FRAGMENT_BYTES - 1) / WSN_FRAGMENT_BYTES;
    if (index >= count) return 0;
    wsn_ack_encode(r, out);
    out[10] = index;
    out[11] = (uint8_t)count;
    size_t offset = index * WSN_FRAGMENT_BYTES;
    size_t chunk = n - offset;
    if (chunk > WSN_FRAGMENT_BYTES) chunk = WSN_FRAGMENT_BYTES;
    memcpy(out + WSN_FRAGMENT_HEADER, json + offset, chunk);
    return WSN_FRAGMENT_HEADER + chunk;
}

int wsn_fragment_accept(wsn_assembly_t *s, uint16_t src, const uint8_t *p, size_t n,
                        uint64_t now, uint32_t timeout, wsn_report_t *out)
{
    if (!s || !p || !out || n <= WSN_FRAGMENT_HEADER || n > WSN_FRAME_CAPACITY ||
        p[0] != WSN_PROTOCOL_VERSION || !p[1] || p[1] > WSN_MAX_NODES || !get32(p + 2)) return -1;
    uint8_t index = p[10], count = p[11];
    size_t chunk = n - WSN_FRAGMENT_HEADER;
    size_t offset = index * WSN_FRAGMENT_BYTES;
    if (!count || count > WSN_MAX_FRAGMENTS || index >= count ||
        (index + 1 < count && chunk != WSN_FRAGMENT_BYTES) || offset + chunk >= WSN_JSON_CAPACITY) return -1;
    uint32_t boot = get32(p + 2), seq = get32(p + 6);
    if (s->active && now - s->started_ms >= timeout) s->active = false;
    if (!s->active || s->boot_id != boot || s->seq_num != seq || s->source_addr != src) {
        *s = (wsn_assembly_t){.active = true, .source_addr = src, .boot_id = boot,
            .seq_num = seq, .node_id = p[1], .count = count, .started_ms = now};
    }
    if (s->node_id != p[1] || s->count != count) return -1;
    if (s->received & (1U << index)) {
        if ((index + 1 == count && s->length != offset + chunk) ||
            memcmp(s->json + offset, p + WSN_FRAGMENT_HEADER, chunk)) return -1;
    } else {
        memcpy(s->json + offset, p + WSN_FRAGMENT_HEADER, chunk);
        s->received |= (uint16_t)(1U << index);
        if (index + 1 == count) s->length = offset + chunk;
    }
    if (s->received != (1U << count) - 1) return 0;
    bool valid = wsn_report_decode(s->json, s->length, out) &&
        out->node_id == s->node_id && out->boot_id == boot && out->seq_num == seq;
    s->active = false;
    return valid ? 1 : -1;
}
