"""Xteink X4 Classic board wiring without proprietary firmware.

Build qemu-system-xtensa first, then run:
    python3 -m unittest eink-qemu.tests.test_x4classic_boot
"""
import os
import json
from pathlib import Path
import select
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
QEMU = Path(os.environ.get('QEMU_XTENSA', ROOT / 'build/qemu-system-xtensa'))


@unittest.skipUnless(QEMU.exists(), 'build qemu-system-xtensa first')
class X4ClassicBoard(unittest.TestCase):
    GPIO = 0x60004000
    GPIO_IN = GPIO + 0x3c

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        flash = Path(self.directory.name) / 'flash.bin'
        sdcard = Path(self.directory.name) / 'sd.img'
        with sdcard.open('wb') as card:
            card.truncate(1024 * 1024)
        data = bytearray(b'\xff' * 0x1000000)
        data[0x10000:0x10008] = bytes.fromhex('123456789abcdef0')
        flash.write_bytes(data)
        self.err = tempfile.TemporaryFile()
        self.addCleanup(self.err.close)
        monitor = Path(self.directory.name) / 'qmp'
        for suffix in ['in', 'out']:
            os.mkfifo(f'{monitor}.{suffix}')
        self.qmp_in = os.fdopen(os.open(f'{monitor}.in', os.O_RDWR), 'w')
        self.qmp_out = os.fdopen(os.open(f'{monitor}.out', os.O_RDWR), 'rb', buffering=0)
        self.addCleanup(self.qmp_in.close)
        self.addCleanup(self.qmp_out.close)
        self.proc = subprocess.Popen([
            str(QEMU), '-machine', 'x4classic,panel=uc8279-68', '-accel', 'qtest',
            '-display', 'none', '-monitor', 'none', '-serial', 'none',
            '-nic', 'none', '-qtest', 'stdio',
            *(['-global', 'x4classic-keys.min-tap-ms=60',
                '-global', 'x4classic-keys.min-back-ms=100',
                '-global', 'x4classic-keys.min-gap-ms=40']
              if self._testMethodName == 'test_front_keys_keep_short_taps_visible' else []),
            '-chardev', f'pipe,id=qmp,path={monitor}', '-mon', 'chardev=qmp,mode=control',
            '-drive', f'file={flash},if=mtd,format=raw',
            '-drive', f'file={sdcard},if=sd,format=raw',
        ], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err,
            text=True, bufsize=1)
        self.addCleanup(self.stop)
        self.assertTrue(select.select([self.qmp_out], [], [], 5)[0])
        self.assertIn('QMP', json.loads(self.qmp_out.readline()))
        self.qmp('qmp_capabilities')

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()

    def qmp(self, command, **arguments):
        self.qmp_in.write(json.dumps({'execute': command, 'arguments': arguments}) + '\n')
        self.qmp_in.flush()
        while True:
            self.assertTrue(select.select([self.qmp_out], [], [], 5)[0])
            reply = json.loads(self.qmp_out.readline())
            if 'event' not in reply:
                self.assertIn('return', reply)
                return reply['return']

    def write(self, address, value):
        self.proc.stdin.write(f'writel {address:#x} {value:#x}\n')
        self.proc.stdin.flush()
        self.assertTrue(select.select([self.proc.stdout], [], [], 5)[0])
        response = self.proc.stdout.readline().strip()
        self.assertTrue(response.startswith('OK'), response)

    def read(self, address):
        self.proc.stdin.write(f'readl {address:#x}\n')
        self.proc.stdin.flush()
        self.assertTrue(select.select([self.proc.stdout], [], [], 5)[0])
        response = self.proc.stdout.readline().strip()
        self.assertTrue(response.startswith('OK'), response)
        return int(response.split()[1], 0)

    def test_seven_active_low_keys_keep_verified_gpio_mapping(self):
        # The six non-power buttons and Power are exposed as QOM properties.
        mapping = {
            'up': 0, 'down': 7, 'left': 5, 'right': 2,
            'confirm': 8, 'back': 9, 'power': 3,
        }
        baseline = self.read(self.GPIO_IN)
        for name, pin in mapping.items():
            with self.subTest(key=name, gpio=pin):
                mask = 1 << pin
                if name == 'power':
                    self.assertEqual(baseline & mask, 0,
                                     'Power GPIO3 must be held low during cold boot')
                    self.qmp('qom-set', path='/machine/x4classic-keys', property=name, value=True)
                    self.assertIs(self.qmp('qom-get', path='/machine/x4classic-keys', property=name), True)
                    self.qmp('qom-set', path='/machine/x4classic-keys', property=name, value=False)
                    self.assertIs(self.qmp('qom-get', path='/machine/x4classic-keys', property=name), False)
                    self.assertEqual(self.read(self.GPIO_IN) & mask, 0,
                                     'synthetic cold-boot hold must keep Power GPIO3 low')
                    continue
                self.assertNotEqual(baseline & mask, 0, f'{name} GPIO{pin} must idle high')
                self.qmp('qom-set', path='/machine/x4classic-keys', property=name, value=True)
                self.assertEqual(self.read(self.GPIO_IN) & mask, 0,
                                 f'{name} must pull GPIO{pin} low')
                self.qmp('qom-set', path='/machine/x4classic-keys', property=name, value=False)
                self.assertNotEqual(self.read(self.GPIO_IN) & mask, 0,
                                    f'{name} must release GPIO{pin}')

    def test_host_keyboard_events_drive_all_active_low_gpio_pins(self):
        # Exercise the same QEMU input-event path used by the desktop and WASM
        # frontends, not only the device's direct QOM test properties.
        mapping = {
            'up': ('up', 0), 'down': ('down', 7),
            'left': ('left', 5), 'right': ('right', 2),
            'confirm': ('ret', 8), 'back': ('esc', 9), 'power': ('p', 3),
        }
        for name, (qcode, pin) in mapping.items():
            with self.subTest(key=name, qcode=qcode, gpio=pin):
                mask = 1 << pin
                baseline = self.read(self.GPIO_IN)
                if name == 'power':
                    self.assertEqual(baseline & mask, 0,
                                     'Power GPIO3 is held low by cold-boot emulation')
                else:
                    self.assertNotEqual(baseline & mask, 0,
                                        f'{name} GPIO{pin} must idle high')
                self.qmp('input-send-event', events=[{
                    'type': 'key',
                    'data': {'down': True, 'key': {'type': 'qcode', 'data': qcode}},
                }])
                if name == 'power':
                    self.assertIs(self.qmp('qom-get', path='/machine/x4classic-keys', property='power'), True)
                else:
                    self.assertEqual(self.read(self.GPIO_IN) & mask, 0,
                                     f'host {qcode} press must pull {name} GPIO{pin} low')
                self.qmp('input-send-event', events=[{
                    'type': 'key',
                    'data': {'down': False, 'key': {'type': 'qcode', 'data': qcode}},
                }])
                if name == 'power':
                    self.assertIs(self.qmp('qom-get', path='/machine/x4classic-keys', property='power'), False)
                    self.assertEqual(self.read(self.GPIO_IN) & mask, 0,
                                     'synthetic cold-boot hold must keep Power GPIO3 low')
                else:
                    self.assertNotEqual(self.read(self.GPIO_IN) & mask, 0,
                                        f'host {qcode} release must restore {name} GPIO{pin} high')

    def clock_step(self, ns):
        self.proc.stdin.write(f'clock_step {ns}\n')
        self.proc.stdin.flush()
        self.assertTrue(select.select([self.proc.stdout], [], [], 5)[0])
        response = self.proc.stdout.readline().strip()
        self.assertTrue(response.startswith('OK'), response)

    def test_front_keys_keep_short_taps_visible(self):
        path = '/machine/x4classic-keys'
        for name, pin, duration in [('confirm', 8, 60), ('back', 9, 100)]:
            with self.subTest(key=name):
                mask = 1 << pin
                self.assertNotEqual(self.read(self.GPIO_IN) & mask, 0)
                self.qmp('qom-set', path=path, property=name, value=True)
                self.qmp('qom-set', path=path, property=name, value=False)
                self.assertEqual(self.read(self.GPIO_IN) & mask, 0)
                self.clock_step((duration - 1) * 1_000_000)
                self.assertEqual(self.read(self.GPIO_IN) & mask, 0)
                self.clock_step(1_000_000)
                self.assertNotEqual(self.read(self.GPIO_IN) & mask, 0)
                # A second tap queued during the release gap stays distinct.
                for _ in range(2):
                    self.qmp('qom-set', path=path, property=name, value=True)
                    self.qmp('qom-set', path=path, property=name, value=False)
                for _ in range(2):
                    self.clock_step(39_000_000)
                    self.assertNotEqual(self.read(self.GPIO_IN) & mask, 0)
                    self.clock_step(1_000_000)
                    self.assertEqual(self.read(self.GPIO_IN) & mask, 0)
                    self.clock_step(duration * 1_000_000)
                    self.assertNotEqual(self.read(self.GPIO_IN) & mask, 0)
                self.clock_step(40_000_000)
                # A long hold releases immediately; it must not become a repeat.
                self.qmp('qom-set', path=path, property=name, value=True)
                self.clock_step(100_000_000)
                self.qmp('qom-set', path=path, property=name, value=False)
                self.assertNotEqual(self.read(self.GPIO_IN) & mask, 0)
        self.qmp('qom-set', path=path, property='up', value=True)
        self.qmp('qom-set', path=path, property='up', value=False)
        self.assertNotEqual(self.read(self.GPIO_IN) & 1, 0)

    def test_preflight_release_does_not_release_a_physical_power_press(self):
        path = '/machine/x4classic-keys'
        mask = 1 << 3
        self.assertTrue(self.qmp('qom-get', path=path, property='boot-hold'))
        self.qmp('qom-set', path=path, property='power', value=True)
        self.qmp('qom-set', path=path, property='boot-hold', value=False)
        self.assertFalse(self.qmp('qom-get', path=path, property='boot-hold'))
        self.assertEqual(self.read(self.GPIO_IN) & mask, 0)
        self.qmp('qom-set', path=path, property='power', value=False)
        self.assertNotEqual(self.read(self.GPIO_IN) & mask, 0)
        self.clock_step(3_000_000_000)
        self.assertNotEqual(self.read(self.GPIO_IN) & mask, 0)

    def test_rtc_side_keys_idle_through_cold_boot_and_reset(self):
        # Stock factory mode can be entered by holding side buttons during
        # startup. Both GPIO and RTC IO must reflect the released board pins.
        rtc_in = 0x60008424
        path = '/machine/x4classic-keys'
        side_pins = {'up': 0, 'down': 7}
        side_mask = sum(1 << pin for pin in side_pins.values())
        def assert_levels(expected):
            self.assertEqual(self.read(self.GPIO_IN) & side_mask, expected)
            self.assertEqual((self.read(rtc_in) >> 10) & side_mask, expected)
        assert_levels(side_mask)
        self.clock_step(3_000_000_000)
        assert_levels(side_mask)
        for name, pin in side_pins.items():
            with self.subTest(key=name):
                self.qmp('qom-set', path=path, property=name, value=True)
                assert_levels(side_mask & ~(1 << pin))
                self.qmp('qom-set', path=path, property=name, value=False)
                assert_levels(side_mask)
        self.qmp('system_reset')
        assert_levels(side_mask)
        # Reproduce the physical factory-mode chord without conflating it
        # with synthetic Power. Both keys stay pressed through reset.
        for name in side_pins:
            self.qmp('qom-set', path=path, property=name, value=True)
        assert_levels(0)
        self.qmp('system_reset')
        assert_levels(0)
        for name in side_pins:
            self.qmp('qom-set', path=path, property=name, value=False)
        assert_levels(side_mask)
        self.clock_step(3_000_000_000)
        assert_levels(side_mask)

    def test_gpio_mux_register_readback_does_not_change_board_keys(self):
        # ESP-IDF programs the pad and matrix fields via read-modify-write.
        # The board remains fixed-wired until alternate routing is modeled.
        side_mask = (1 << 0) | (1 << 7)
        mux = 0x60009000
        for offset in (0x04, 0x20, 0xc4):
            self.write(mux + offset, 0x1000)
            self.write(mux + offset, self.read(mux + offset) | 0x300)
            self.assertEqual(self.read(mux + offset), 0x1300)
        for offset in (0x154, 0x550):
            self.write(self.GPIO + offset, 0xffffffff)
            self.assertEqual(self.read(self.GPIO + offset), 0xff)
        for offset in (0x554, 0x614):
            self.assertEqual(self.read(self.GPIO + offset), 0x100)
            self.write(self.GPIO + offset, 0xffffffff)
            self.assertEqual(self.read(self.GPIO + offset), 0xfff)
        self.assertEqual(self.read(self.GPIO_IN) & side_mask, side_mask)
        self.qmp('system_reset')
        self.assertEqual(self.read(mux + 0x04), 0)
        self.assertEqual(self.read(self.GPIO + 0x154), 0)
        self.assertEqual(self.read(self.GPIO + 0x554), 0x100)
        self.assertEqual(self.read(self.GPIO_IN) & side_mask, side_mask)

    def test_board_status_inputs(self):
        levels = self.read(self.GPIO_IN)
        self.assertEqual(levels & (1 << 21), 0, 'GPIO21 charger status must idle low')
        self.assertNotEqual(levels & (1 << 4), 0, 'unused GPIO4 must remain pulled high')

    def test_sdmmc_reports_inserted_card_and_retains_idf_configuration(self):
        sdmmc = 0x60028000
        self.assertEqual(self.read(sdmmc + 0x50) & 0x3, 0,
                         'DWC card-detect bits are active low for the inserted SD card')
        self.assertEqual(self.read(sdmmc + 0x54) & 0x3, 0,
                         'a writable SD image must not report write protection')
        for offset, value in [(0x14, 0x12345678), (0x74, 0x00000005),
                              (0x80, 0x00000030), (0x100, 0x00010001),
                              (0x10c, 0x00000002)]:
            with self.subTest(register=offset):
                self.write(sdmmc + offset, value)
                self.assertEqual(self.read(sdmmc + offset), value)


class X4ClassicPanelDefaults(unittest.TestCase):
    def test_stock_firmware_power_hold_and_verified_key_pinout(self):
        keys = (ROOT / 'hw/input/x4classic_keys.c').read_text()
        board = (ROOT / 'hw/xtensa/esp32s3.c').read_text()
        self.assertIn('X4 Classic physical keys: Up (GPIO0), Down (GPIO7)', keys)
        self.assertIn('DEFINE_PROP_UINT32(\"power-boot-ms\", X4ClassicKeysState, power_boot_ms, 3000)', keys)
        self.assertIn('static const int key_pins[] = { 0, 7, 5, 2, 8, 9, 3 };', board)

    def test_default_panel_is_uc8279_and_other_revisions_remain_selectable(self):
        source = (ROOT / 'hw/xtensa/esp32s3.c').read_text()
        self.assertIn('s->ssd1677 = false;\n    s->uc8279_68 = true;', source)
        self.assertIn('"Panel: uc8279-68 (default), uc8179 or ssd1677"', source)
        self.assertIn('strcmp(value, "ssd1677") && strcmp(value, "uc8179") &&', source)

    def test_x4classic_app_composition_always_seeds_selected_screen_type(self):
        firmware = (ROOT / 'eink-qemu/desktop/src/firmware.ts').read_text()
        resources = (ROOT / 'eink-qemu/desktop/scripts/prepare-resources.sh').read_text()
        self.assertIn("const x4PanelSeed = machine === 'x4pro' || machine === 'x4classic';", firmware)
        self.assertIn("('uc8179', 1), ('uc8279-68', 2), ('ssd1677', 3)", resources)
        self.assertIn('`nvs-${machine}-${panel}.bin`', firmware)


    def test_only_stock_x4classic_seeds_a_valid_initial_ota_selection(self):
        firmware = (ROOT / 'eink-qemu/desktop/src/firmware.ts').read_text()
        self.assertIn("const x4ClassicStockOtaSeed = x4ClassicStockLittlefs;", firmware)
        self.assertIn('selectOta: xota || x4ClassicStockOtaSeed', firmware)
        self.assertIn("machine === 'x4classic' && FlashImage.hasCStrings(bytes, [\n    'esp_vfs_littlefs_register',\n  ])", firmware)

    def test_shake_controls_remain_absent_until_requested(self):
        paths = [
            ROOT / 'eink-qemu/desktop/index.html',
            ROOT / 'eink-qemu/desktop/src/app.ts',
            ROOT / 'eink-qemu/desktop/src/backend.ts',
            ROOT / 'eink-qemu/desktop/src/backend-browser.ts',
            ROOT / 'eink-qemu/wasm/web/runtime.js',
            ROOT / 'eink-qemu/wasm/web/style.css',
        ]
        for path in paths:
            with self.subTest(path=path.name):
                text = path.read_text()
                self.assertNotIn('shake-controls', text)
                self.assertNotIn('api.shake', text)
                self.assertNotIn("data.type === 'shake'", text)


class BrowserStorageNotice(unittest.TestCase):
    def test_browser_sd_notice_explains_storage_fallback(self):
        html = (ROOT / 'eink-qemu/desktop/index.html').read_text()
        start = html.index('<p class="fine" data-only="browser">')
        notice = html[start:html.index('</p>', start)]
        self.assertIn('when browser storage is available', notice)
        self.assertIn('download a copy to keep your changes', notice)
