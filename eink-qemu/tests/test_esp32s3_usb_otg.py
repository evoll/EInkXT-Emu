"""ESP32-S3 DWC2 device controller and built-in descriptor host.

No proprietary firmware required: drive the same MMIO/DMA and FIFO interface
that TinyUSB uses and observe the virtual bus, IRQ and reset state.
"""
import importlib
import json

boot = importlib.import_module('eink-qemu.tests.test_x4pro_boot')
OTG = 0x60080000
WRAP = 0x60039000
RTC = 0x60008120
RAM = 0x3fc90000
PATH = '/machine/soc/usb-otg'
DESC = bytes.fromhex('12 01 00 02 00 00 00 40 3a 30 02 40 00 01 01 02 03 01')
ENA_CNAK = (1 << 31) | (1 << 26)


class USBOTG(boot.StockBootHarness):
    def reg(self, offset, value=None):
        if value is None:
            return self.read(OTG + offset)
        self.write(OTG + offset, value)

    def state(self):
        return json.loads(self.qmp('qom-get', path=PATH, property='state'))

    def step(self, ns=1000000):
        self.command(f'clock_step {ns}')

    def connect(self, dma):
        self.write(RTC, 0x180000)
        self.reg(0x804, 2)  # DCTL.SFTDISCON
        self.reg(0x10, 1)  # core reset, self-clearing
        self.reg(0x10, 0x30)  # FIFO flush
        self.reg(8, 0x21 if dma else 1)
        self.reg(0x18, 0x3010 | (1 << 19) | (1 << 18))
        self.reg(0x810, 1)  # DIEPMSK transfer complete
        self.reg(0x814, 9)  # DOEPMSK setup + transfer complete
        self.reg(0x81c, 0x10001)
        self.reg(0x804, 0)
        self.assertTrue(self.state()['dp_pullup'])

    def start_host(self, dma):
        self.connect(dma)
        self.step(100000000)
        self.assertFalse(self.state()['irq'])
        self.assertEqual(self.state()['host']['step'], 'idle')
        self.qmp('qom-set', path=PATH, property='host', value='enumerate')
        self.step()
        self.assertTrue(self.reg(0x14) & 0x1000)
        self.assertTrue(self.state()['irq'])
        self.reg(0x14, 0x1000)
        self.assertFalse(self.state()['irq'])
        self.step(10000000)
        self.assertTrue(self.reg(0x14) & 0x2000)
        self.reg(0x14, 0x2000)
        self.reg(0xb10, (3 << 29) | (1 << 19) | 24)
        self.reg(0xb14, RAM)
        self.reg(0xb00, ENA_CNAK)
        self.step()

    def finish_host(self):
        self.reg(0xb10, 1 << 19)
        self.reg(0xb00, ENA_CNAK)
        self.step()
        self.assertEqual(self.state()['host']['step'], 'done')
        self.assertEqual(bytes.fromhex(self.state()['host']['descriptor']), DESC)

    def test_reset_defaults_and_phy_mux(self):
        self.assertEqual(self.reg(0x40), 0x4f54400a)
        self.assertEqual(self.reg(0x48), 0x224dd930)
        self.assertEqual(self.reg(0x4c), 0x010004b5)
        self.assertEqual(self.reg(0x10), 0x80000000)
        self.assertEqual(self.read(WRAP), 0x001c0000)
        self.assertEqual(self.read(RTC), 0)
        self.reg(0x40, 0)
        self.assertEqual(self.reg(0x40), 0x4f54400a)
        self.connect(True)
        self.assertEqual(self.read(RTC), 0x180000)
        self.assertEqual(self.state()['phy'], 'otg')
        self.write(WRAP, 0)
        self.assertFalse(self.state()['dp_pullup'])
        self.qmp('system_reset')
        self.assertEqual(self.read(RTC), 0)
        self.assertEqual(self.read(WRAP), 0x001c0000)
        self.assertFalse(self.state()['irq'])

    def test_dma_descriptor(self):
        self.start_host(True)
        self.assertEqual(self.command(f'read {RAM:#x} 8')[0], '0x8006000100004000')
        self.assertTrue(self.reg(0xb08) & 8)
        self.reg(0xb08, 8)
        self.command(f'write {RAM+64:#x} {len(DESC)} 0x{DESC.hex()}')
        self.reg(0x910, (1 << 19) | len(DESC))
        self.reg(0x914, RAM + 64)
        self.reg(0x900, ENA_CNAK)
        self.step()
        self.assertTrue(self.reg(0x908) & 1)
        self.reg(0x908, 1)
        self.finish_host()
        self.assertTrue(self.reg(0xb08) & 1)

    def test_slave_fifo_descriptor(self):
        self.start_host(False)
        self.assertTrue(self.reg(0x14) & 16)
        self.assertEqual(self.reg(0x20), (6 << 17) | (8 << 4))
        self.assertEqual(self.reg(0x1000), 0x01000680)
        self.assertEqual(self.reg(0x1000), 0x00400000)
        self.assertEqual(self.reg(0x20), 4 << 17)
        self.assertFalse(self.reg(0x14) & 16)
        self.reg(0x910, (1 << 19) | len(DESC))
        self.reg(0x900, ENA_CNAK)
        for i in range(0, len(DESC), 4):
            self.reg(0x1000, int.from_bytes(DESC[i:i+4], 'little'))
        self.step()
        self.finish_host()

    def test_nak_and_flush(self):
        self.connect(False)
        self.reg(0x804, 1 << 7)
        self.assertTrue(self.reg(0x14) & (1 << 6))
        self.reg(0x804, 1 << 8)
        self.assertFalse(self.reg(0x14) & (1 << 6))
        self.reg(0x900, ENA_CNAK)
        self.reg(0x900, 1 << 30)
        self.assertFalse(self.reg(0x900) & (1 << 31))
        self.assertTrue(self.reg(0x908) & 2)
        self.reg(0x908, 2)
        self.assertFalse(self.reg(0x908) & 2)


class ClassicUSBOTG(USBOTG):
    machine = 'x4classic'


class PiccoUSBOTG(USBOTG):
    machine = 'picco'
