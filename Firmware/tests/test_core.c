#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "wsn_protocol.h"
#include "wsn_transport.h"
#include "network_manager.h"
#include "sht40_decode.h"

static wsn_report_t sample(void)
{
    return (wsn_report_t){.version = WSN_JSON_V2, .node_id = 1, .boot_id = 1, .seq_num = 0,
        .timestamp = 5000, .temperature = 2550, .status = WSN_STATUS_OK, .period_ms = 10000};
}
static void test_json(void)
{
    char json[WSN_JSON_CAPACITY];
    wsn_report_t a = sample(), b = {0};
    a.boot_id = UINT32_MAX;
    a.seq_num = UINT32_MAX;
    a.timestamp = UINT64_C(9007199254740991);
    const int16_t values[] = {-4000, -1, 0, 2550, 12500};
    for (unsigned i = 0; i < sizeof(values) / sizeof(values[0]); ++i) {
        a.temperature = values[i];
        size_t n = wsn_report_encode(&a, json, sizeof(json));
        assert(n && n < WSN_JSON_CAPACITY);
        assert(wsn_report_decode(json, n, &b));
        assert(b.temperature == a.temperature && b.boot_id == a.boot_id &&
               b.seq_num == a.seq_num && b.timestamp == a.timestamp);
        assert(!wsn_report_decode(json, n - 1, &b));
        assert(!wsn_report_decode(json, n + 1, &b)); /* embedded NUL */
        json[n] = 'x';
        assert(!wsn_report_decode(json, n + 1, &b));
    }
    a.status = WSN_STATUS_SENSOR_ERROR;
    size_t n = wsn_report_encode(&a, json, sizeof(json));
    assert(strstr(json, "\"temperature\":null"));
    assert(wsn_report_decode(json, n, &b) && b.status == WSN_STATUS_SENSOR_ERROR);
    assert(!wsn_report_encode(&a, json, 8));
    a.node_id = 0;
    assert(!wsn_report_encode(&a, json, sizeof(json)));
    a = sample();
    n = wsn_report_encode(&a, json, sizeof(json));
    char bad[WSN_JSON_CAPACITY];
    strcpy(bad, json);
    strstr(bad, "\"v\":2")[4] = '1'; /* v1 marker on a 17-field object */
    assert(!wsn_report_decode(bad, n, &b));
    strcpy(bad, json);
    strstr(bad, "\"source_id\":1")[12] = '2';
    assert(!wsn_report_decode(bad, n, &b));
    snprintf(bad, sizeof(bad), "%.*s,\"node_id\":1}", (int)n - 1, json);
    assert(!wsn_report_decode(bad, strlen(bad), &b));
    assert(!wsn_report_decode("{\"v\":{}}", 8, &b));
    assert(!wsn_report_decode(NULL, 5, &b));
    puts("PASS JSON: boundaries, errors, truncation, extra bytes, duplicate keys");
}

static void test_json_v2_telemetry(void)
{
    char json[WSN_JSON_CAPACITY];
    wsn_report_t a = sample(), b;
    /* Unknown telemetry is null and decodes back to unknown. */
    size_t n = wsn_report_encode(&a, json, sizeof(json));
    assert(strstr(json, "\"parent\":null,\"p_rssi\":null,\"p_lqi\":null,\"rtt_ms\":null"));
    assert(wsn_report_decode(json, n, &b) && b.version == WSN_JSON_V2 && !b.has_parent &&
           !b.has_parent_rssi && !b.has_parent_lqi && !b.has_rtt && b.period_ms == 10000);
    /* Extreme known values, parent 0 = gateway, negative RSSI. */
    a.has_parent = true; a.parent = 0;
    a.has_parent_rssi = true; a.parent_rssi = -128;
    a.has_parent_lqi = true; a.parent_lqi = 255;
    a.has_rtt = true; a.rtt_ms = UINT32_MAX;
    a.retx = UINT32_MAX; a.ack_fail = 7; a.period_ms = WSN_PERIOD_MAX_MS;
    a.boot_id = a.seq_num = UINT32_MAX; a.timestamp = UINT64_C(9007199254740991);
    a.temperature = -4000;
    n = wsn_report_encode(&a, json, sizeof(json));
    assert(n && n < WSN_JSON_CAPACITY && (n + WSN_FRAGMENT_BYTES - 1) / WSN_FRAGMENT_BYTES <= WSN_MAX_FRAGMENTS);
    assert(wsn_report_decode(json, n, &b));
    assert(b.has_parent && b.parent == 0 && b.parent_rssi == -128 && b.parent_lqi == 255 &&
           b.rtt_ms == UINT32_MAX && b.retx == UINT32_MAX && b.ack_fail == 7 &&
           b.period_ms == WSN_PERIOD_MAX_MS);
    /* Out-of-range telemetry and periods are rejected on both sides. */
    char bad[WSN_JSON_CAPACITY];
    strcpy(bad, json);
    memcpy(strstr(bad, "\"p_lqi\":255"), "\"p_lqi\":256", 11);
    assert(!wsn_report_decode(bad, n, &b));
    a.period_ms = WSN_PERIOD_MIN_MS - 1;
    assert(!wsn_report_encode(&a, json, sizeof(json)));
    a.period_ms = 10000; a.has_parent = true; a.parent = 0xFFFF;
    assert(!wsn_report_encode(&a, json, sizeof(json)));
    /* v1 (older node firmware) still decodes; telemetry stays unknown. */
    wsn_report_t old = sample();
    old.version = WSN_JSON_V1;
    n = wsn_report_encode(&old, json, sizeof(json));
    assert(n && !strstr(json, "period_ms") && strstr(json, "\"v\":1"));
    assert(wsn_report_decode(json, n, &b) && b.version == WSN_JSON_V1 && !b.has_rtt && !b.period_ms);
    old.version = 0;
    assert(!wsn_report_encode(&old, json, sizeof(json)));
    puts("PASS JSON v2: null telemetry, extremes, ranges, v1 compatibility");
}

static void test_transport(void)
{
    wsn_report_t r = sample(), decoded;
    char json[WSN_JSON_CAPACITY];
    size_t n = wsn_report_encode(&r, json, sizeof(json));
    unsigned count = (n + WSN_FRAGMENT_BYTES - 1) / WSN_FRAGMENT_BYTES;
    uint8_t frames[WSN_MAX_FRAGMENTS][WSN_FRAME_CAPACITY];
    size_t sizes[WSN_MAX_FRAGMENTS];
    for (unsigned i = 0; i < count; ++i)
        sizes[i] = wsn_fragment_encode(&r, json, n, i, frames[i]);
    wsn_assembly_t slot = {0};
    /* Out of order, same fragment twice, then finish exactly once. */
    assert(wsn_fragment_accept(&slot, 42, frames[count - 1], sizes[count - 1], 0, 3000, &decoded) == 0);
    assert(wsn_fragment_accept(&slot, 42, frames[count - 1], sizes[count - 1], 1, 3000, &decoded) == 0);
    for (unsigned i = 0; i + 1 < count; ++i)
        assert(wsn_fragment_accept(&slot, 42, frames[i], sizes[i], 2, 3000, &decoded) == (i + 2 == count ? 1 : 0));
    assert(decoded.temperature == r.temperature && decoded.node_id == 1);
    /* Losing one fragment never yields a report; timeout starts a fresh assembly. */
    slot = (wsn_assembly_t){0};
    for (unsigned i = 0; i + 1 < count; ++i)
        assert(wsn_fragment_accept(&slot, 42, frames[i], sizes[i], 10, 3000, &decoded) == 0);
    assert(wsn_fragment_accept(&slot, 42, frames[count - 1], sizes[count - 1], 3010, 3000, &decoded) == 0);
    assert(slot.received == (1U << (count - 1)));
    /* Cross-source fragments must not complete each other's messages. */
    assert(wsn_fragment_accept(&slot, 43, frames[0], sizes[0], 3011, 3000, &decoded) == 0);
    assert(slot.received == 1);
    uint8_t broken[WSN_FRAME_CAPACITY];
    memcpy(broken, frames[0], sizes[0]); broken[12] ^= 1;
    assert(wsn_fragment_accept(&slot, 43, broken, sizes[0], 3012, 3000, &decoded) == -1);
    broken[11] = 255;
    assert(wsn_fragment_accept(&slot, 43, broken, sizes[0], 3012, 3000, &decoded) == -1);
    assert(wsn_fragment_accept(&slot, 43, frames[0], sizes[0] - 1, 3012, 3000, &decoded) == -1);
    uint8_t ack[WSN_ACK_SIZE];
    wsn_ack_encode(&r, ack);
    assert(wsn_ack_matches(ack, sizeof(ack), &r));
    r.seq_num++;
    assert(!wsn_ack_matches(ack, sizeof(ack), &r));
    assert(!wsn_ack_matches(ack, sizeof(ack) - 1, &r));
    puts("PASS transport: reorder, duplicate, loss, timeout, source isolation, ACK correlation");
}

static void test_network(void)
{
    wsn_network_t net = {0};
    wsn_report_t r = sample();
    bool online;
    assert(network_manager_update(&net, &r, 100, &online) == WSN_RX_NEW && online);
    assert(network_manager_update(&net, &r, 200, &online) == WSN_RX_DUPLICATE && !online);
    assert(net.nodes[0].last_seen_ms == 100);
    r.seq_num = 2;
    assert(network_manager_update(&net, &r, 300, &online) == WSN_RX_NEW && !online);
    r.seq_num = 1;
    assert(network_manager_update(&net, &r, 400, &online) == WSN_RX_NEW);
    assert(network_manager_update(&net, &r, 500, &online) == WSN_RX_DUPLICATE);
    assert(!network_manager_expire(&net, 35399, 35000));
    assert(network_manager_expire(&net, 35400, 35000) == 1);
    assert(!network_manager_expire(&net, 35401, 35000));
    r.boot_id++;
    r.seq_num = 0;
    assert(network_manager_update(&net, &r, 36000, &online) == WSN_RX_NEW && online);
    r.boot_id--;
    assert(network_manager_update(&net, &r, 36001, &online) == WSN_RX_STALE);
    r.boot_id++;
    r.seq_num = 100;
    assert(network_manager_update(&net, &r, 36002, &online) == WSN_RX_NEW);
    r.seq_num = 0;
    assert(network_manager_update(&net, &r, 36003, &online) == WSN_RX_STALE);
    /* erase-flash resets the boot counter: once the node is offline, a lower
     * boot_id starts a new session instead of staying stale forever. */
    assert(network_manager_expire(&net, 36002 + 35000, 35000) == 1);
    r.boot_id = 1; r.seq_num = 0;
    assert(network_manager_update(&net, &r, 72000, &online) == WSN_RX_NEW && online);
    assert(net.nodes[0].boot_id == 1);
    assert(network_manager_update(&net, &r, 72001, &online) == WSN_RX_DUPLICATE);
    /* Sequence wrap and boot counter wrap use serial arithmetic. */
    net = (wsn_network_t){0};
    r.seq_num = UINT32_MAX; r.boot_id = UINT32_MAX;
    assert(network_manager_update(&net, &r, 1, &online) == WSN_RX_NEW);
    r.seq_num = 0;
    assert(network_manager_update(&net, &r, 2, &online) == WSN_RX_NEW);
    r.seq_num = UINT32_MAX;
    assert(network_manager_update(&net, &r, 3, &online) == WSN_RX_DUPLICATE);
    r.boot_id = 1; r.seq_num = 0;
    assert(network_manager_update(&net, &r, 4, &online) == WSN_RX_NEW);
    r.node_id = 5;
    assert(network_manager_update(&net, &r, 5, &online) == WSN_RX_INVALID);
    /* A node announcing a 60 s period is not declared offline after 35 s. */
    net = (wsn_network_t){0};
    r = sample(); r.period_ms = 60000;
    assert(network_manager_update(&net, &r, 0, &online) == WSN_RX_NEW);
    assert(network_manager_timeout(&net.nodes[0], 35000) == 185000);
    assert(!network_manager_expire(&net, 184999, 35000));
    assert(network_manager_expire(&net, 185000, 35000) == 1);
    r.period_ms = 10000; r.seq_num = 1;
    assert(network_manager_update(&net, &r, 190000, &online) == WSN_RX_NEW && online);
    assert(network_manager_timeout(&net.nodes[0], 35000) == 35000);
    puts("PASS network: dedup window, reordered packets, reboot, wrap, offline edge");
}

static void test_sensor(void)
{
    /* Published CRC vector: CRC(0xBEEF)=0x92. Both words validated. */
    uint8_t frame[] = {0xbe, 0xef, 0x92, 0xbe, 0xef, 0x92};
    int16_t t = 0; uint16_t h = 0;
    assert(sht40_decode(frame, &t, &h));
    assert(t == 8552 && h == 8723);
    frame[5] ^= 1;
    t = 123;
    assert(!sht40_decode(frame, &t, &h) && t == 123);
    frame[5] ^= 1; frame[2] ^= 1;
    assert(!sht40_decode(frame, &t, &h));
    assert(!sht40_decode(NULL, &t, &h));
    puts("PASS SHT40: reference CRC, conversion, corrupt temperature/humidity");
}

static void test_malformed_frames(void)
{
    /* Deterministic malformed inputs exercise bounds with ASan/UBSan. */
    uint32_t random = 42;
    uint8_t bytes[WSN_FRAME_CAPACITY + 8];
    wsn_assembly_t slot = {0};
    wsn_report_t r;
    for (unsigned trial = 0; trial < 20000; ++trial) {
        for (size_t i = 0; i < sizeof(bytes); ++i) {
            random = random * 1664525U + 1013904223U;
            bytes[i] = (uint8_t)(random >> 24);
        }
        size_t n = trial % sizeof(bytes);
        (void)wsn_fragment_accept(&slot, 42, bytes, n, trial, 3000, &r);
        (void)wsn_report_decode((const char *)bytes, n, &r);
    }
    puts("PASS 20000 malformed input cases");
}
int main(void)
{
    test_json(); test_json_v2_telemetry(); test_transport(); test_network(); test_sensor(); test_malformed_frames();
    puts("All host tests passed.");
    return 0;
}
