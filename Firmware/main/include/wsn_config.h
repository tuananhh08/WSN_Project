#pragma once
#include "sdkconfig.h"

/* Enum identifiers cannot be compared in preprocessor #if expressions. */
#define WSN_ROLE_COORDINATOR 0
#define WSN_ROLE_ROUTER 1
#define WSN_ROLE_END_DEVICE 2
#if defined(CONFIG_DEVICE_ROLE_COORDINATOR)
#define WSN_DEVICE_ROLE WSN_ROLE_COORDINATOR
#elif defined(CONFIG_DEVICE_ROLE_ROUTER)
#define WSN_DEVICE_ROLE WSN_ROLE_ROUTER
#elif defined(CONFIG_DEVICE_ROLE_END_DEVICE)
#define WSN_DEVICE_ROLE WSN_ROLE_END_DEVICE
#else
#error "Select a WSN role in menuconfig"
#endif
#if WSN_DEVICE_ROLE == WSN_ROLE_END_DEVICE
#ifndef CONFIG_ZB_ZED
#error "End Device requires Component config > Zigbee > Zigbee End Device"
#endif
#else
#ifndef CONFIG_ZB_ZCZR
#error "Coordinator/Router requires the ZCZR Zigbee library"
#endif
#endif
#if WSN_DEVICE_ROLE == WSN_ROLE_COORDINATOR && CONFIG_WSN_NODE_ID != 0
#error "Coordinator must use node ID 0"
#endif
#if WSN_DEVICE_ROLE != WSN_ROLE_COORDINATOR && (CONFIG_WSN_NODE_ID < 1 || CONFIG_WSN_NODE_ID > 4)
#error "Sensor nodes must use unique IDs 1..4"
#endif
#if CONFIG_WSN_I2C_SDA_PIN == CONFIG_WSN_I2C_SCL_PIN
#error "SDA and SCL must use different pins"
#endif
#if CONFIG_WSN_SAMPLE_INTERVAL_MS > CONFIG_WSN_REPORT_INTERVAL_MS
#error "Sample interval must not exceed report interval"
#endif
#if CONFIG_WSN_ED_SLEEPY && !(CONFIG_PM_ENABLE && CONFIG_FREERTOS_USE_TICKLESS_IDLE && CONFIG_IEEE802154_SLEEP_ENABLE)
#error "Sleepy End Device needs PM_ENABLE, FREERTOS_USE_TICKLESS_IDLE and IEEE802154_SLEEP_ENABLE (use tools/build.py --sleepy)"
#endif
#define WSN_ENDPOINT 1
#define WSN_CUSTOM_CLUSTER_ID 0xFFF1
#define WSN_CMD_REPORT 0
#define WSN_CMD_ACK 1
#define WSN_REASSEMBLY_TIMEOUT_MS 3000
#if CONFIG_WSN_ED_SLEEPY
/* The ACK is buffered at the parent until the next poll. */
#define WSN_ACK_TIMEOUT_MS (CONFIG_WSN_ACK_TIMEOUT_MS + CONFIG_WSN_ED_POLL_MS)
#else
#define WSN_ACK_TIMEOUT_MS CONFIG_WSN_ACK_TIMEOUT_MS
#endif
