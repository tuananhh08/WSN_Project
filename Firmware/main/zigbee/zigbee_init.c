#include "zigbee_init.h"
#include "wsn_config.h"
#include "wsn_transport.h"
#include "network_manager.h"
#include "gateway_serial.h"
#include <inttypes.h>
#include <assert.h>
#include <string.h>
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "esp_zigbee_core.h"
#include "ha/esp_zigbee_ha_standard.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "freertos/event_groups.h"
#include "driver/gpio.h"

#define JOINED_BIT BIT0
#define RX_QUEUE_DEPTH 32
static const char *TAG = "ZIGBEE";
static EventGroupHandle_t events;
static QueueHandle_t rx_queue, tx_queue;
static uint32_t retry_delay_ms = 1000;
static TaskHandle_t worker_task_handle;

/* Diagnostic snapshots are separate from per-packet application metadata. */
static void diagnostics_task(void *arg)
{
    (void)arg;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(30000));
        /* Measure even while disconnected, when retry paths are exercised. */
        if (worker_task_handle)
            ESP_LOGI("WSN_STACK", "task=%s min_free_bytes=%u",
                     WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR ? "gateway" : "transport",
                     (unsigned)uxTaskGetStackHighWaterMark(worker_task_handle));
#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR
        gateway_serial_log_stack_usage();
#endif
        if (!zigbee_is_joined()) continue;
        esp_zb_nwk_neighbor_info_t neighbors[16];
        size_t count = 0;
        esp_zb_nwk_info_iterator_t it = ESP_ZB_NWK_INFO_ITERATOR_INIT;
        esp_zb_lock_acquire(portMAX_DELAY);
        while (count < 16 && esp_zb_nwk_get_next_neighbor(&it, &neighbors[count]) == ESP_OK) count++;
        esp_zb_lock_release();
        for (size_t i = 0; i < count; ++i) {
            ESP_LOGI(TAG, "LINK node=%d peer=0x%04x relationship=%u depth=%u rssi=%d lqi=%u",
                CONFIG_WSN_NODE_ID, neighbors[i].short_addr, neighbors[i].relationship,
                neighbors[i].depth, neighbors[i].rssi, neighbors[i].lqi);
        }
#if WSN_DEVICE_ROLE != WSN_ROLE_END_DEVICE
        esp_zb_nwk_route_info_t routes[16];
        count = 0;
        it = ESP_ZB_NWK_INFO_ITERATOR_INIT;
        esp_zb_lock_acquire(portMAX_DELAY);
        while (count < 16 && esp_zb_nwk_get_next_route(&it, &routes[count]) == ESP_OK) count++;
        esp_zb_lock_release();
        for (size_t i = 0; i < count; ++i)
            ESP_LOGI(TAG, "ROUTE node=%d destination=0x%04x next_hop=0x%04x state=%u",
                     CONFIG_WSN_NODE_ID, routes[i].dest_addr, routes[i].next_hop_addr, routes[i].flags.status);
#endif
    }
}

typedef struct {
    uint16_t source;
    uint8_t command;
    size_t length;
    uint8_t frame[WSN_FRAME_CAPACITY];
} rx_item_t;

static uint64_t now_ms(void) { return (uint64_t)esp_timer_get_time() / 1000; }
bool zigbee_is_joined(void)
{
    return events && (xEventGroupGetBits(events) & JOINED_BIT);
}

#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR
/* Runs in Zigbee context or with the Zigbee lock held. A failure is logged,
 * never fatal: the button can always reopen the window later. */
static void open_join_window(void)
{
    esp_err_t err = esp_zb_bdb_open_network(CONFIG_WSN_PERMIT_JOIN_SECONDS);
    if (err == ESP_OK)
        ESP_LOGI(TAG, "Join window opened for %d s", CONFIG_WSN_PERMIT_JOIN_SECONDS);
    else
        ESP_LOGW(TAG, "Open join window failed: %s", esp_err_to_name(err));
}

#if CONFIG_WSN_JOIN_BUTTON_GPIO >= 0
/* Polls the active-low button; each press reopens the join window. */
static void join_button_task(void *arg)
{
    (void)arg;
    const gpio_config_t io = {
        .pin_bit_mask = 1ULL << CONFIG_WSN_JOIN_BUTTON_GPIO,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    if (gpio_config(&io) != ESP_OK) {
        ESP_LOGW(TAG, "Join button GPIO%d unavailable", CONFIG_WSN_JOIN_BUTTON_GPIO);
        vTaskDelete(NULL);
    }
    int previous = 1;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(50));
        int level = gpio_get_level(CONFIG_WSN_JOIN_BUTTON_GPIO);
        if (previous == 1 && level == 0) {
            if (zigbee_is_joined()) {
                esp_zb_lock_acquire(portMAX_DELAY);
                open_join_window();
                esp_zb_lock_release();
            } else {
                ESP_LOGW(TAG, "Join button ignored: network not formed yet");
            }
        }
        previous = level;
    }
}
#endif
#endif

static void commission(uint8_t mode);
static void retry(uint8_t mode)
{
    /* Cancel identical outstanding alarms to prevent retry storms. */
    esp_zb_scheduler_alarm_cancel(commission, mode);
    esp_zb_scheduler_alarm(commission, mode, retry_delay_ms + esp_random() % 500);
    if (retry_delay_ms < 30000) retry_delay_ms *= 2;
    if (retry_delay_ms > 30000) retry_delay_ms = 30000;
}
static void commission(uint8_t mode)
{
    esp_err_t err = esp_zb_bdb_start_top_level_commissioning(mode);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "Commission mode=%u: %s", mode, esp_err_to_name(err));
        retry(mode);
    }
}
static void joined(void)
{
    retry_delay_ms = 1000;
    esp_zb_scheduler_alarm_cancel(commission, ESP_ZB_BDB_MODE_INITIALIZATION);
    esp_zb_scheduler_alarm_cancel(commission, ESP_ZB_BDB_MODE_NETWORK_STEERING);
    esp_zb_scheduler_alarm_cancel(commission, ESP_ZB_BDB_MODE_NETWORK_FORMATION);
    xEventGroupSetBits(events, JOINED_BIT);
    ESP_LOGI(TAG, "Network ready: addr=0x%04x PAN=0x%04x channel=%u",
             esp_zb_get_short_address(), esp_zb_get_pan_id(), esp_zb_get_current_channel());
#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR
    open_join_window();
#endif
}

void esp_zb_app_signal_handler(esp_zb_app_signal_t *signal)
{
    if (!signal || !signal->p_app_signal) return;
    esp_zb_app_signal_type_t type = *signal->p_app_signal;
    esp_err_t status = signal->esp_err_status;
    ESP_LOGI(TAG, "signal=%s status=%s", esp_zb_zdo_signal_to_string(type), esp_err_to_name(status));
    switch (type) {
    case ESP_ZB_ZDO_SIGNAL_SKIP_STARTUP:
        commission(ESP_ZB_BDB_MODE_INITIALIZATION);
        break;
    case ESP_ZB_BDB_SIGNAL_DEVICE_FIRST_START:
    case ESP_ZB_BDB_SIGNAL_DEVICE_REBOOT:
        if (status != ESP_OK) {
            xEventGroupClearBits(events, JOINED_BIT);
            retry(ESP_ZB_BDB_MODE_INITIALIZATION);
        } else if (!esp_zb_bdb_is_factory_new()) {
            joined(); /* Restore the persisted network, never reform on every reboot. */
        } else {
            /* Select the project's network when several Zigbee networks coexist. */
            uint64_t pan = ((uint64_t)CONFIG_WSN_EXT_PAN_ID_HIGH << 32) | CONFIG_WSN_EXT_PAN_ID_LOW;
            esp_zb_ieee_addr_t extended_pan;
            for (unsigned i = 0; i < 8; ++i) extended_pan[i] = (uint8_t)(pan >> (8 * i));
            esp_zb_set_extended_pan_id(extended_pan);
#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR
            esp_zb_set_pan_id(CONFIG_WSN_PAN_ID);
            commission(ESP_ZB_BDB_MODE_NETWORK_FORMATION);
#else
            commission(ESP_ZB_BDB_MODE_NETWORK_STEERING);
#endif
        }
        break;
#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR
    case ESP_ZB_BDB_SIGNAL_FORMATION:
        if (status == ESP_OK) joined();
        else retry(ESP_ZB_BDB_MODE_NETWORK_FORMATION);
        break;
#else
    case ESP_ZB_BDB_SIGNAL_STEERING:
    case ESP_ZB_BDB_SIGNAL_TC_REJOIN_DONE:
        if (status == ESP_OK) joined();
        else {
            xEventGroupClearBits(events, JOINED_BIT);
            retry(ESP_ZB_BDB_MODE_NETWORK_STEERING);
        }
        break;
    case ESP_ZB_ZDO_SIGNAL_LEAVE:
        if (status == ESP_OK) {
            xEventGroupClearBits(events, JOINED_BIT);
            retry(ESP_ZB_BDB_MODE_INITIALIZATION);
        }
        break;
    case ESP_ZB_NWK_SIGNAL_NO_ACTIVE_LINKS_LEFT:
        /* Stack owns NWK repair. Do not erase credentials or invent a parent. */
        xEventGroupClearBits(events, JOINED_BIT);
        retry(ESP_ZB_BDB_MODE_INITIALIZATION);
        break;
#endif
    case ESP_ZB_NWK_SIGNAL_PERMIT_JOIN_STATUS: {
        uint8_t *seconds = esp_zb_app_signal_get_params(signal->p_app_signal);
        if (seconds) ESP_LOGI(TAG, "Permit join: %u seconds", *seconds);
        break;
    }
    default:
        break;
    }
}

/* Caller holds Zigbee lock. The SDK serializes the octet string during this call. */
static void send_frame(uint16_t destination, uint8_t command, const uint8_t *frame, size_t length)
{
    uint8_t octets[1 + WSN_FRAME_CAPACITY];
    octets[0] = (uint8_t)length;
    memcpy(octets + 1, frame, length);
    esp_zb_zcl_custom_cluster_cmd_req_t req = {
        .zcl_basic_cmd = {.dst_addr_u.addr_short = destination,
                         .dst_endpoint = WSN_ENDPOINT, .src_endpoint = WSN_ENDPOINT},
        .address_mode = ESP_ZB_APS_ADDR_MODE_16_ENDP_PRESENT,
        .profile_id = ESP_ZB_AF_HA_PROFILE_ID,
        .cluster_id = WSN_CUSTOM_CLUSTER_ID,
        .direction = command == WSN_CMD_REPORT ? ESP_ZB_ZCL_CMD_DIRECTION_TO_SRV : ESP_ZB_ZCL_CMD_DIRECTION_TO_CLI,
        .dis_default_resp = 1,
        .custom_cmd_id = command,
        .data = {.type = ESP_ZB_ZCL_ATTR_TYPE_OCTET_STRING, .size = length + 1, .value = octets},
    };
    /* Return value is a ZCL transaction sequence number, NOT esp_err_t/delivery status. */
    (void)esp_zb_zcl_custom_cluster_cmd_req(&req);
}

static esp_err_t action_handler(esp_zb_core_action_callback_id_t id, const void *message)
{
    if (id != ESP_ZB_CORE_CMD_CUSTOM_CLUSTER_REQ_CB_ID) return ESP_OK;
    const esp_zb_zcl_custom_cluster_command_message_t *m = message;
    if (!m || m->info.status != ESP_ZB_ZCL_STATUS_SUCCESS ||
        m->info.profile != ESP_ZB_AF_HA_PROFILE_ID || m->info.cluster != WSN_CUSTOM_CLUSTER_ID ||
        m->info.src_endpoint != WSN_ENDPOINT || m->info.dst_endpoint != WSN_ENDPOINT ||
        m->info.src_address.addr_type != ESP_ZB_ZCL_ADDR_TYPE_SHORT ||
        !m->data.value || m->data.size < 2 || m->data.size > WSN_FRAME_CAPACITY + 1) return ESP_ERR_INVALID_ARG;
    const uint8_t *p = m->data.value;
    if ((size_t)p[0] + 1 != m->data.size) return ESP_ERR_INVALID_SIZE;
#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR
    if (m->info.command.id != WSN_CMD_REPORT || m->info.command.direction != ESP_ZB_ZCL_CMD_DIRECTION_TO_SRV)
        return ESP_ERR_INVALID_ARG;
#else
    if (m->info.command.id != WSN_CMD_ACK || m->info.command.direction != ESP_ZB_ZCL_CMD_DIRECTION_TO_CLI ||
        m->info.src_address.u.short_addr != 0) return ESP_ERR_INVALID_ARG;
#endif
    rx_item_t item = {.source = m->info.src_address.u.short_addr,
                      .command = m->info.command.id, .length = p[0]};
    memcpy(item.frame, p + 1, item.length);
    if (xQueueSend(rx_queue, &item, 0) != pdTRUE) {
        ESP_LOGW(TAG, "RX queue full; fragment/ACK dropped");
        return ESP_ERR_NO_MEM;
    }
    return ESP_OK;
}

#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR
static void gateway_worker(void *arg)
{
    (void)arg;
    wsn_network_t network = {0};
    wsn_assembly_t assemblies[WSN_MAX_NODES] = {0};
    for (uint8_t id = 1; id <= WSN_MAX_NODES; ++id)
        gateway_serial_send_status(id, false, now_ms());
    rx_item_t item;
    for (;;) {
        if (xQueueReceive(rx_queue, &item, pdMS_TO_TICKS(100)) == pdTRUE &&
            item.length > WSN_FRAGMENT_HEADER && item.frame[1] >= 1 && item.frame[1] <= WSN_MAX_NODES) {
            wsn_report_t report;
            uint64_t now = now_ms();
            int complete = wsn_fragment_accept(&assemblies[item.frame[1] - 1], item.source,
                item.frame, item.length, now, WSN_REASSEMBLY_TIMEOUT_MS, &report);
            if (complete == 1) {
                bool became_online;
                wsn_rx_result_t result = network_manager_update(&network, &report, now, &became_online);
                if (result == WSN_RX_NEW || result == WSN_RX_DUPLICATE) {
                    uint8_t ack[WSN_ACK_SIZE];
                    wsn_ack_encode(&report, ack);
                    esp_zb_lock_acquire(portMAX_DELAY);
                    if (zigbee_is_joined()) send_frame(item.source, WSN_CMD_ACK, ack, sizeof(ack));
                    esp_zb_lock_release();
                }
                if (result == WSN_RX_NEW) {
                    if (became_online) gateway_serial_send_status(report.node_id, true, now);
                    if (gateway_serial_send_data(&report, item.source, now,
                        &network.nodes[report.node_id - 1]) != ESP_OK)
                        ESP_LOGW(TAG, "Serial queue full; data lost on PC path, node=%u", report.node_id);
                }
            } else if (complete < 0) ESP_LOGW(TAG, "Invalid report fragment from 0x%04x", item.source);
        }
        uint64_t now = now_ms();
        uint8_t expired = network_manager_expire(&network, now, CONFIG_WSN_OFFLINE_TIMEOUT_MS);
        for (uint8_t id = 1; id <= WSN_MAX_NODES; ++id)
            if (expired & (1U << (id - 1))) {
                if (gateway_serial_send_status(id, false, now) != ESP_OK)
                    ESP_LOGW(TAG, "Serial queue full; offline event lost, node=%u", id);
            }
    }
}
#else
static void sensor_worker(void *arg)
{
    (void)arg;
    wsn_report_t report = {0};
    char json[WSN_JSON_CAPACITY];
    size_t length = 0;
    uint8_t index = 0, retries = 0;
    bool pending = false;
    uint64_t started = 0, first_sent = 0, next_fragment = 0;
    /* attempted counts reports (PDR denominator); retransmitted counts extra sends. */
    uint32_t attempted = 0, acknowledged = 0, timed_out = 0, retransmitted = 0;
    rx_item_t item;
    for (;;) {
        if (xQueueReceive(rx_queue, &item, pdMS_TO_TICKS(10)) == pdTRUE && pending &&
            wsn_ack_matches(item.frame, item.length, &report)) {
            acknowledged++;
            /* rtt_ms is measured from the last (re)transmission; total_ms from the first. */
            uint64_t t = now_ms();
            ESP_LOGI(TAG, "ACK node=%u boot=%" PRIu32 " seq=%" PRIu32 " rtt_ms=%" PRIu64
                     " total_ms=%" PRIu64 " retries=%u attempted=%" PRIu32 " acked=%" PRIu32
                     " timeout=%" PRIu32 " retransmitted=%" PRIu32,
                     report.node_id, report.boot_id, report.seq_num, t - started, t - first_sent,
                     retries, attempted, acknowledged, timed_out, retransmitted);
            pending = false;
        }
        uint64_t now = now_ms();
        if (pending && now - started >= WSN_ACK_TIMEOUT_MS) {
            if (retries < CONFIG_WSN_ACK_RETRIES) {
                /* Resend every fragment; the gateway reassembles afresh (its 3 s
                 * reassembly timeout is shorter than the ACK timeout) and
                 * re-acknowledges a duplicate without storing it twice. */
                retries++;
                retransmitted++;
                index = 0;
                started = next_fragment = now;
                ESP_LOGW(TAG, "RETRY node=%u boot=%" PRIu32 " seq=%" PRIu32 " retry=%u/%d",
                         report.node_id, report.boot_id, report.seq_num, retries, CONFIG_WSN_ACK_RETRIES);
            } else {
                timed_out++;
                ESP_LOGW(TAG, "ACK_TIMEOUT node=%u boot=%" PRIu32 " seq=%" PRIu32 " retries=%u"
                         " attempted=%" PRIu32 " acked=%" PRIu32 " timeout=%" PRIu32,
                         report.node_id, report.boot_id, report.seq_num, retries,
                         attempted, acknowledged, timed_out);
                pending = false;
            }
        }
        if (!pending && zigbee_is_joined() && xQueueReceive(tx_queue, &report, 0) == pdTRUE) {
            length = wsn_report_encode(&report, json, sizeof(json));
            if (!length) continue;
            index = 0;
            retries = 0;
            started = first_sent = next_fragment = now;
            pending = true;
            attempted++;
            ESP_LOGI(TAG, "TX node=%u boot=%" PRIu32 " seq=%" PRIu32 " attempted=%" PRIu32,
                     report.node_id, report.boot_id, report.seq_num, attempted);
        }
        if (pending && now >= next_fragment && index * WSN_FRAGMENT_BYTES < length) {
            uint8_t frame[WSN_FRAME_CAPACITY];
            size_t n = wsn_fragment_encode(&report, json, length, index, frame);
            esp_zb_lock_acquire(portMAX_DELAY);
            if (zigbee_is_joined()) {
                send_frame(0x0000, WSN_CMD_REPORT, frame, n);
                index++;
            }
            esp_zb_lock_release();
            next_fragment = now + 40; /* Bound burst pressure on Zigbee buffers. */
        }
    }
}
#endif

esp_err_t zigbee_send_sensor_data(const wsn_report_t *report)
{
#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR
    (void)report;
    return ESP_ERR_NOT_SUPPORTED;
#else
    if (!wsn_report_valid(report)) return ESP_ERR_INVALID_ARG;
    if (!zigbee_is_joined()) return ESP_ERR_INVALID_STATE;
    return xQueueSend(tx_queue, report, 0) == pdTRUE ? ESP_OK : ESP_ERR_NO_MEM;
#endif
}

static void register_endpoint(void)
{
    esp_zb_ep_list_t *endpoints = esp_zb_ep_list_create();
    esp_zb_cluster_list_t *clusters = esp_zb_zcl_cluster_list_create();
    esp_zb_attribute_list_t *custom = esp_zb_zcl_attr_list_create(WSN_CUSTOM_CLUSTER_ID);
    assert(endpoints && clusters && custom);
    esp_zb_basic_cluster_cfg_t basic = {
        .zcl_version = ESP_ZB_ZCL_BASIC_ZCL_VERSION_DEFAULT_VALUE,
        .power_source = WSN_DEVICE_ROLE == WSN_ROLE_END_DEVICE ? 3 : 4,
    };
    ESP_ERROR_CHECK(esp_zb_cluster_list_add_basic_cluster(clusters,
        esp_zb_basic_cluster_create(&basic), ESP_ZB_ZCL_CLUSTER_SERVER_ROLE));
    ESP_ERROR_CHECK(esp_zb_cluster_list_add_identify_cluster(clusters,
        esp_zb_identify_cluster_create(NULL), ESP_ZB_ZCL_CLUSTER_SERVER_ROLE));
    ESP_ERROR_CHECK(esp_zb_cluster_list_add_custom_cluster(clusters, custom,
        WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR ? ESP_ZB_ZCL_CLUSTER_SERVER_ROLE : ESP_ZB_ZCL_CLUSTER_CLIENT_ROLE));
    esp_zb_endpoint_config_t endpoint = {.endpoint = WSN_ENDPOINT,
        .app_profile_id = ESP_ZB_AF_HA_PROFILE_ID, .app_device_id = ESP_ZB_HA_CUSTOM_ATTR_DEVICE_ID};
    ESP_ERROR_CHECK(esp_zb_ep_list_add_ep(endpoints, clusters, endpoint));
    ESP_ERROR_CHECK(esp_zb_device_register(endpoints));
}

static void zigbee_task(void *arg)
{
    (void)arg;
    esp_zb_cfg_t cfg = {.install_code_policy = false};
#if WSN_DEVICE_ROLE == WSN_ROLE_END_DEVICE
    cfg.esp_zb_role = ESP_ZB_DEVICE_TYPE_ED;
    cfg.nwk_cfg.zed_cfg.ed_timeout = ESP_ZB_ED_AGING_TIMEOUT_64MIN;
    cfg.nwk_cfg.zed_cfg.keep_alive = 3000;
#else
    cfg.esp_zb_role = WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR ? ESP_ZB_DEVICE_TYPE_COORDINATOR : ESP_ZB_DEVICE_TYPE_ROUTER;
    cfg.nwk_cfg.zczr_cfg.max_children = 10;
#endif
    esp_zb_init(&cfg);
#if WSN_DEVICE_ROLE == WSN_ROLE_END_DEVICE
    esp_zb_set_rx_on_when_idle(true); /* Baseline always-on ED, no false battery-life claim. */
#endif
    register_endpoint();
    esp_zb_core_action_handler_register(action_handler);
    ESP_ERROR_CHECK(esp_zb_set_primary_network_channel_set(1UL << CONFIG_WSN_ZIGBEE_CHANNEL));
    ESP_ERROR_CHECK(esp_zb_set_secondary_network_channel_set(0));
    ESP_ERROR_CHECK(esp_zb_start(false));
    esp_zb_stack_main_loop();
    vTaskDelete(NULL);
}

esp_err_t zigbee_init(void)
{
    events = xEventGroupCreate();
    rx_queue = xQueueCreate(RX_QUEUE_DEPTH, sizeof(rx_item_t));
    tx_queue = xQueueCreate(1, sizeof(wsn_report_t));
    if (!events || !rx_queue || !tx_queue) return ESP_ERR_NO_MEM;
    esp_zb_platform_config_t platform = {
        .radio_config = {.radio_mode = ZB_RADIO_MODE_NATIVE},
        .host_config = {.host_connection_mode = ZB_HOST_CONNECTION_MODE_NONE},
    };
    ESP_ERROR_CHECK(esp_zb_platform_config(&platform));
#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR
    BaseType_t result = xTaskCreate(gateway_worker, "gateway", 8192, NULL, 4, &worker_task_handle);
#else
    BaseType_t result = xTaskCreate(sensor_worker, "transport", 4096, NULL, 4, &worker_task_handle);
#endif
    if (result != pdPASS) return ESP_ERR_NO_MEM;
    if (xTaskCreate(diagnostics_task, "diagnostics", 4096, NULL, 2, NULL) != pdPASS) return ESP_ERR_NO_MEM;
#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR && CONFIG_WSN_JOIN_BUTTON_GPIO >= 0
    if (xTaskCreate(join_button_task, "join_button", 3072, NULL, 2, NULL) != pdPASS) return ESP_ERR_NO_MEM;
#endif
    return xTaskCreate(zigbee_task, "zigbee", 8192, NULL, 5, NULL) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}
