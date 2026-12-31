"""Verify that the relay preserves a real, independently verified TLS stream."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import ssl
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

spec = importlib.util.spec_from_file_location("relay", Path(__file__).with_name("server.py"))
relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)

async def receive_tls(ws, incoming, flow=False):
    data = await ws.recv()
    if not isinstance(data, bytes):
        raise AssertionError("TLS relay returned a non-binary frame")
    incoming.write(data)
    if flow:
        await ws.send('{"ack":1}')


async def handshake(ws, context, hostname, flow=False):
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = context.wrap_bio(incoming, outgoing, server_hostname=hostname)

    async def flush():
        while outgoing.pending:
            await ws.send(outgoing.read())

    async with asyncio.timeout(10):
        while True:
            try:
                tls.do_handshake()
                await flush()
                return tls, incoming, flush
            except ssl.SSLWantReadError:
                await flush()
                await receive_tls(ws, incoming, flow)
            except ssl.SSLCertVerificationError:
                await flush()  # Deliver the client's fatal alert to the origin.
                raise


class TLSStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_verified_tls_through_websocket(self):
        loop = asyncio.get_running_loop()
        previous_handler = loop.get_exception_handler()

        def handle_expected_alert(event_loop, context):
            if (context.get("message") == "Error on transport creation for incoming connection"
                    and isinstance(context.get("exception"), (ssl.SSLError, ConnectionResetError))):
                return
            if previous_handler:
                previous_handler(event_loop, context)
            else:
                event_loop.default_exception_handler(context)

        loop.set_exception_handler(handle_expected_alert)
        self.addCleanup(loop.set_exception_handler, previous_handler)
        with tempfile.TemporaryDirectory() as directory:
            cert, key = Path(directory) / "cert.pem", Path(directory) / "key.pem"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "ec",
                            "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                            "-keyout", str(key), "-out", str(cert), "-days", "1",
                            "-subj", "/CN=example.test", "-addext", "subjectAltName=DNS:example.test"],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server_tls.load_cert_chain(cert, key)
            client_tls = ssl.create_default_context(cafile=str(cert))

            async def origin(reader, writer):
                try:
                    self.assertEqual(await reader.readexactly(4), b"ping")
                    writer.write(b"pong")
                    await writer.drain()
                finally:
                    writer.close()
                    await writer.wait_closed()

            async with await asyncio.start_server(origin, "127.0.0.1", 0, ssl=server_tls) as tcp:
                port = tcp.sockets[0].getsockname()[1]

                async def local(host):
                    self.assertEqual(host, "example.test")
                    return await asyncio.open_connection("127.0.0.1", port)

                async def handler(ws):
                    await relay.relay(ws, "test-secret", {"example.test"})

                with patch.object(relay, "connect_public", local):
                    async with serve(handler, "127.0.0.1", 0, origins=["https://example.test"]) as server:
                        url = "ws://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
                        async with connect(url, origin="https://example.test") as ws:
                            await ws.send(json.dumps({"host": "example.test", "token": "test-secret", "flow": 1}))
                            self.assertEqual(await ws.recv(), '{"ready":true,"flow":1}')
                            tls, incoming, flush = await handshake(ws, client_tls, "example.test", flow=True)
                            async with asyncio.timeout(10):
                                tls.write(b"ping")
                                await flush()
                                while True:
                                    try:
                                        self.assertEqual(tls.read(4), b"pong")
                                        break
                                    except ssl.SSLWantReadError:
                                        await receive_tls(ws, incoming, flow=True)
                        async with connect(url, origin="https://example.test") as ws:
                            await ws.send(json.dumps({"host": "example.test", "token": "test-secret"}))
                            self.assertEqual(await ws.recv(), '{"ready":true}')
                            with self.assertRaises(ssl.SSLCertVerificationError):
                                await handshake(ws, ssl.create_default_context(), "example.test")


    @unittest.skipUnless(os.environ.get("EINKXT_LIVE_TLS") == "1" or
                         os.environ.get("GITHUB_WORKFLOW") == "TLS relay tests",
                         "live outbound TLS test requires network access")
    async def test_real_origins_through_websocket(self):
        # No firmware payload or update request: verify the intact TLS
        # certificate, then read the first HTTP response line for a HEAD /.
        # This uses actual public DNS and the relay's unmodified dialer.
        hosts = {"api-prod.xteink.cc", "fw.cdn-xteink.com", "overseas-cdn-file.xteink.com",
                 "private.cdn-xteink.com", "public.cdn-xteink.com",
                 "github.com", "release-assets.githubusercontent.com"}

        async def handler(ws):
            await relay.relay(ws, "fixture-live-test", hosts)

        async def check(url, host):
            async with asyncio.timeout(30):
                async with connect(url, origin="https://example.test") as ws:
                    await ws.send(json.dumps({"host": host, "token": "fixture-live-test", "flow": 1}))
                    self.assertEqual(await ws.recv(), '{"ready":true,"flow":1}')
                    tls, incoming, flush = await handshake(
                        ws, ssl.create_default_context(), host, flow=True)
                    self.assertTrue(tls.getpeercert().get("subject"))
                    tls.write(f"HEAD / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode("ascii"))
                    await flush()
                    data = bytearray()
                    while b"\r\n" not in data:
                        try:
                            chunk = tls.read(4096)
                            if not chunk:
                                self.fail("Origin closed before sending HTTP response")
                            data.extend(chunk)
                            self.assertLessEqual(len(data), 16384)
                        except ssl.SSLWantReadError:
                            await receive_tls(ws, incoming, flow=True)
                    status = bytes(data).split(b"\r\n", 1)[0]
                    self.assertRegex(status, rb"^HTTP/1\.[01] [1-5][0-9]{2}(?: |$)")
                    print(f"Verified end-to-end TLS: {host} {tls.version()} {status.decode('ascii', 'replace')}")

        async with serve(handler, "127.0.0.1", 0, origins=["https://example.test"]) as server:
            url = "ws://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
            results = await asyncio.gather(*(check(url, host) for host in sorted(hosts)), return_exceptions=True)
            for host, result in zip(sorted(hosts), results):
                with self.subTest(host=host):
                    if isinstance(result, BaseException):
                        raise result


if __name__ == "__main__":
    unittest.main()
