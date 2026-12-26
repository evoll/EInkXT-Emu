#!/usr/bin/env python3
"""Compare CrossPoint Home timing with paced and unpaced guest clocks."""
import argparse
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import statistics
import subprocess
import tempfile
import time

LAUNCH = Path(__file__).resolve().parents[1] / 'run-node.sh'
REFRESH = re.compile(rb'Wait complete:\s+(?:(?:8179|8279|8279x4|X3)_DRF|refresh)\b')
MEM = re.compile(rb'\[MEM\] (?:Free|Periodic):')


def measure(flash, sd, sleep, timeout):
    with tempfile.TemporaryDirectory(prefix='x4-boot-') as tmp:
        work = Path(tmp)
        f, card = work / 'flash.bin', work / 'sd.img'
        shutil.copyfile(flash, f)
        shutil.copyfile(sd, card)
        master, slave = pty.openpty()
        env = dict(os.environ, X4MACHINE='x4pro', TURBO='1', RUN_NODE_SLEEP_OVERRIDE=sleep)
        start = time.monotonic()
        proc = subprocess.Popen([str(LAUNCH), str(f), str(card)], stdin=slave,
                                stdout=slave, stderr=slave, env=env, start_new_session=True)
        os.close(slave)
        data = bytearray()
        home = None
        home_end = None
        try:
            while time.monotonic() - start < timeout:
                if select.select([master], [], [], .1)[0]:
                    try:
                        chunk = os.read(master, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    data.extend(chunk)
                    if home is None:
                        refreshes = list(REFRESH.finditer(data))
                        if len(refreshes) >= 3:
                            home = time.monotonic() - start
                            home_end = refreshes[2].end()
                    if home is not None and MEM.search(data, home_end):
                        return {'sleep': sleep, 'home_s': home,
                                'reported_s': time.monotonic() - start}
                if proc.poll() is not None:
                    break
            raise RuntimeError(f'{sleep}: boot failed or timed out: {bytes(data[-1200:])!r}')
        finally:
            os.close(master)
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('flash', type=Path)
    parser.add_argument('sd', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--runs', type=int, default=2)
    parser.add_argument('--timeout', type=float, default=180)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error('--runs must be positive')
    rows = []
    for i in range(args.runs):
        for sleep in (('on', 'off') if i % 2 == 0 else ('off', 'on')):
            rows.append(measure(args.flash, args.sd, sleep, args.timeout))
    result = {'runs': rows, 'median_home_s': {
        mode: statistics.median(r['home_s'] for r in rows if r['sleep'] == mode)
        for mode in ('on', 'off')}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
