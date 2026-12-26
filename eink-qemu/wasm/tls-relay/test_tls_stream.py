"""Verify that the relay preserves a real, independently verified TLS stream."""
import asyncio
import importlib.util
import json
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

async def handshake(ws, context, hostname):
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
                incoming.write(await ws.recv())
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
                            await ws.send(json.dumps({"host": "example.test", "token": "test-secret"}))
                            self.assertEqual(await ws.recv(), '{"ready":true}')
                            tls, incoming, flush = await handshake(ws, client_tls, "example.test")
                            async with asyncio.timeout(10):
                                tls.write(b"ping")
                                await flush()
                                while True:
                                    try:
                                        self.assertEqual(tls.read(4), b"pong")
                                        break
                                    except ssl.SSLWantReadError:
                                        incoming.write(await ws.recv())
                        async with connect(url, origin="https://example.test") as ws:
                            await ws.send(json.dumps({"host": "example.test", "token": "test-secret"}))
                            self.assertEqual(await ws.recv(), '{"ready":true}')
                            with self.assertRaises(ssl.SSLCertVerificationError):
                                await handshake(ws, ssl.create_default_context(), "example.test")


if __name__ == "__main__":
    unittest.main()
