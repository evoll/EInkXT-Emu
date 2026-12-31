#pragma once

#include "hw/core/sysbus.h"
#include "hw/core/registerfields.h"

#define TYPE_ESP32S3_GPIO "esp32s3.gpio"
#define ESP32S3_GPIO(obj)           OBJECT_CHECK(ESP32S3GPIOState, (obj), TYPE_ESP32S3_GPIO)

/* Bootstrap options for ESP32-S3 (4-bit) */
#define ESP32S3_STRAP_MODE_FLASH_BOOT 0x4   /* SPI Boot */

#define ESP32S3_GPIO_COUNT 49

/* Named GPIO lines: "pin-in" (external level into pin n), "pin-out" (driven level of pin n). */
#define ESP32S3_GPIO_IN  "pin-in"
#define ESP32S3_GPIO_OUT "pin-out"
/* Named GPIO out to the RTC controller for light-sleep GPIO wakeup. */
#define ESP32S3_GPIO_WAKE "wake"
/* Named GPIO out: levels of GPIO0-21, the RTC pads (deep-sleep EXT0/EXT1 wake). */
#define ESP32S3_GPIO_RTC_PAD "rtc-pad"
#define ESP32S3_GPIO_RTC_PAD_COUNT 22

typedef struct ESP32S3State {
    SysBusDevice parent_obj;
    MemoryRegion iomem;
    MemoryRegion iomux;
    qemu_irq irq;
    qemu_irq out[ESP32S3_GPIO_COUNT];
    qemu_irq wake;          /* a pin with wakeup enabled is at its trigger level */
    qemu_irq rtc_pad[ESP32S3_GPIO_RTC_PAD_COUNT];
    uint32_t last_pad;      /* last level sent on rtc-pad */
    uint32_t strap_mode;
    uint64_t trace_mask;    /* pins whose level transitions are logged */
    uint32_t trace_reads;   /* capped input-register read trace count */
    uint64_t out_reg;
    uint64_t enable;
    uint64_t status;
    uint64_t ext_level;     /* level applied from outside */
    uint64_t ext_driven;    /* pins something outside drives */
    uint64_t last_in;
    uint64_t last_out;      /* last level sent on pin-out lines */
    uint32_t pin[ESP32S3_GPIO_COUNT];
    uint32_t matrix_in[256];
    uint32_t matrix_out[ESP32S3_GPIO_COUNT];
    uint32_t mux[ESP32S3_GPIO_COUNT + 1]; /* PIN_CTRL and GPIO0..48 */
    uint64_t int_type[8];  /* decoded PINn interrupt type masks */
    uint64_t int_enabled;  /* type != 0 and interrupt enable != 0 */
    uint64_t wake_enabled;
} ESP32S3GPIOState;
