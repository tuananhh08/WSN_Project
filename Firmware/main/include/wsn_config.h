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
#if CONFIG_WSN_OFFLINE_TIMEOUT_MS <= CONFIG_WSN_REPORT_INTERVAL_MS
#error "Offline timeout must exceed report interval"
#endif
#define WSN_ENDPOINT 1
#define WSN_CUSTOM_CLUSTER_ID 0xFFF1
#define WSN_CMD_REPORT 0
#define WSN_CMD_ACK 1
#define WSN_REASSEMBLY_TIMEOUT_MS 3000
#define WSN_ACK_TIMEOUT_MS 4000
