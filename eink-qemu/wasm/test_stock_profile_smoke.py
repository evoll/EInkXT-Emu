"""Screen-classification regression fixtures; no firmware or hardware needed."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('stock_smoke', Path(__file__).with_name('stock-profile-smoke.py'))
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


class SimulatedSmoke(smoke.StockSmoke):
    def __init__(self, machine, screens):
        self.machine = machine
        self.screens = iter(screens)
        self.actions = []

    def wait_for(self, name, predicate):
        text = next(self.screens)
        if not predicate(text):
            raise RuntimeError(f"Unexpected screen {name}: {text}")
        return text

    def key(self, key, settle=4):
        self.actions.append(('key', key))

    def tap(self, x, y, settle=4):
        self.actions.append(('tap', x, y))


HOME = 'continue reading bookshelf inkapp folder cloud statistics settings back select up down'
LICORICE_LANGUAGE = 'language english türkçe deutsch français español italiano português nederlands select up down'
OLD_LANGUAGE = 'english 1/3 back select up down'


class Screens(unittest.TestCase):
    def test_latest_classic_language_then_home(self):
        guest = SimulatedSmoke('x4classic', [LICORICE_LANGUAGE, HOME])
        self.assertEqual(guest.first_boot_to_ready_screen(), HOME)
        self.assertEqual(guest.actions, [('key', 'ret')])

    def test_old_classic_language_then_binding_setup(self):
        guest = SimulatedSmoke('x4classic', [OLD_LANGUAGE, 'first use scan to open', HOME])
        self.assertEqual(guest.first_boot_to_ready_screen(), HOME)
        self.assertEqual(guest.actions, [('key', 'ret'), ('key', 'esc')])

    def test_home_does_not_press_any_buttons(self):
        for profile in ('x3', 'x4', 'x4classic', 'x4pro'):
            guest = SimulatedSmoke(profile, [HOME])
            self.assertEqual(guest.first_boot_to_ready_screen(), HOME)
            self.assertEqual(guest.actions, [])

    def test_factory_overlay_is_not_a_language_confirmation(self):
        for overlay in ('language english 选择模式 老化 工厂测试 恢复出厂设置 italiano português nederlands',
                        'language english italiano português nederlands select up down'):
            guest = SimulatedSmoke('x4classic', [overlay])
            with self.assertRaises(RuntimeError):
                guest.first_boot_to_ready_screen()
            self.assertEqual(guest.actions, [])

    def test_failed_screendump_does_not_reuse_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            guest = SimulatedSmoke('x4classic', [])
            guest.evidence = Path(directory)
            guest.monitor = lambda command: None
            guest.drain = lambda duration: None
            previous = guest.evidence / 'home.ppm'
            previous.write_bytes(b'old frame' * 200)
            with patch.object(smoke.time, 'monotonic', side_effect=[0, 6]):
                with self.assertRaisesRegex(RuntimeError, 'did not create panel screenshot'):
                    guest.screenshot_text('home')
            self.assertFalse(previous.exists())

    def test_failed_run_clears_previous_result(self):
        with tempfile.TemporaryDirectory() as directory:
            guest = SimulatedSmoke('x4classic', [])
            guest.evidence = Path(directory)
            previous = guest.evidence / 'result.txt'
            previous.write_text('PASS: stale result')
            with patch.object(smoke.shutil, 'which', return_value=None):
                with self.assertRaisesRegex(RuntimeError, 'tesseract is required'):
                    guest.run('marker', False)
            self.assertFalse(previous.exists())

    def test_pro_region_sequence_preserved(self):
        guest = SimulatedSmoke('x4pro', ['select region global', 'region set successfully',
                                            'select language english', HOME])
        self.assertEqual(guest.first_boot_to_ready_screen(), HOME)
        self.assertEqual(len(guest.actions), 5)

    def test_pro_direct_licorice_language(self):
        guest = SimulatedSmoke('x4pro', [LICORICE_LANGUAGE, HOME])
        self.assertEqual(guest.first_boot_to_ready_screen(), HOME)
        self.assertEqual(guest.actions, [('tap', 240, 766)])


if __name__ == '__main__':
    unittest.main()
