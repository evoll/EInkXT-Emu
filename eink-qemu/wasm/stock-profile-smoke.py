#!/usr/bin/env python3
"""Exercise an official XTEINK stock app in the matching WASM/QEMU profile.

Usage: stock-profile-smoke.py {x3|x4|x4classic|x4pro} FLASH.bin SD.img

The SD image must contain SAMPLE.TXT with the marker configured by
STOCK_READER_MARKER (default: "test file") when --reader-test is enabled.
This tool runs on POSIX hosts with Node.js, Tesseract and a packaged WASM build.
Use --panel to match a non-default X4 Classic or X4 Pro panel controller.
"""
import argparse
import os
import pty
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "eink-qemu/wasm/run-node.sh"


class StockSmoke:
    def __init__(self, machine, flash, sd, evidence, timeout, interval, turbo, panel):
        self.machine = machine
        self.flash = flash
        self.sd = sd
        self.evidence = evidence
        self.timeout = timeout
        self.interval = interval
        self.turbo = turbo
        self.panel = panel
        self.log = (evidence / "qemu.log").open("wb")
        self.process = None
        self.master = None
        self.guest_tail = bytearray()

    def start(self):
        master, slave = pty.openpty()
        env = dict(os.environ)
        env.update(X4MACHINE=self.machine, TURBO="1" if self.turbo else "0")
        if self.panel:
            env["X4PANEL"] = self.panel
        command = [str(LAUNCHER), str(self.flash), str(self.sd)]
        self.process = subprocess.Popen(command, stdin=slave, stdout=slave,
                                        stderr=slave, env=env, close_fds=True,
                                        start_new_session=True)
        os.close(slave)
        os.set_blocking(master, False)
        self.master = master

    def drain(self, duration=0.25):
        output = bytearray()
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            remaining = max(0, deadline - time.monotonic())
            ready, _, _ = __import__("select").select([self.master], [], [], min(.1, remaining))
            if not ready:
                continue
            try:
                chunk = os.read(self.master, 65536)
            except OSError:
                break
            if not chunk:
                break
            output.extend(chunk)
            self.guest_tail.extend(chunk)
            if len(self.guest_tail) > 16384:
                del self.guest_tail[:-16384]
            self.log.write(chunk)
            self.log.flush()
        guest_log = bytes(self.guest_tail)
        for marker in (b"Guru Meditation Error", b"assert failed:", b"abort() was called"):
            if marker.lower() in guest_log.lower():
                excerpt = guest_log.decode("utf-8", errors="replace")[-1200:].strip()
                raise RuntimeError(
                    f"Guest firmware panic ({marker.decode()}); see {self.log.name}."
                    f" Recent guest output:\\n{excerpt}")
        if self.process.poll() is not None:
            raise RuntimeError(f"WASM QEMU exited with code {self.process.returncode}; see {self.log.name}")
        return bytes(output)

    def monitor(self, command):
        # QEMU's stdio chardev multiplexes the guest console and HMP monitor.
        os.write(self.master, b"\x01c")
        self.drain(.3)
        os.write(self.master, command.encode("utf-8") + b"\n")
        self.drain(.5)
        os.write(self.master, b"\x01c")
        self.drain(.2)

    def screenshot_text(self, name):
        shot = self.evidence / f"{name}.ppm"
        # Never pass a screen check with an earlier screenshot if QEMU fails
        # to write the current frame.
        shot.unlink(missing_ok=True)
        # NODEFS caches directory entries. Unlinking a file from Python and
        # asking WASM to recreate it at the same path can return ENOENT on
        # the second capture. Use a fresh guest path for every frame.
        capture = self.evidence / f".capture-{uuid.uuid4().hex}.ppm"
        try:
            self.monitor(f'screendump "/host{capture}" -f ppm panel')
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if capture.is_file() and capture.stat().st_size >= 1000:
                    header = capture.read_bytes().split(b"\n", 3)
                    if len(header) == 4 and header[0] == b"P6":
                        width, height = map(int, header[1].split())
                        if len(header[3]) == width * height * 3:
                            capture.replace(shot)
                            break
                self.drain(.1)
            if not shot.is_file():
                raise RuntimeError(f"QEMU did not create panel screenshot {shot}")
        finally:
            capture.unlink(missing_ok=True)
        result = subprocess.run(["tesseract", str(shot), "stdout", "--psm", "6"],
                                check=True, capture_output=True, text=True, timeout=30)
        text = " ".join(result.stdout.casefold().split())
        (self.evidence / f"{name}.ocr.txt").write_text(text + "\n", encoding="utf-8")
        return text

    def wait_for(self, name, predicate):
        deadline = time.monotonic() + self.timeout
        text = ""
        while time.monotonic() < deadline:
            self.drain(self.interval)
            text = self.screenshot_text(name)
            if predicate(text):
                print(f"PASS screen {name}: {text[:180]}", flush=True)
                return text
            time.sleep(.25)
        raise RuntimeError(f"Timed out waiting for {name}; last OCR: {text[:500]}")

    def key(self, key, settle=4):
        self.monitor(f"sendkey {key} 250")
        time.sleep(settle)

    def tap(self, x, y, settle=4):
        self.monitor(f"qom-set /machine/gt911 tap {x},{y}")
        time.sleep(settle)

    @staticmethod
    def is_home(text):
        return (any(marker in text for marker in (
            "choose a book", "no open book", "browse files", "read folder",
            "bookshelf", "folder settings", "settings cloud")) or
            ("folder" in text and "settings" in text))

    @staticmethod
    def is_first_setup(text):
        return "first use" in text or "scan to open" in text

    @staticmethod
    def is_language(text, touch=False):
        # Older stock firmware uses a paginated selector; Licorice shows a
        # continuous list. Require the central rows to be visible before
        # Confirm, because a factory-mode dialog can overlay the same screen.
        if "选择模式" in text or "factory test" in text or "factory reset" in text:
            return False
        if touch and "select language" in text and "english" in text:
            return True
        if not touch and "1/3" in text and "back select" in text:
            return True
        central = sum(any(word in text for word in group) for group in (
            ("türkçe", "turkce", "turkish"), ("deutsch",),
            ("français", "francais"), ("español", "espanol"), ("italiano",),
        ))
        return "language" in text and "english" in text and central >= 3

    def first_boot_to_ready_screen(self):
        touch = self.machine == "x4pro"
        def is_language(text):
            return self.is_language(text, touch)
        def ready_or_setup(text):
            return self.is_home(text) or self.is_first_setup(text)
        def is_region(text):
            return touch and "select region" in text and "global" in text

        initial = self.wait_for("initial-setup-or-home",
                                lambda s: ready_or_setup(s) or is_language(s) or is_region(s))
        if self.is_home(initial):
            return initial
        if is_region(initial):
            self.tap(240, 340)  # Overseas / Global
            self.tap(240, 766)  # Confirm region
            self.wait_for("region-notice", lambda s: "region set successfully" in s)
            self.tap(320, 510)  # Restart in the confirmation dialog
            self.tap(240, 766)  # Confirm restart
            initial = self.wait_for("language-or-home", lambda s: ready_or_setup(s) or is_language(s))
        if is_language(initial):
            if touch:
                self.tap(240, 766)  # English is selected by default
            else:
                self.key("ret", 6)
            landing = self.wait_for("post-language", ready_or_setup)
        else:
            landing = initial
        if self.is_first_setup(landing):
            if self.machine == "x4pro":
                self.tap(240, 766, 8)  # Cancel the app-binding setup screen
            else:
                self.key("esc", 8)
            landing = self.wait_for("home", self.is_home)
        if not self.is_home(landing):
            raise RuntimeError("Unexpected screen after initial setup; refusing to send extra input")
        return landing

    def run(self, marker, reader_test):
        (self.evidence / "result.txt").unlink(missing_ok=True)
        if shutil.which("tesseract") is None:
            raise RuntimeError("tesseract is required for OCR verification")
        try:
            self.start()
            first_screen = self.first_boot_to_ready_screen()
            folder = reader = None
            if reader_test:
                if self.machine != "x4classic":
                    raise RuntimeError("--reader-test is currently supported only on X4 Classic")
                self.key("right", 1)
                self.key("ret", 7)
                folder = self.wait_for("folder", lambda s: "sample" in s and "1/1" in s)
                self.key("ret", 12)
                reader = self.wait_for("reader", lambda s: marker in s)
            (self.evidence / "result.txt").write_text(
                f"PASS: Stock {self.machine} first-run screen rendered\n"
                f"First screen OCR: {first_screen}\nQEMU panel: {self.panel or 'profile default'}\n"
                f"Marker: {marker}\n"
                f"Folder OCR: {folder}\nReader OCR: {reader}\n",
                encoding="utf-8")
            print(f"PASS: Stock {self.machine}; evidence: {self.evidence}", flush=True)
        finally:
            if self.process and self.process.poll() is None:
                os.killpg(self.process.pid, signal.SIGTERM)
                try:
                    self.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(self.process.pid, signal.SIGKILL)
                    self.process.wait()
            if self.master is not None:
                os.close(self.master)
            self.log.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("machine", choices=("x3", "x4", "x4classic", "x4pro"))
    parser.add_argument("flash", type=Path, help="composed 16 MiB flash image for this profile")
    parser.add_argument("sd", type=Path, help="writable SD image")
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--timeout", type=int, default=300,
                        help="seconds to wait for each screen (default: 300)")
    parser.add_argument("--interval", type=float, default=8,
                        help="seconds between screen captures (default: 8)")
    parser.add_argument("--turbo", action="store_true",
                        help="run with accelerated, non-real-time guest pacing")
    parser.add_argument("--panel", choices=("uc8179", "uc8279-68", "ssd1677"),
                        help="override X4 Classic/Pro QEMU panel (compose flash with the same --panel)")
    parser.add_argument("--reader-test", action="store_true",
                        help="on X4 Classic, also list and open SAMPLE.TXT")
    parser.add_argument("--marker", default=os.environ.get("STOCK_READER_MARKER", "test file"),
                        help="case-insensitive text expected in SAMPLE.TXT")
    args = parser.parse_args()
    flash, sd = args.flash.resolve(), args.sd.resolve()
    for path in (flash, sd):
        if not path.is_file():
            parser.error(f"file does not exist: {path}")
    if flash.stat().st_size != 16 * 1024 * 1024:
        parser.error("flash image must be exactly 16 MiB")
    if args.timeout <= 0 or args.interval <= 0:
        parser.error("timeout and interval must be greater than zero")
    if not shutil.which(os.environ.get("NODE", "node")):
        parser.error("Node.js was not found (set NODE to its executable)")
    if args.panel and args.machine not in ("x4classic", "x4pro"):
        parser.error("--panel can only be used with x4classic or x4pro")
    evidence = args.evidence_dir or Path(f"build-wasm/evidence/stock-{args.machine}")
    evidence.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"stock-{args.machine}-") as temporary:
        temp = Path(temporary)
        work_flash, work_sd = temp / "flash.bin", temp / "sd.img"
        shutil.copyfile(flash, work_flash)
        shutil.copyfile(sd, work_sd)
        StockSmoke(args.machine, work_flash, work_sd, evidence.resolve(),
                   args.timeout, args.interval, args.turbo, args.panel).run(args.marker.casefold(), args.reader_test)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL: {error}")
