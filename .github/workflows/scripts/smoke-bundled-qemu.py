#!/usr/bin/env python3
"""Verify staged QEMU can start and connect its e-ink display."""
import argparse
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import time


def smoke(root, target, machine):
    suffix = ".exe" if os.name == "nt" else ""
    binary = (root / "bin" / ("qemu-system-" + target + suffix)).resolve()
    env = os.environ.copy()
    for key in list(env):
        if key.startswith(("DYLD_", "LD_")):
            del env[key]
    if os.name == "nt":
        system = Path(next(value for key, value in env.items() if key.upper() == "SYSTEMROOT"))
        env["PATH"] = os.pathsep.join(map(str, (binary.parent, system / "System32", system)))
    else:
        env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"

    with tempfile.TemporaryDirectory() as tmp, socket.socket() as display:
        flash = Path(tmp) / "flash.bin"
        with flash.open("wb") as stream:
            stream.truncate(16 * 1024 * 1024)
        display.bind(("127.0.0.1", 0))
        display.listen(1)
        display.settimeout(30)
        args = [str(binary), "-L", str((root / "share").resolve()),
                "-machine", machine, "-display", f"eink,addr=127.0.0.1:{display.getsockname()[1]}",
                "-serial", "null", "-monitor", "none", "-S",
                "-drive", f"file={flash},if=mtd,format=raw"]
        arch = os.environ.get("EINK_SMOKE_ARCH")
        if arch:
            if os.uname().sysname != "Darwin" or arch not in ("arm64", "x86_64"):
                raise SystemExit("Invalid macOS smoke-test architecture")
            args = ["/usr/bin/arch", "-" + arch, *args]
        out = Path(tmp) / "stdout.log"
        err = Path(tmp) / "stderr.log"
        failure = None
        with out.open("wb") as stdout, err.open("wb") as stderr:
            process = subprocess.Popen(args, stdout=stdout, stderr=stderr, env=env)
            try:
                screen, _ = display.accept()
                with screen:
                    screen.settimeout(15)
                    hello = b""
                    while len(hello) < 24:
                        chunk = screen.recv(24 - len(hello))
                        if not chunk:
                            break
                        hello += chunk
                    if len(hello) != 24:
                        raise RuntimeError(f"Incomplete display greeting: {hello!r}")
                    kind, size, magic, version, width, height = struct.unpack("<II4sIII", hello)
                    if (kind, size, magic, version) != (1, 16, b"EINK", 1) or not width or not height:
                        raise RuntimeError(f"Invalid display greeting: {hello!r}")
                    time.sleep(0.3)
                    if process.poll() is not None:
                        raise RuntimeError(f"QEMU exited early: {process.returncode}")
            except (OSError, ValueError, RuntimeError) as exc:
                failure = f"{exc!r}; exit={process.poll()}"
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=10)
        if failure:
            raise SystemExit(f"{binary} failed: {failure}\nstdout:\n{out.read_text(errors='replace')}\nstderr:\n{err.read_text(errors='replace')}")
        print(f"{binary}: {machine} display started")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    smoke(args.root, "xtensa", "x4pro")
    smoke(args.root, "riscv32", "x3")
