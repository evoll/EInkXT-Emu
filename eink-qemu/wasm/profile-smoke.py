#!/usr/bin/env python3
"""Boot an unmodified firmware to its home screen in the WASM emulator.

Usage: profile-smoke.py {x3|x4|x4classic|x4pro|picco} FLASH.bin SD.img

Requires a packaged Node/WebAssembly build, Python 3, a POSIX host and
Tesseract OCR. Screenshots, OCR text and the guest log are saved as evidence;
input images are copied to a temporary directory and never changed.
"""
import argparse
import json
import os
import pty
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "eink-qemu/wasm/run-node.sh"
PANEL_SIZE = {"x3": (528, 792), "x4": (480, 800),
              "x4classic": (480, 800), "x4pro": (480, 800),
              "picco": (480, 800)}


class ProfileSmoke:
    def __init__(self, machine, flash, sd, evidence, timeout, interval, turbo,
                 forbid_initial_deep_sleep):
        self.machine = machine
        self.flash = flash
        self.sd = sd
        self.evidence = evidence
        self.timeout = timeout
        self.interval = interval
        self.turbo = turbo
        self.forbid_initial_deep_sleep = forbid_initial_deep_sleep
        self.log_tail = b""
        self.master = None
        self.process = None
        self.log = (evidence / f"{machine}.log").open("wb")

    def start(self):
        master, slave = pty.openpty()
        env = dict(os.environ)
        env.update(X4MACHINE=self.machine, TURBO="1" if self.turbo else "0")
        command = [str(LAUNCHER), str(self.flash), str(self.sd)]
        self.process = subprocess.Popen(command, stdin=slave, stdout=slave,
                                        stderr=slave, env=env, close_fds=True,
                                        start_new_session=True)
        os.close(slave)
        os.set_blocking(master, False)
        self.master = master

    def drain(self, duration):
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
            self.log.write(chunk)
            self.log.flush()
            search = self.log_tail + chunk
            self.log_tail = search[-32:]
            if self.forbid_initial_deep_sleep and b'rst:0x5 (DSLEEP)' in search:
                raise RuntimeError(
                    f"{self.machine}: firmware entered deep sleep during startup; "
                    f"see {self.log.name}")
        if self.process.poll() is not None:
            raise RuntimeError(f"QEMU exited with code {self.process.returncode}; see {self.log.name}")

    def screenshot(self):
        path = self.evidence / f"{self.machine}.ppm"
        os.write(self.master, b"\x01c")
        self.drain(.3)
        os.write(self.master, f"screendump /host{path} -f ppm panel\n".encode())
        self.drain(.6)
        os.write(self.master, b"\x01c")
        self.drain(.2)
        if not path.is_file() or path.stat().st_size < 1000:
            raise RuntimeError(f"QEMU did not create panel screenshot {path}")
        result = subprocess.run(["tesseract", str(path), "stdout", "--psm", "6"],
                                check=True, capture_output=True, text=True)
        text = " ".join(result.stdout.casefold().split())
        (self.evidence / f"{self.machine}.ocr.txt").write_text(text + "\n", encoding="utf-8")
        return path, text

    def run(self):
        self.start()
        deadline = time.monotonic() + self.timeout
        last_text = ""
        screenshot = None
        try:
            while time.monotonic() < deadline:
                self.drain(self.interval)
                screenshot, last_text = self.screenshot()
                if "no open book" in last_text and "browse files" in last_text:
                    header = screenshot.read_bytes().split(b"\n", 3)
                    if len(header) < 3 or header[0] != b"P6":
                        raise RuntimeError(f"Unexpected screenshot format: {header[:3]!r}")
                    match = re.fullmatch(rb"(\d+) (\d+)", header[1])
                    actual_size = tuple(map(int, match.groups())) if match else None
                    if actual_size != PANEL_SIZE[self.machine]:
                        raise RuntimeError(f"{self.machine} panel is {actual_size}; expected {PANEL_SIZE[self.machine]}")
                    (self.evidence / f"{self.machine}.result.json").write_text(
                        json.dumps({"machine": self.machine, "home": True,
                                    "panel": list(actual_size), "ocr": last_text,
                                    "screenshot": screenshot.name}, indent=2) + "\n",
                        encoding="utf-8")
                    print(f"PASS {self.machine}: Home {actual_size[0]}x{actual_size[1]} — {last_text[:120]}", flush=True)
                    return
                time.sleep(.25)
            raise RuntimeError(f"Timed out waiting for {self.machine} Home; last OCR: {last_text[:400]}")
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
    parser.add_argument("machine", choices=tuple(PANEL_SIZE))
    parser.add_argument("flash", type=Path, help="composed 16 MiB flash image")
    parser.add_argument("sd", type=Path, help="writable SD image")
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--interval", type=float, default=8)
    parser.add_argument("--turbo", action="store_true", help="accelerate guest virtual time")
    parser.add_argument("--no-initial-deep-sleep", action="store_true",
                        help="fail if the firmware enters deep sleep before reaching Home")
    args = parser.parse_args()
    if not shutil.which("tesseract"):
        parser.error("tesseract is required for Home-screen verification")
    if args.timeout <= 0 or args.interval <= 0:
        parser.error("timeout and interval must be greater than zero")
    if not shutil.which(os.environ.get("NODE", "node")):
        parser.error("Node.js was not found (set NODE to its executable)")
    flash, sd = args.flash.resolve(), args.sd.resolve()
    for path in (flash, sd):
        if not path.is_file():
            parser.error(f"file does not exist: {path}")
    if flash.stat().st_size != 16 * 1024 * 1024:
        parser.error("flash image must be exactly 16 MiB")
    evidence = args.evidence_dir or Path(f"build-wasm/evidence/profile-{args.machine}")
    evidence.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"profile-{args.machine}-") as temporary:
        work = Path(temporary)
        work_flash, work_sd = work / "flash.bin", work / "sd.img"
        shutil.copyfile(flash, work_flash)
        shutil.copyfile(sd, work_sd)
        ProfileSmoke(args.machine, work_flash, work_sd, evidence.resolve(),
                     args.timeout, args.interval, args.turbo,
                     args.no_initial_deep_sleep).run()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL: {error}")
