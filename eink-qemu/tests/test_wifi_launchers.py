"""Check native network selection without changing the host's networking."""
import json
import importlib.util
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class WifiLauncher(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="wifi's test, ")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        for relative in ('eink-qemu/run.sh', 'eink-qemu/turbo-args.sh'):
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, target)
        (self.root / 'bin').mkdir()
        recorder = self.root / 'bin/qemu-system-riscv32'
        recorder.write_text('#!/usr/bin/env python3\nimport json,sys\nprint(json.dumps(sys.argv[1:]))\n')
        recorder.chmod(0o755)
        helper = self.root / 'bin/qemu-bridge-helper'
        shutil.copyfile(recorder, helper)
        helper.chmod(0o755)
        uname = self.root / 'bin/uname'
        uname.write_text('#!/bin/sh\nprintf "%s\\n" "$TEST_HOST"\n')
        uname.chmod(0o755)
        self.flash, self.sd = self.root / 'flash.bin', self.root / 'sd.img'
        self.flash.write_bytes(bytes(12) + bytes([5]))
        self.sd.touch()

    def launch(self, host, **variables):
        env = {k: v for k, v in os.environ.items() if not k.startswith('X4')}
        env.update(TEST_HOST=host, PATH=f"{self.root / 'bin'}{os.pathsep}{env['PATH']}", **variables)
        return subprocess.run(['sh', str(self.root / 'eink-qemu/run.sh'), str(self.flash),
                               str(self.sd), '-name', 'extra argument'],
                              env=env, capture_output=True, text=True, timeout=10)

    def nic(self, host, **variables):
        result = self.launch(host, **variables)
        self.assertEqual(result.returncode, 0, result.stderr)
        args = json.loads(result.stdout)
        self.assertEqual(args[-2:], ['-name', 'extra argument'])
        self.assertEqual(args.count('-nic'), 1)
        return args[args.index('-nic') + 1]

    def test_modes_and_overrides_on_each_native_platform(self):
        nat = 'user,model=esp32_wifi,hostfwd=tcp::8080-:80'
        for host, backend, interface in [
            ('Linux', 'bridge,br=', 'br0'), ('Darwin', 'vmnet-bridged,ifname=', 'en0'),
            ('MINGW64_NT', 'tap,ifname=', 'eink-qemu'),
            ('MSYS_NT', 'tap,ifname=', 'eink-qemu'), ('CYGWIN_NT', 'tap,ifname=', 'eink-qemu'),
        ]:
            with self.subTest(host=host):
                self.assertEqual(self.nic(host), nat)
                self.assertEqual(self.nic(host, X4BR='unused', X4WIFI_MODE='nat'), nat)
                bridge = self.nic(host, X4WIFI_MODE='bridge')
                self.assertTrue(bridge.startswith(f'{backend}{interface},model=esp32_wifi'), bridge)
                for variables in ({'X4BR': 'LAN,2'}, {'X4BR': 'LAN,2', 'X4WIFI_MODE': 'bridge'}):
                    self.assertTrue(self.nic(host, **variables).startswith(f'{backend}LAN,,2,model=esp32_wifi'))
                self.assertEqual(self.nic(host, X4WIFI_MODE='bridge', X4NET='-nic none'), 'none')
                result = self.launch(host, X4NET='')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn('-nic', json.loads(result.stdout))
                result = self.launch(host, X4WIFI_MODE='typo')
                self.assertEqual(result.returncode, 2)
                self.assertIn('X4WIFI_MODE must be nat or bridge', result.stderr)
        self.assertEqual(self.nic('Darwin', X4BR='LAN adapter'), 'vmnet-bridged,ifname=LAN adapter,model=esp32_wifi')
        self.assertEqual(self.nic('MINGW64_NT', X4BR='LAN adapter'), 'tap,ifname=LAN adapter,model=esp32_wifi')

    def test_linux_helper_path_survives_qemu_shell_interpretation(self):
        nic = self.nic('Linux', X4WIFI_MODE='bridge')
        helper = nic.split(',helper=', 1)[1].replace(',,', ',')
        self.assertEqual(shlex.split(helper), [str(self.root / 'bin/qemu-bridge-helper')])
        result = subprocess.run(['sh', '-c', helper + ' --use-vnet --fd=3 --br=br0'],
                                capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout), ['--use-vnet', '--fd=3', '--br=br0'])


class MacBundleWifi(unittest.TestCase):
    def test_sdl3_is_only_added_for_homebrew_sdl2_compat(self):
        helper = ROOT / 'eink-qemu/desktop/scripts/bundle_qemu_dlopen.py'
        spec = importlib.util.spec_from_file_location('bundle_qemu_dlopen', helper)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        compat = '/opt/homebrew/Cellar/sdl2-compat/2.32.0/lib/libSDL2-2.0.0.dylib'
        native = '/usr/local/lib/libSDL2-2.0.0.dylib'
        self.assertEqual(module.dlopen_dependencies('libSDL2-2.0.0.dylib', compat),
                         [('libSDL3.0.dylib', 'libSDL3.dylib')])
        self.assertEqual(module.dlopen_dependencies('libSDL2-2.0.0.dylib', native), [])
        self.assertEqual(module.dlopen_dependencies('libother.dylib', compat), [])

    def test_prebundle_qemu_probe_uses_homebrew_library_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            desktop = root / 'eink-qemu/desktop'
            scripts = desktop / 'scripts'
            scripts.mkdir(parents=True)
            shutil.copyfile(ROOT / 'eink-qemu/desktop/scripts/bundle-qemu.sh', scripts / 'bundle-qemu.sh')
            build = root / 'build'
            build.mkdir()
            fake_bin = root / 'fake-bin'
            fake_bin.mkdir()
            prefix = root / 'homebrew'
            probe_dir = root / 'probes'
            probe_dir.mkdir()

            uname = fake_bin / 'uname'
            uname.write_text('#!/bin/sh\necho Darwin\n')
            uname.chmod(0o755)
            brew = fake_bin / 'brew'
            brew.write_text('#!/bin/sh\necho "$HOMEBREW_PREFIX"\n')
            brew.chmod(0o755)
            python = fake_bin / 'python3'
            python.write_text('#!/bin/sh\ncat >/dev/null\ntouch "$PROBE_DIR/python3"\nexit 99\n')
            python.chmod(0o755)

            for arch in ('riscv32', 'xtensa'):
                binary = build / f'qemu-system-{arch}'
                binary.write_text(
                    '#!/bin/sh\n'
                    '[ "$DYLD_LIBRARY_PATH" = "$HOMEBREW_PREFIX/lib" ] || { '
                    'echo "dyld: Homebrew library path missing" >&2; exit 127; }\n'
                    'touch "$PROBE_DIR/"$(basename "$0")\n'
                    'echo vmnet-bridged\n')
                binary.chmod(0o755)

            (root / 'pc-bios').mkdir()
            (root / 'pc-bios/esp32c3-rom.bin').touch()
            (root / 'pc-bios/esp32s3_rev0_rom.bin').touch()
            (root / 'COPYING').touch()
            env = dict(os.environ,
                       PATH=f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
                       EINK_QEMU_BUILD=str(build),
                       HOMEBREW_PREFIX=str(prefix),
                       PROBE_DIR=str(probe_dir))
            result = subprocess.run(['sh', str(scripts / 'bundle-qemu.sh')], env=env,
                                    capture_output=True, text=True, timeout=10)

            self.assertEqual(result.returncode, 99, result.stderr)
            self.assertTrue((probe_dir / 'qemu-system-riscv32').is_file())
            self.assertTrue((probe_dir / 'qemu-system-xtensa').is_file())
            self.assertTrue((probe_dir / 'python3').is_file())
            self.assertNotIn('dyld: Homebrew library path missing', result.stderr)

    def test_backend_probe_selects_a_machine_and_checks_both_binaries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            desktop = root / 'eink-qemu/desktop'
            scripts = desktop / 'scripts'
            scripts.mkdir(parents=True)
            shutil.copyfile(ROOT / 'eink-qemu/desktop/scripts/bundle-qemu.sh', scripts / 'bundle-qemu.sh')
            build = root / 'build'
            build.mkdir()
            uname = build / 'uname'
            uname.write_text('#!/bin/sh\necho Darwin\n')
            uname.chmod(0o755)
            staged = desktop / 'src-tauri/qemu/keep'
            staged.parent.mkdir(parents=True)
            staged.write_text('previous bundle')
            for missing in ('riscv32', 'xtensa'):
                with self.subTest(missing=missing):
                    for arch in ('riscv32', 'xtensa'):
                        binary = build / f'qemu-system-{arch}'
                        binary.write_text(
                            '#!/bin/sh\n'
                            '[ "$*" = "-machine none -netdev help" ] || { echo "No machine specified" >&2; exit 1; }\n'
                            + ('echo user\n' if arch == missing else 'echo vmnet-bridged\n'))
                        binary.chmod(0o755)
                    env = dict(os.environ, PATH=f"{build}{os.pathsep}{os.environ['PATH']}", EINK_QEMU_BUILD=str(build))
                    result = subprocess.run(['sh', str(scripts / 'bundle-qemu.sh')], env=env,
                                            capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f'qemu-system-{missing} needs --enable-vmnet', result.stderr)
                    self.assertNotIn('No machine specified', result.stderr)
                    self.assertEqual(staged.read_text(), 'previous bundle')
