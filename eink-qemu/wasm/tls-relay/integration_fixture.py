"""Loopback-only HTTPS origin + real WebSocket relay for browser/lwIP tests.

This is a test fixture, never a deployment command. Only the exact fixture
hostname is routed to loopback; production's public-IP policy is unchanged.
"""
import asyncio
import json
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
from unittest.mock import patch

from websockets.asyncio.server import serve
import server as relay

HOST = "fixture.example.test"
TOKEN = "fixture-token-not-for-production"
PAYLOAD = bytes(range(251)) * 22000


async def main():
    with tempfile.TemporaryDirectory() as directory:
        cert, key = Path(directory) / "cert.pem", Path(directory) / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec",
                        "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                        "-keyout", str(key), "-out", str(cert), "-days", "1",
                        "-subj", f"/CN={HOST}", "-addext", f"subjectAltName=DNS:{HOST}"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)

        async def origin(reader, writer):
            try:
                request = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
                if (not request.startswith(b"GET /ota.bin HTTP/1.1\r\n") or
                        b"\r\nhost: fixture.example.test\r\n" not in request.lower()):
                    raise ValueError("unexpected fixture request")
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\n" +
                             f"Content-Length: {len(PAYLOAD)}\r\nConnection: close\r\n\r\n".encode() + PAYLOAD)
                await writer.drain()
            except (OSError, EOFError, TimeoutError):
                pass
            finally:
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass

        async with await asyncio.start_server(origin, "127.0.0.1", 0, ssl=context) as tcp:
            port = tcp.sockets[0].getsockname()[1]

            async def local(host):
                if host != HOST:
                    raise ValueError("unexpected fixture host")
                return await asyncio.open_connection("127.0.0.1", port)

            async def handler(ws):
                await relay.relay(ws, TOKEN, {HOST})

            with patch.object(relay, "connect_public", local):
                async with serve(handler, "127.0.0.1", 0, origins=[None],
                                 compression=None, max_size=65536, max_queue=8) as websocket:
                    print(json.dumps({"url": f"ws://127.0.0.1:{websocket.sockets[0].getsockname()[1]}",
                                      "cert": cert.read_text(), "host": HOST, "token": TOKEN}), flush=True)
                    # The parent closes stdin to stop the fixture cleanly.
                    await asyncio.to_thread(sys.stdin.buffer.read)


if __name__ == "__main__":
    asyncio.run(main())
