/*
 * ESP32-S3 Bluetooth controller register interface.
 *
 * Models exchange-memory configuration and the sampled Bluetooth clock.
 * RF packet transmission and reception are not implemented.
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#include "qemu/osdep.h"
#include "qemu/module.h"
#include "qemu/timer.h"
#include "hw/core/sysbus.h"
#include "hw/core/irq.h"
#include "hw/core/qdev-properties.h"

#define TYPE_ESP32S3_BLE "misc.esp32s3.ble"
OBJECT_DECLARE_SIMPLE_TYPE(Esp32s3BleState, ESP32S3_BLE)

#define REG_SIZE 0x1000
#define R_CONTROL 0x00
#define R_VERSION 0x04
#define R_BASETIMECNT 0x1c
#define R_FINETIMECNT 0x20
#define R_INT_ENABLE 0x0c
#define R_INT_STATUS 0x10
#define R_INT_RAW 0x14
#define R_INT_ACK 0x18
#define R_CLOCK_CORR 0x44
#define R_SLEEP_CTRL 0x48
#define R_EVENT_FIFO 0x2d8
#define IRQ_WAKE BIT(3)
#define IRQ_CLOCK BIT(0)
#define FIFO_ENABLE BIT(31)
#define FIFO_COUNT BIT(5)
#define FIFO_POP BIT(0)
#define SAMPLE_CLOCK BIT(31)
#define SOFT_RESET BIT(31)

struct Esp32s3BleState {
    SysBusDevice parent_obj;
    MemoryRegion iomem;
    uint32_t regs[REG_SIZE / 4];
    bool wake_events;
    qemu_irq irq;
    QEMUTimer timer;
    QEMUTimer sleep_timer;
    uint32_t pending;
    uint32_t event;
    uint32_t scheduled;
};

static void ble_update_irq(Esp32s3BleState *s)
{
    uint32_t enabled = s->pending & s->regs[R_INT_ENABLE / 4];

    if (!s->event && enabled && (s->regs[R_EVENT_FIFO / 4] & FIFO_ENABLE)) {
        s->event = enabled;
    }
    qemu_set_irq(s->irq, enabled != 0);
}

static void ble_event(void *opaque)
{
    Esp32s3BleState *s = opaque;

    s->pending |= s->scheduled;
    s->scheduled = 0;
    ble_update_irq(s);
}

static void ble_sleep_expired(void *opaque)
{
    Esp32s3BleState *s = opaque;

    if (s->regs[R_INT_ENABLE / 4] == IRQ_WAKE) {
        s->pending |= IRQ_WAKE;
        ble_update_irq(s);
    }
}

static void ble_schedule(Esp32s3BleState *s, uint32_t event)
{
    /* Complete on the next half-slot boundary in virtual time. */
    int64_t now = qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL);

    timer_del(&s->sleep_timer);
    s->scheduled |= event;
    timer_mod_ns(&s->timer, (now / 312500 + 1) * 312500);
}

static uint64_t ble_read(void *opaque, hwaddr addr, unsigned size)
{
    Esp32s3BleState *s = opaque;

    if (addr == R_VERSION) {
        return 0x09001b00;
    }
    if (s->wake_events) {
        switch (addr) {
        case R_INT_RAW:
            return s->pending;
        case R_INT_STATUS:
            return s->pending & s->regs[R_INT_ENABLE / 4];
        case R_EVENT_FIFO:
            return s->regs[addr / 4] |
                (s->event ? FIFO_COUNT | (s->event << 10) : 0);
        }
    }
    return s->regs[addr / 4];
}

static void ble_write(void *opaque, hwaddr addr, uint64_t value, unsigned size)
{
    Esp32s3BleState *s = opaque;

    if (addr == R_VERSION) {
        return;
    }
    if (s->wake_events) {
        switch (addr) {
        case R_CONTROL:
            if (value & SOFT_RESET) {
                timer_del(&s->timer);
                timer_del(&s->sleep_timer);
                s->pending = s->scheduled = s->event = 0;
                /* A controller restart must permit a fresh transition
                 * from disabled to wake-only. Flush the pending event
                 * without disabling the configured event FIFO. */
                s->regs[R_INT_ENABLE / 4] = 0;
                ble_update_irq(s);
            }
            break;
        case R_INT_ENABLE:
            /* The low-power counter is not modeled. When the driver enters
             * wake-only mode from a disabled mask, bound sleep to 25 ms of
             * virtual time. A software wake or clock correction cancels it. */
            if (value == s->regs[R_INT_ENABLE / 4]) {
                /* A repeated mask write is not a new sleep transition. */
                return;
            }
            timer_del(&s->sleep_timer);
            /* A software wake is queued for the next half-slot. Retiring
             * the wake mask must also cancel this synthetic completion,
             * even when a clock correction shares its timer. Leave any
             * already latched raw interrupts for the guest to acknowledge. */
            if (!(value & IRQ_WAKE)) {
                s->scheduled &= ~IRQ_WAKE;
                if (!s->scheduled) {
                    timer_del(&s->timer);
                }
            }
            if (value == IRQ_WAKE && !s->regs[R_INT_ENABLE / 4]) {
                timer_mod_ns(&s->sleep_timer,
                             qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) + 25000000);
            }
            s->regs[addr / 4] = value;
            ble_update_irq(s);
            return;
        case R_INT_ACK:
            s->pending &= ~value;
            ble_update_irq(s);
            return;
        case R_EVENT_FIFO:
            s->regs[addr / 4] = value & (FIFO_ENABLE | 0x1e);
            if (value & FIFO_POP) {
                s->event = 0;
            }
            return;
        case R_SLEEP_CTRL:
            if ((value & BIT(4)) && (s->regs[R_INT_ENABLE / 4] & IRQ_WAKE)) {
                ble_schedule(s, IRQ_WAKE);
                value &= ~BIT(4);
            }
            break;
        case R_CLOCK_CORR:
            if (value & BIT(31)) {
                ble_schedule(s, IRQ_CLOCK);
                value &= ~BIT(31);
            }
            break;
        }
    }
    if (addr == R_CONTROL) {
        /* The controller's software-reset request completes synchronously. */
        s->regs[addr / 4] = value & ~SOFT_RESET;
    } else if (addr == R_BASETIMECNT && (value & SAMPLE_CLOCK)) {
        /* Half-slot count and a descending half-microsecond fine counter. */
        uint64_t ticks = qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) / 500;
        s->regs[R_BASETIMECNT / 4] = (ticks / 625) & 0x0fffffff;
        s->regs[R_FINETIMECNT / 4] = 624 - ticks % 625;
    } else {
        s->regs[addr / 4] = value;
    }
}

static const MemoryRegionOps ble_ops = {
    .read = ble_read,
    .write = ble_write,
    .endianness = DEVICE_LITTLE_ENDIAN,
    .valid.min_access_size = 4,
    .valid.max_access_size = 4,
};

static void ble_reset(DeviceState *dev)
{
    Esp32s3BleState *s = ESP32S3_BLE(dev);

    timer_del(&s->timer);
    timer_del(&s->sleep_timer);
    s->pending = s->scheduled = s->event = 0;
    memset(s->regs, 0, sizeof(s->regs));
    qemu_irq_lower(s->irq);
}

static void ble_init(Object *obj)
{
    Esp32s3BleState *s = ESP32S3_BLE(obj);

    memory_region_init_io(&s->iomem, obj, &ble_ops, s, TYPE_ESP32S3_BLE, REG_SIZE);
    timer_init_ns(&s->timer, QEMU_CLOCK_VIRTUAL, ble_event, s);
    timer_init_ns(&s->sleep_timer, QEMU_CLOCK_VIRTUAL, ble_sleep_expired, s);
    sysbus_init_irq(SYS_BUS_DEVICE(obj), &s->irq);
    sysbus_init_mmio(SYS_BUS_DEVICE(obj), &s->iomem);
}

static const Property ble_properties[] = {
    DEFINE_PROP_BOOL("wake-events", Esp32s3BleState, wake_events, false),
};

static void ble_class_init(ObjectClass *klass, const void *data)
{
    device_class_set_props(DEVICE_CLASS(klass), ble_properties);
    device_class_set_legacy_reset(DEVICE_CLASS(klass), ble_reset);
}

static const TypeInfo ble_info = {
    .name = TYPE_ESP32S3_BLE,
    .parent = TYPE_SYS_BUS_DEVICE,
    .instance_size = sizeof(Esp32s3BleState),
    .instance_init = ble_init,
    .class_init = ble_class_init,
};

static void ble_register_types(void)
{
    type_register_static(&ble_info);
}

type_init(ble_register_types)
