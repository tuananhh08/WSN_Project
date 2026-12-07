#include "sensor_sht40.h"
#include "sht40_decode.h"
#include "wsn_config.h"
#include "driver/i2c_master.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static i2c_master_bus_handle_t bus;
static i2c_master_dev_handle_t sensor;

esp_err_t sensor_sht40_init(void)
{
    esp_err_t err;
    if (!bus) {
        i2c_master_bus_config_t cfg = {
            .i2c_port = I2C_NUM_0,
            .sda_io_num = CONFIG_WSN_I2C_SDA_PIN,
            .scl_io_num = CONFIG_WSN_I2C_SCL_PIN,
            .clk_source = I2C_CLK_SRC_DEFAULT,
            .glitch_ignore_cnt = 7,
            /* Weak internal pull-ups are supplementary; fit external pull-ups. */
            .flags.enable_internal_pullup = true,
        };
        err = i2c_new_master_bus(&cfg, &bus);
        if (err != ESP_OK) return err;
    }
    if (!sensor) {
        i2c_device_config_t cfg = {
            .dev_addr_length = I2C_ADDR_BIT_LEN_7,
            .device_address = CONFIG_WSN_SHT40_I2C_ADDRESS,
            .scl_speed_hz = 100000,
        };
        err = i2c_master_bus_add_device(bus, &cfg, &sensor);
        if (err != ESP_OK) return err;
    }
    const uint8_t reset = 0x94;
    err = i2c_master_transmit(sensor, &reset, 1, 100);
    if (err == ESP_OK) vTaskDelay(pdMS_TO_TICKS(10));
    return err;
}

esp_err_t sensor_sht40_read(int16_t *temperature, uint16_t *humidity)
{
    if (!temperature || !humidity) return ESP_ERR_INVALID_ARG;
    if (!sensor) return ESP_ERR_INVALID_STATE;
    const uint8_t command = 0xfd;
    esp_err_t err = i2c_master_transmit(sensor, &command, 1, 100);
    if (err != ESP_OK) return err;
    /* SHT40 high precision requires a separate read after conversion completes. */
    vTaskDelay(pdMS_TO_TICKS(15));
    uint8_t frame[6];
    err = i2c_master_receive(sensor, frame, sizeof(frame), 100);
    if (err != ESP_OK) return err;
    return sht40_decode(frame, temperature, humidity) ? ESP_OK : ESP_ERR_INVALID_CRC;
}

void sensor_sht40_deinit(void)
{
    if (sensor) { i2c_master_bus_rm_device(sensor); sensor = NULL; }
    if (bus) { i2c_del_master_bus(bus); bus = NULL; }
}
