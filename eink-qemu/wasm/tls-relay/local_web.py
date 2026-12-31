"""Serve a trusted, unpacked EInkXT-Emu web build with a loopback TLS relay."""
import argparse
import asyncio
from functools import partial
from http.server import ThreadingHTTPServer
import io
from pathlib import Path
import secrets
import sys
import threading
from urllib.parse import urlsplit

import server as relay_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from serve import Handler


class LocalHandler(Handler):
    def send_head(self):
        # Reject alternate Host headers (including DNS rebinding) before
        # serving any response containing the per-launch credential.
        if self.headers.get_all("Host") != [self.server.authority]:
            self.send_error(403)
            return None
        if urlsplit(self.path).path not in ("/", "/index.html"):
            return super().send_head()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(self.server.index)))
        self.end_headers()
        return io.BytesIO(self.server.index)


async def run(directory, port, ready=None):
    html = (directory / "index.html").read_bytes()
    if b'setup-relay-enabled' not in html or html.count(b'</head>') != 1:
        raise SystemExit("Use a current unpacked EInkXT-Emu web build with the relay switch.")
    token = secrets.token_hex(32)
    hosts = set(next(line for line in Path(__file__).with_name("relay.env.example")
                     .read_text().splitlines() if line.startswith("RELAY_HOSTS=")).split("=", 1)[1].split(","))
    limit = asyncio.Semaphore(16)

    async def forward(ws):
        if limit.locked():
            await ws.close(code=1013, reason="Relay busy")
            return
        async with limit:
            await relay_server.relay(ws, token, hosts)

    with ThreadingHTTPServer(("127.0.0.1", port), partial(LocalHandler, directory=str(directory))) as http:
        http.authority = f"127.0.0.1:{http.server_port}"
        origin = "http://" + http.authority
        async with relay_server.serve(forward, "127.0.0.1", 0, origins=[origin],
                                      max_size=65536, max_queue=8, compression=None,
                                      open_timeout=10) as ws:
            relay_port = ws.sockets[0].getsockname()[1]
            meta = f'<meta name="einkxt-loopback-relay" content="{relay_port}" data-token="{token}">'
            http.index = html.replace(b"</head>", meta.encode("ascii") + b"</head>")
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                print(f"Open {origin}/ in your browser. Press Ctrl-C to stop.", flush=True)
                if ready is not None:
                    ready.set_result(origin)
                await asyncio.Future()
            finally:
                await asyncio.to_thread(http.shutdown)
                thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    try:
        asyncio.run(run(args.directory.resolve(strict=True), args.port))
    except KeyboardInterrupt:
        pass
