"""Verify public HTTPS origins from the runner without requesting firmware."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import socket
import ssl
import time

ORIGINS = (
    "api-prod.xteink.cc",
    "fw.cdn-xteink.com",
    "private.cdn-xteink.com", "public.cdn-xteink.com",
    "overseas-cdn-file.xteink.com",
    "github.com",
    "release-assets.githubusercontent.com",
)


def probe(host):
    start = time.monotonic()
    result = {"host": host, "ok": False}
    try:
        context = ssl.create_default_context()
        with socket.create_connection((host, 443), timeout=12) as connection:
            with context.wrap_socket(connection, server_hostname=host) as tls:
                certificate = tls.getpeercert()
                result.update(ok=True, tls=tls.version(), expires=certificate.get("notAfter"))
    except (OSError, ssl.SSLError) as error:
        result["error"] = str(error)
    result["elapsed_ms"] = round((time.monotonic() - start) * 1000)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=len(ORIGINS)) as pool:
        results = list(pool.map(probe, ORIGINS))
    report = json.dumps(results, indent=2)
    print(report)
    if args.output:
        args.output.write_text(report + "\n")
    return 0 if all(item["ok"] for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
