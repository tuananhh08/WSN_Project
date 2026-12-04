#include "wsn_protocol.h"
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "cJSON.h"

bool wsn_report_valid(const wsn_report_t *r)
{
    return r && r->node_id >= 1 && r->node_id <= WSN_MAX_NODES &&
           r->boot_id != 0 && r->timestamp <= UINT64_C(9007199254740991) &&
           (r->status == WSN_STATUS_SENSOR_ERROR ||
            (r->status == WSN_STATUS_OK && r->temperature >= -4000 && r->temperature <= 12500));
}

size_t wsn_report_encode(const wsn_report_t *r, char *out, size_t capacity)
{
    if (!wsn_report_valid(r) || !out || !capacity) return 0;
    char temp[16] = "null";
    if (r->status == WSN_STATUS_OK) {
        int value = r->temperature;
        snprintf(temp, sizeof(temp), "%s%d.%02d", value < 0 ? "-" : "",
                 (value < 0 ? -value : value) / 100, (value < 0 ? -value : value) % 100);
    }
    int n = snprintf(out, capacity,
        "{\"v\":1,\"node_id\":%u,\"boot_id\":%" PRIu32 ",\"seq_num\":%" PRIu32
        ",\"timestamp\":%" PRIu64 ",\"temperature\":%s,\"status\":\"%s\","
        "\"hop_count\":null,\"source_id\":%u,\"destination_id\":0}",
        r->node_id, r->boot_id, r->seq_num, r->timestamp, temp,
        r->status == WSN_STATUS_OK ? "ok" : "sensor_error", r->node_id);
    return n > 0 && (size_t)n < capacity ? (size_t)n : 0;
}

static bool number(const cJSON *obj, const char *key, double max, double *out)
{
    const cJSON *v = cJSON_GetObjectItemCaseSensitive(obj, key);
    if (!cJSON_IsNumber(v) || !isfinite(v->valuedouble) || v->valuedouble < 0 ||
        v->valuedouble > max || floor(v->valuedouble) != v->valuedouble) return false;
    *out = v->valuedouble;
    return true;
}

bool wsn_report_decode(const char *json, size_t length, wsn_report_t *out)
{
    if (!json || !out || length == 0 || length >= WSN_JSON_CAPACITY || memchr(json, 0, length)) return false;
    char text[WSN_JSON_CAPACITY];
    memcpy(text, json, length);
    text[length] = 0;
    /* This flat schema never contains arrays, nested objects or escaped strings.
     * Reject them before cJSON can allocate an unbounded recursive object tree. */
    for (size_t i = 1; i < length; ++i) {
        if (text[i] == '{' || text[i] == '[' || text[i] == '\\') return false;
    }
    cJSON *obj = cJSON_ParseWithLengthOpts(text, length + 1, NULL, true);
    if (!obj) return false;
    bool ok = false;
    wsn_report_t r = {0};
    double n;
    if (!cJSON_IsObject(obj) || cJSON_GetArraySize(obj) != 10) goto done;
    /* Reject duplicate keys, including otherwise valid duplicated fields. */
    for (cJSON *a = obj->child; a; a = a->next)
        for (cJSON *b = a->next; b; b = b->next)
            if (!strcmp(a->string, b->string)) goto done;
    if (!number(obj, "v", 1, &n) || n != 1) goto done;
    if (!number(obj, "node_id", WSN_MAX_NODES, &n) || n == 0) goto done;
    r.node_id = (uint8_t)n;
    if (!number(obj, "source_id", WSN_MAX_NODES, &n) || n != r.node_id) goto done;
    if (!number(obj, "destination_id", 0, &n)) goto done;
    if (!number(obj, "boot_id", UINT32_MAX, &n) || n == 0) goto done;
    r.boot_id = (uint32_t)n;
    if (!number(obj, "seq_num", UINT32_MAX, &n)) goto done;
    r.seq_num = (uint32_t)n;
    if (!number(obj, "timestamp", 9007199254740991.0, &n)) goto done;
    r.timestamp = (uint64_t)n;
    if (!cJSON_IsNull(cJSON_GetObjectItemCaseSensitive(obj, "hop_count"))) goto done;
    const cJSON *status = cJSON_GetObjectItemCaseSensitive(obj, "status");
    const cJSON *temp = cJSON_GetObjectItemCaseSensitive(obj, "temperature");
    if (!cJSON_IsString(status)) goto done;
    if (!strcmp(status->valuestring, "ok")) {
        if (!cJSON_IsNumber(temp) || !isfinite(temp->valuedouble) ||
            temp->valuedouble < -40 || temp->valuedouble > 125) goto done;
        r.temperature = (int16_t)lround(temp->valuedouble * 100);
        r.status = WSN_STATUS_OK;
    } else if (!strcmp(status->valuestring, "sensor_error") && cJSON_IsNull(temp)) {
        r.status = WSN_STATUS_SENSOR_ERROR;
    } else goto done;
    ok = wsn_report_valid(&r);
    if (ok) *out = r;
done:
    cJSON_Delete(obj);
    return ok;
}
