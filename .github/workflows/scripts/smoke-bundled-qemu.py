#!/usr/bin/env python3
"""Start the staged QEMU binaries with the desktop display and a clean library environment."""
import argparse
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading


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
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
        flash = Path(tmp) / "flash.bin"
        with flash.open("wb") as stream:
            stream.truncate(16 * 1024 * 1024)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(45)
        connected = threading.Event()

        def drain():
            try:
                connection, _ = listener.accept()
                with connection:
                    connected.set()
                    while connection.recv(65536):
                        pass
            except OSError:
                pass

        worker = threading.Thread(target=drain, daemon=True)
        worker.start()
        args = [str(binary), "-L", str((root / "share").resolve()),
                "-machine", machine, "-display", f"eink,addr=127.0.0.1:{listener.getsockname()[1]}",
                "-serial", "null", "-S", "-qmp", "stdio",
                "-drive", f"file={flash},if=mtd,format=raw"]
        result = subprocess.run(args, input='{"execute":"qmp_capabilities"}\n{"execute":"quit"}\n',
                                capture_output=True, text=True, timeout=45, env=env)
        worker.join(timeout=2)
        if result.returncode or '"QMP"' not in result.stdout or '"return"' not in result.stdout or not connected.is_set():
            raise SystemExit(f"{binary} failed ({result.returncode}):\n{result.stdout}\n{result.stderr}")
        print(f"{binary}: {machine} display and QMP started")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    smoke(args.root, "xtensa", "x4pro")
    smoke(args.root, "riscv32", "x3")
