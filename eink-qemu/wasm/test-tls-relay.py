import asyncio
import importlib.util
import socket
from pathlib import Path
import unittest
from unittest.mock import patch
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect

spec = importlib.util.spec_from_file_location("relay", str(Path(__file__).with_name("tls-relay.py")))
relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)

class RelayTests(unittest.IsolatedAsyncioTestCase):
    def test_public_addresses(self):
        def record(ip):
            return (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443))
        self.assertEqual(len(relay.public_addresses([record("8.8.8.8")])), 1)
        for ip in ["127.0.0.1", "10.0.0.1", "169.254.169.254", "0.0.0.0"]:
            with self.assertRaises(ValueError):
                relay.public_addresses([record("8.8.8.8"), record(ip)])

    async def test_binary_forward_and_rejection(self):
        async def echo(reader, writer):
            data = await reader.readexactly(4)
            writer.write(data[::-1])
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        async with await asyncio.start_server(echo, "127.0.0.1", 0) as tcp:
            port = tcp.sockets[0].getsockname()[1]
            async def local(host):
                self.assertEqual(host, "example.org")
                return await asyncio.open_connection("127.0.0.1", port)
            async def handler(ws):
                await relay.relay(ws, "secret", {"example.org"})
            with patch.object(relay, "connect_public", local):
                async with serve(handler, "127.0.0.1", 0, origins=["https://example.test"]) as server:
                    url = "ws://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
                    async with connect(url, origin="https://example.test") as ws:
                        await ws.send('{"host":"example.org","token":"secret"}')
                        self.assertEqual(await ws.recv(), '{"ready":true}')
                        await ws.send(b"\x00\xffab")
                        self.assertEqual(await ws.recv(), b"ba\xff\x00")
                    async with connect(url, origin="https://example.test") as ws:
                        await ws.send('{"host":"example.org","token":"wrong"}')
                        await ws.wait_closed()
                        self.assertEqual(ws.close_code, 1008)

if __name__ == "__main__":
    unittest.main()
