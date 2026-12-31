#!/usr/bin/env python3
"""Limit the build process group; provider billing protections remain required."""
from pathlib import Path
import os
import signal
import subprocess
import sys


def run(command, seconds):
    child = subprocess.Popen(command, start_new_session=True)
    try:
        return child.wait(timeout=seconds)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        try:
            os.killpg(child.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        # The group may contain children even if its leader already exited.
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait()
        return 124


if __name__ == "__main__":
    script = Path(__file__).with_name("build.sh")
    sys.exit(run(["bash", str(script)], 110 * 60))
