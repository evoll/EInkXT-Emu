"""ESP32-S3 cache enable and core bus gates are separate registers."""
from importlib import import_module
import unittest

boot = import_module('eink-qemu.tests.test_x4pro_boot')


@unittest.skipUnless(boot.QEMU.exists(), 'build qemu-system-xtensa first')
class CacheControl(unittest.TestCase):
    setUp = boot.StockBootPeripherals.setUp
    stop = boot.StockBootPeripherals.stop
    qmp = boot.StockBootPeripherals.qmp
    command = boot.StockBootPeripherals.command
    read = boot.StockBootPeripherals.read
    write = boot.StockBootPeripherals.write

    def test_enabling_core_bus_preserves_cache_enable(self):
        # IDF opens both core buses after enabling the cache. SPI rejects
        # PSRAM transactions when the separate CTRL.ENABLE bit reads zero.
        for ctrl in [0x600c4000, 0x600c4060]:
            with self.subTest(ctrl=hex(ctrl)):
                self.write(ctrl, 1)
                self.write(ctrl + 4, 0)
                self.assertEqual(self.read(ctrl) & 1, 1)
                self.assertEqual(self.read(ctrl + 4), 0)
                for gates in [1, 2, 3]:
                    self.write(ctrl + 4, gates)
                    self.assertEqual(self.read(ctrl + 4), gates)
                    self.assertEqual(self.read(ctrl) & 1, 1)
                self.write(ctrl, 0)
                self.assertEqual(self.read(ctrl) & 1, 0)
                self.assertEqual(self.read(ctrl + 4), 3)

    def test_reset_clears_enable_and_shuts_core_buses(self):
        for ctrl in [0x600c4000, 0x600c4060]:
            self.write(ctrl, 1)
            self.write(ctrl + 4, 0)
        self.qmp('system_reset')
        for ctrl in [0x600c4000, 0x600c4060]:
            self.assertEqual(self.read(ctrl) & 1, 0)
            self.assertEqual(self.read(ctrl + 4), 3)

    def test_lock_unlock_and_occupy_complete(self):
        # ROM Cache_Occupy_Items and IDF lock/unlock poll DONE.
        for ctrl in [0x600c401c, 0x600c407c]:
            with self.subTest(ctrl=hex(ctrl)):
                self.assertEqual(self.read(ctrl) & 7, 4)
                self.write(ctrl + 4, 0x3c010000)
                self.write(ctrl + 8, 0x20)
                self.assertEqual(self.read(ctrl + 4), 0x3c010000)
                self.assertEqual(self.read(ctrl + 8), 0x20)
                for command in [1, 2, 3]:
                    self.write(ctrl, command)
                    self.assertEqual(self.read(ctrl) & 7, 4)
                    self.assertEqual(self.read(ctrl) & 7, 4)
        self.write(0x600c4034, 1)
        self.assertEqual(self.read(0x600c4034) & 3, 2)
