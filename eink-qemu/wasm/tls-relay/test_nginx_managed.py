"""Opt-in loopback integration of both WSS locations, without a public origin."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import uuid

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosedError, InvalidStatus

import managed_gateway
import server

HERE = Path(__file__).resolve().parent
ORIGIN = "https://app.invalid"
HOST = "api-prod.xteink.cc"


@unittest.skipUnless(os.getenv("EINKXT_TEST_NGINX") == "1", "requires nginx and openssl")
class NginxRoutes(unittest.IsolatedAsyncioTestCase):
    async def test_private_and_managed(self):
        token = secrets.token_hex(32)
        nonce = str(uuid.uuid4())
        destinations = []

        async def echo(reader, writer):
            try:
                writer.write(await reader.readexactly(4))
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        async def local_destination(host):
            destinations.append(host)
            return await asyncio.open_connection("127.0.0.1", target.sockets[0].getsockname()[1])

        async def private(ws):
            await server.relay(ws, token, {HOST})

        async def managed(ws):
            await managed_gateway.bridge(ws, endpoint, token, ORIGIN)

        async with await asyncio.start_server(echo, "127.0.0.1", 0) as target, \
                serve(private, "127.0.0.1", 0, origins=[ORIGIN]) as upstream, \
                serve(managed, "127.0.0.1", 0, origins=[ORIGIN]) as adapter:
            port = upstream.sockets[0].getsockname()[1]
            endpoint, _, _ = managed_gateway.settings(dict(
                MANAGED_LOCAL="1", RELAY_PORT=str(port), RELAY_TOKEN=token, MANAGED_ORIGIN=ORIGIN))
            with tempfile.TemporaryDirectory() as tmp, patch.object(server, "connect_public", local_destination):
                await self.exercise(Path(tmp), port, adapter.sockets[0].getsockname()[1], token, nonce)
        self.assertEqual(destinations, [HOST, HOST])

    async def exercise(self, tmp, private_port, managed_port, token, nonce):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        subprocess.run(["openssl", "req", "-x509", "-nodes", "-newkey", "rsa:2048",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                        "-days", "1", "-keyout", "key.pem", "-out", "cert.pem"],
                       cwd=tmp, stderr=subprocess.PIPE, check=True)
        ctx = ssl.create_default_context(cafile=str(tmp / "cert.pem"))
        limits = (HERE / "nginx-managed-limits.conf").read_text()
        custom = (HERE / "nginx-location.conf").read_text().replace(":8765;", f":{private_port};")
        public = (HERE / "nginx-managed-location.conf").read_text().replace(":8766;", f":{managed_port};")
        (tmp / "nginx.conf").write_text(f"""
daemon off;
pid nginx.pid;
error_log stderr crit;
events {{}}
http {{
    access_log off;
    client_body_temp_path body;
    proxy_temp_path proxy;
    fastcgi_temp_path fastcgi;
    uwsgi_temp_path uwsgi;
    scgi_temp_path scgi;
    {limits}
    server {{
        listen 127.0.0.1:{port} ssl;
        ssl_certificate cert.pem;
        ssl_certificate_key key.pem;
        {custom}
        {public}
        location / {{ return 404; }}
    }}
}}
""")
        proc = await asyncio.create_subprocess_exec("nginx", "-p", str(tmp), "-c", str(tmp / "nginx.conf"),
                                                    "-e", "stderr")
        try:
            def dial(path, origin=ORIGIN):
                return connect(f"wss://127.0.0.1:{port}/{path}", ssl=ctx, origin=origin,
                               open_timeout=3, close_timeout=1, proxy=None)

            for _ in range(80):
                try:
                    async with dial("managed/", "https://wrong.invalid"):
                        self.fail("unexpected origin accepted")
                except InvalidStatus as exc:
                    self.assertEqual(exc.response.status_code, 403)
                    break
                except ConnectionRefusedError:
                    await asyncio.sleep(.05)
            else:
                self.fail("nginx failed to start")
            for path, credential, accepted in [
                    ("einkxt-ws/", nonce, False), ("managed/", token, False),
                    ("einkxt-ws/", token, True), ("managed/", nonce, True)]:
                async with dial(path) as ws:
                    await ws.send(json.dumps(dict(host=HOST, token=credential, flow=1)))
                    if not accepted:
                        with self.assertRaises(ConnectionClosedError):
                            await asyncio.wait_for(ws.recv(), 3)
                        continue
                    self.assertEqual(json.loads(await asyncio.wait_for(ws.recv(), 3)), {"ready": True, "flow": 1})
                    await ws.send(b"test")
                    self.assertEqual(await asyncio.wait_for(ws.recv(), 3), b"test")
                    await ws.send('{"ack":1}')
                    await asyncio.wait_for(ws.wait_closed(), 4)
                    self.assertEqual(ws.close_code, 1000)
        finally:
            if proc.returncode is None:
                proc.terminate()
            await proc.wait()
