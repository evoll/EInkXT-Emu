#!/usr/bin/env python3
"""Check the staged QEMU display and QMP using the desktop's TCP transport."""
import argparse
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile


def listen():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    sock.settimeout(25)
    return sock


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

    with tempfile.TemporaryDirectory() as tmp, listen() as display, listen() as monitor:
        flash = Path(tmp) / "flash.bin"
        with flash.open("wb") as stream:
            stream.truncate(16 * 1024 * 1024)
        args = [str(binary), "-L", str((root / "share").resolve()),
                "-machine", machine, "-display", f"eink,addr=127.0.0.1:{display.getsockname()[1]}",
                "-serial", "null", "-S",
                "-chardev", f"socket,id=qmp,host=127.0.0.1,port={monitor.getsockname()[1]},mux=off",
                "-object", "monitor-qmp,id=qmp-monitor,chardev=qmp",
                "-drive", f"file={flash},if=mtd,format=raw"]
        out = Path(tmp) / "stdout.log"
        err = Path(tmp) / "stderr.log"
        failure = None
        with out.open("wb") as stdout, err.open("wb") as stderr:
            process = subprocess.Popen(args, stdout=stdout, stderr=stderr, env=env)
            try:
                connection, _ = monitor.accept()
                with connection:
                    connection.settimeout(15)
                    screen, _ = display.accept()
                    with screen, connection.makefile("rwb", buffering=0) as qmp:
                        screen.settimeout(15)
                        header = b""
                        while len(header) < 12:
                            chunk = screen.recv(12 - len(header))
                            if not chunk:
                                break
                            header += chunk
                        if len(header) != 12 or struct.unpack("<II4s", header) != (1, 16, b"EINK"):
                            raise RuntimeError(f"Invalid display header: {header!r}")
                        if "QMP" not in json.loads(qmp.readline()):
                            raise RuntimeError("Missing QMP greeting")
                        for command in ("qmp_capabilities", "quit"):
                            qmp.write((json.dumps({"execute": command}) + "\n").encode())
                            while True:
                                line = qmp.readline()
                                if not line:
                                    raise RuntimeError(f"QMP closed during {command}")
                                reply = json.loads(line)
                                if "error" in reply:
                                    raise RuntimeError(str(reply["error"]))
                                if "return" in reply:
                                    break
                        process.wait(timeout=15)
                if process.returncode:
                    raise RuntimeError(f"Exit code {process.returncode}")
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                failure = repr(exc)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=10)
        if failure:
            raise SystemExit(f"{binary} failed: {failure}\nstdout:\n{out.read_text(errors='replace')}\nstderr:\n{err.read_text(errors='replace')}")
        print(f"{binary}: {machine} display and QMP started")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    smoke(args.root, "xtensa", "x4pro")
    smoke(args.root, "riscv32", "x3")
