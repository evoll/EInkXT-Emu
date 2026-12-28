/*
 * ESP32-S3 GPIO emulation
 *
 * Models OUT/ENABLE (and W1TS/W1TC), IN, per-pin interrupt type/enable and
 * STATUS for GPIO0..48. Pins that are neither driven from outside ("pin-in"
 * lines) nor enabled as outputs read as 1, as if pulled up. Outputs are
 * reported on "pin-out" lines (1 while not enabled), and the levels of the
 * RTC pads GPIO0..21 on "rtc-pad" lines for the RTC controller's deep-sleep
 * wake. GPIO matrix and IO_MUX configuration are retained for register
 * readback. Signal routing and pad electrical behavior remain fixed by
 * the board wiring; these register files do not emulate alternate functions.
 *
 * Copyright (c) 2023 Espressif Systems (Shanghai) Co. Ltd.
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License version 2 or
 * (at your option) any later version.
 */

#include "qemu/osdep.h"
#include "qemu/log.h"
#include "qapi/error.h"
#include "hw/core/sysbus.h"
#include "hw/core/irq.h"
#include "hw/core/qdev-properties.h"
#include "hw/gpio/esp32s3_gpio.h"

#define R_OUT           0x04
#define R_OUT_W1TS      0x08
#define R_OUT_W1TC      0x0C
#define R_OUT1          0x10
#define R_OUT1_W1TS     0x14
#define R_OUT1_W1TC     0x18
#define R_ENABLE        0x20
#define R_ENABLE_W1TS   0x24
#define R_ENABLE_W1TC   0x28
#define R_ENABLE1       0x2C
#define R_ENABLE1_W1TS  0x30
#define R_ENABLE1_W1TC  0x34
#define R_STRAP         0x38
#define R_IN            0x3C
#define R_IN1           0x40
#define R_STATUS        0x44
#define R_STATUS_W1TS   0x48
#define R_STATUS_W1TC   0x4C
#define R_STATUS1       0x50
#define R_STATUS1_W1TS  0x54
#define R_STATUS1_W1TC  0x58
#define R_PCPU_INT      0x5C
#define R_PCPU_INT1     0x68
#define R_PIN0          0x74
#define R_PIN48         (R_PIN0 + 4 * 48)
#define R_STATUS_NEXT   0x14C
#define R_STATUS_NEXT1  0x150
#define R_MATRIX_IN0    0x154
#define R_MATRIX_IN255  0x550
#define R_MATRIX_OUT0   0x554
#define R_MATRIX_OUT48  0x614
#define MATRIX_OUT_RESET 0x100
#define R_DATE          0x6FC

#define PIN_INT_TYPE(v) (((v) >> 7) & 0x7)
#define PIN_INT_ENA(v)  (((v) >> 13) & 0x1f)
#define PIN_WAKEUP_EN   BIT(10)

#define LO32(v) ((uint32_t)(v))
#define HI32(v) ((uint32_t)((v) >> 32))
#define PIN_MASK ((1ULL << ESP32S3_GPIO_COUNT) - 1)

static uint64_t gpio_in(ESP32S3GPIOState *s)
{
    uint64_t own = s->out_reg & s->enable & ~s->ext_driven;
    uint64_t floating = ~s->ext_driven & ~s->enable;
    return ((s->ext_level & s->ext_driven) | own | floating) & PIN_MASK;
}

/* Based on kycube patch 0031. Decode once on PINn writes, rather than
 * walking all 49 pins on every external level and output write. */
static void gpio_decode_pin(ESP32S3GPIOState *s, unsigned pin, uint32_t value)
{
    uint64_t bit = 1ULL << pin;
    unsigned old_type = PIN_INT_TYPE(s->pin[pin]);
    unsigned type = PIN_INT_TYPE(value);

    s->int_type[old_type] &= ~bit;
    s->int_type[type] |= bit;
    s->int_enabled = (s->int_enabled & ~bit) |
                     ((type && PIN_INT_ENA(value)) ? bit : 0);
    s->wake_enabled = (s->wake_enabled & ~bit) |
                      ((value & PIN_WAKEUP_EN) ? bit : 0);
    s->pin[pin] = value;
}

/* Latch edges/levels into STATUS and drive the interrupt line. */
static void gpio_update(ESP32S3GPIOState *s)
{
    uint64_t old_in = s->last_in;
    uint64_t old_out = s->last_out;
    uint64_t in = gpio_in(s);
    uint64_t rise = in & ~s->last_in, fall = ~in & s->last_in;

    s->status |= (rise & s->int_type[1]) |
                 (fall & s->int_type[2]) |
                 ((rise | fall) & s->int_type[3]) |
                 (~in & s->int_type[4]) |
                 (in & s->int_type[5]);
    s->last_in = in;

    /* A pin that isn't an output floats high (pull-up), so devices see it released. */
    uint64_t out = (s->out_reg & s->enable) | ~s->enable;
    uint64_t changed = (out ^ s->last_out) & PIN_MASK;
    uint64_t trace_changed = ((old_in ^ in) | (old_out ^ out)) & s->trace_mask;
    if (trace_changed) {
        qemu_log_mask(LOG_GUEST_ERROR,
                      "ESP32S3_GPIO: traced=0x%013" PRIx64
                      " changed=0x%013" PRIx64
                      " in=0x%013" PRIx64 " out=0x%013" PRIx64 "\n",
                      s->trace_mask, trace_changed, in, out);
    }
    s->last_out = out;
    for (int i = 0; changed; i++, changed >>= 1) {
        if (changed & 1) {
            qemu_set_irq(s->out[i], (out >> i) & 1);
        }
    }
    qemu_set_irq(s->irq, (s->status & s->int_enabled) != 0);

    uint32_t pads = in & ((1u << ESP32S3_GPIO_RTC_PAD_COUNT) - 1);
    uint32_t pads_changed = pads ^ s->last_pad;
    s->last_pad = pads;
    for (int i = 0; pads_changed; i++, pads_changed >>= 1) {
        if (pads_changed & 1) {
            qemu_set_irq(s->rtc_pad[i], (pads >> i) & 1);
        }
    }

    /* Light-sleep GPIO wakeup only supports level triggers (4 low, 5 high). */
    bool wake = (s->wake_enabled &
                 ((~in & s->int_type[4]) | (in & s->int_type[5]))) != 0;
    qemu_set_irq(s->wake, wake);
}

static void gpio_set_in(void *opaque, int n, int level)
{
    ESP32S3GPIOState *s = opaque;
    s->ext_driven |= 1ULL << n;
    s->ext_level = (s->ext_level & ~(1ULL << n)) | ((uint64_t)(level != 0) << n);
    gpio_update(s);
}

static uint64_t gpio_read(void *opaque, hwaddr addr, unsigned int size)
{
    ESP32S3GPIOState *s = opaque;

    if (addr >= R_PIN0 && addr <= R_PIN48) {
        return s->pin[(addr - R_PIN0) / 4];
    }
    if (addr >= R_MATRIX_IN0 && addr <= R_MATRIX_IN255) {
        return s->matrix_in[(addr - R_MATRIX_IN0) / 4];
    }
    if (addr >= R_MATRIX_OUT0 && addr <= R_MATRIX_OUT48) {
        return s->matrix_out[(addr - R_MATRIX_OUT0) / 4];
    }
    switch (addr) {
    case R_OUT:            return LO32(s->out_reg);
    case R_OUT1:           return HI32(s->out_reg);
    case R_ENABLE:         return LO32(s->enable);
    case R_ENABLE1:        return HI32(s->enable);
    case R_STRAP:          return s->strap_mode;
    case R_IN: {
        uint32_t in = LO32(gpio_in(s));
        if (s->trace_mask && s->trace_reads < 4096) {
            qemu_log_mask(LOG_GUEST_ERROR,
                          "ESP32S3_GPIO: read IN value=0x%08x traced=0x%013" PRIx64 "\n",
                          in, s->trace_mask);
            s->trace_reads++;
        }
        return in;
    }
    case R_IN1:            return HI32(gpio_in(s));
    case R_STATUS:         return LO32(s->status);
    case R_STATUS1:        return HI32(s->status);
    case R_PCPU_INT:       return LO32(s->status & s->int_enabled);
    case R_PCPU_INT1:      return HI32(s->status & s->int_enabled);
    case R_STATUS_NEXT:    return LO32(s->status);
    case R_STATUS_NEXT1:   return HI32(s->status);
    case R_DATE:           return 0x1907040;
    }
    return 0;
}

static void set_lo(uint64_t *r, uint32_t v) { *r = (*r & ~0xffffffffULL) | v; }
static void set_hi(uint64_t *r, uint32_t v) { *r = (*r & 0xffffffffULL) | ((uint64_t)v << 32); }

static void gpio_write(void *opaque, hwaddr addr, uint64_t value, unsigned int size)
{
    ESP32S3GPIOState *s = opaque;
    uint64_t v = (uint32_t)value;

    if (addr >= R_PIN0 && addr <= R_PIN48) {
        gpio_decode_pin(s, (addr - R_PIN0) / 4, value);
        gpio_update(s);
        return;
    }
    if (addr >= R_MATRIX_IN0 && addr <= R_MATRIX_IN255) {
        s->matrix_in[(addr - R_MATRIX_IN0) / 4] = v & 0xff;
        return;
    }
    if (addr >= R_MATRIX_OUT0 && addr <= R_MATRIX_OUT48) {
        s->matrix_out[(addr - R_MATRIX_OUT0) / 4] = v & 0xfff;
        return;
    }
    switch (addr) {
    case R_OUT:           set_lo(&s->out_reg, v); break;
    case R_OUT_W1TS:      s->out_reg |= v; break;
    case R_OUT_W1TC:      s->out_reg &= ~v; break;
    case R_OUT1:          set_hi(&s->out_reg, v); break;
    case R_OUT1_W1TS:     s->out_reg |= v << 32; break;
    case R_OUT1_W1TC:     s->out_reg &= ~(v << 32); break;
    case R_ENABLE:        set_lo(&s->enable, v); break;
    case R_ENABLE_W1TS:   s->enable |= v; break;
    case R_ENABLE_W1TC:   s->enable &= ~v; break;
    case R_ENABLE1:       set_hi(&s->enable, v); break;
    case R_ENABLE1_W1TS:  s->enable |= v << 32; break;
    case R_ENABLE1_W1TC:  s->enable &= ~(v << 32); break;
    case R_STATUS:        set_lo(&s->status, v); break;
    case R_STATUS_W1TS:   s->status |= v; break;
    case R_STATUS_W1TC:   s->status &= ~v; break;
    case R_STATUS1:       set_hi(&s->status, v); break;
    case R_STATUS1_W1TS:  s->status |= v << 32; break;
    case R_STATUS1_W1TC:  s->status &= ~(v << 32); break;
    default:
        return;
    }
    gpio_update(s);
}

static const MemoryRegionOps gpio_ops = {
    .read = gpio_read,
    .write = gpio_write,
    .endianness = DEVICE_LITTLE_ENDIAN,
};

/* Preserve the pad configuration written by ESP-IDF read-modify-write
 * operations. Pad-specific power-on defaults and electrical muxing are
 * not modeled; unprogrammed words start at zero. */
static uint64_t iomux_read(void *opaque, hwaddr addr, unsigned int size)
{
    ESP32S3GPIOState *s = opaque;
    return s->mux[addr / 4];
}

static void iomux_write(void *opaque, hwaddr addr, uint64_t value,
                        unsigned int size)
{
    ESP32S3GPIOState *s = opaque;
    s->mux[addr / 4] = value & 0xffff;
}

static const MemoryRegionOps iomux_ops = {
    .read = iomux_read,
    .write = iomux_write,
    .endianness = DEVICE_LITTLE_ENDIAN,
    .valid.min_access_size = 4,
    .valid.max_access_size = 4,
};

static void esp32s3_gpio_reset_hold(Object *obj, ResetType type)
{
    ESP32S3GPIOState *s = ESP32S3_GPIO(obj);
    s->out_reg = s->enable = s->status = 0;
    s->trace_reads = 0;
    memset(s->pin, 0, sizeof(s->pin));
    memset(s->matrix_in, 0, sizeof(s->matrix_in));
    memset(s->mux, 0, sizeof(s->mux));
    for (int i = 0; i < ESP32S3_GPIO_COUNT; i++) {
        s->matrix_out[i] = MATRIX_OUT_RESET;
    }
    memset(s->int_type, 0, sizeof(s->int_type));
    s->int_type[0] = PIN_MASK;
    s->int_enabled = s->wake_enabled = 0;
    s->last_in = gpio_in(s);
}

static void esp32s3_gpio_reset_exit(Object *obj, ResetType type)
{
    ESP32S3GPIOState *s = ESP32S3_GPIO(obj);

    /*
     * Board wiring may be connected after the initial input callbacks have
     * cached released outputs. Publish every pull-up after all devices reset.
     */
    s->last_out = 0;
    s->last_pad = ~(uint32_t)gpio_in(s);
    gpio_update(s);
}

static void esp32s3_gpio_init(Object *obj)
{
    ESP32S3GPIOState *s = ESP32S3_GPIO(obj);
    SysBusDevice *sbd = SYS_BUS_DEVICE(obj);

    memory_region_init_io(&s->iomem, obj, &gpio_ops, s, TYPE_ESP32S3_GPIO, 0x1000);
    sysbus_init_mmio(sbd, &s->iomem);
    memory_region_init_io(&s->iomux, obj, &iomux_ops, s,
                          "esp32s3.iomux", sizeof(s->mux));
    sysbus_init_mmio(sbd, &s->iomux);
    sysbus_init_irq(sbd, &s->irq);
    qdev_init_gpio_in_named(DEVICE(obj), gpio_set_in, ESP32S3_GPIO_IN, ESP32S3_GPIO_COUNT);
    qdev_init_gpio_out_named(DEVICE(obj), s->out, ESP32S3_GPIO_OUT, ESP32S3_GPIO_COUNT);
    qdev_init_gpio_out_named(DEVICE(obj), &s->wake, ESP32S3_GPIO_WAKE, 1);
    qdev_init_gpio_out_named(DEVICE(obj), s->rtc_pad, ESP32S3_GPIO_RTC_PAD,
                             ESP32S3_GPIO_RTC_PAD_COUNT);
}

static const Property esp32s3_gpio_properties[] = {
    DEFINE_PROP_UINT32("strap_mode", ESP32S3GPIOState, strap_mode, ESP32S3_STRAP_MODE_FLASH_BOOT),
    DEFINE_PROP_UINT64("trace-mask", ESP32S3GPIOState, trace_mask, 0),
};

static void esp32s3_gpio_class_init(ObjectClass *klass, const void *data)
{
    DeviceClass *dc = DEVICE_CLASS(klass);
    ResettableClass *rc = RESETTABLE_CLASS(klass);

    rc->phases.hold = esp32s3_gpio_reset_hold;
    rc->phases.exit = esp32s3_gpio_reset_exit;
    device_class_set_props(dc, esp32s3_gpio_properties);
}

static const TypeInfo esp32s3_gpio_info = {
    .name = TYPE_ESP32S3_GPIO,
    .parent = TYPE_SYS_BUS_DEVICE,
    .instance_size = sizeof(ESP32S3GPIOState),
    .instance_init = esp32s3_gpio_init,
    .class_init = esp32s3_gpio_class_init,
};

static void esp32s3_gpio_register_types(void)
{
    type_register_static(&esp32s3_gpio_info);
}

type_init(esp32s3_gpio_register_types)
