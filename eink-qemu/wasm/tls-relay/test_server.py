import asyncio
import importlib.util
import socket
from pathlib import Path
import unittest
from unittest.mock import patch
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect

spec = importlib.util.spec_from_file_location("relay", str(Path(__file__).with_name("server.py")))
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

    async def test_idle_connection_releases_origin_and_websocket(self):
        disconnected = asyncio.Event()
        async def origin(reader, writer):
            try:
                await reader.read()
            finally:
                writer.close()
                await writer.wait_closed()
                disconnected.set()

        async with await asyncio.start_server(origin, "127.0.0.1", 0) as tcp:
            port = tcp.sockets[0].getsockname()[1]
            async def local(host):
                return await asyncio.open_connection("127.0.0.1", port)
            async def handler(ws):
                await relay.relay(ws, "secret", {"example.org"})
            with patch.object(relay, "connect_public", local), patch.object(relay, "IDLE_TIMEOUT", 0.1, create=True):
                async with serve(handler, "127.0.0.1", 0) as server:
                    url = "ws://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
                    async with connect(url) as ws:
                        await ws.send('{"host":"example.org","token":"secret","flow":1}')
                        self.assertEqual(await ws.recv(), '{"ready":true,"flow":1}')
                        await asyncio.wait_for(ws.wait_closed(), 2)
                        self.assertEqual(ws.close_code, 1008)
                        await asyncio.wait_for(disconnected.wait(), 2)

    async def test_active_connection_is_not_limited_to_idle_period(self):
        async def origin(reader, writer):
            try:
                while data := await reader.read(1024):
                    writer.write(data)
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()
        async with await asyncio.start_server(origin, "127.0.0.1", 0) as tcp:
            port = tcp.sockets[0].getsockname()[1]
            async def local(host):
                return await asyncio.open_connection("127.0.0.1", port)
            async def handler(ws):
                await relay.relay(ws, "secret", {"example.org"})
            with patch.object(relay, "connect_public", local), patch.object(relay, "IDLE_TIMEOUT", 0.3):
                async with serve(handler, "127.0.0.1", 0) as server:
                    url = "ws://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
                    async with connect(url) as ws:
                        await ws.send('{"host":"example.org","token":"secret","flow":1}')
                        self.assertEqual(await ws.recv(), '{"ready":true,"flow":1}')
                        for _ in range(6):
                            await asyncio.sleep(0.08)
                            await ws.send(b"active")
                            self.assertEqual(await ws.recv(), b"active")
                            await ws.send('{"ack":1}')
                        self.assertIsNone(ws.close_code)

    async def test_flow_control_large_download(self):
        # A slow browser guest cannot consume a multi-megabyte OTA at the
        # speed of the relay's origin connection. Stop after the window,
        # then acknowledge each frame; EOF must wait for the final ACK.
        payload = bytes(range(256)) * (6 * 1024 * 1024 // 256)
        async def origin(reader, writer):
            try:
                writer.write(payload)
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()
        async with await asyncio.start_server(origin, "127.0.0.1", 0) as tcp:
            port = tcp.sockets[0].getsockname()[1]
            async def local(host):
                return await asyncio.open_connection("127.0.0.1", port)
            async def handler(ws):
                await relay.relay(ws, "secret", {"example.org"})
            with patch.object(relay, "connect_public", local):
                async with serve(handler, "127.0.0.1", 0) as server:
                    url = "ws://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
                    async with connect(url) as ws:
                        await ws.send('{"host":"example.org","token":"secret","flow":1}')
                        self.assertEqual(await ws.recv(), '{"ready":true,"flow":1}')
                        received = bytearray()
                        for _ in range(relay.FLOW_WINDOW):
                            received.extend(await ws.recv())
                        self.assertLessEqual(len(received), 256 * 1024)
                        with self.assertRaises(TimeoutError):
                            await asyncio.wait_for(ws.recv(), 0.1)
                        for _ in range(relay.FLOW_WINDOW):
                            await ws.send('{"ack":1}')
                        async with asyncio.timeout(15):
                            while len(received) < len(payload):
                                received.extend(await ws.recv())
                                if len(received) == len(payload):
                                    self.assertIsNone(ws.close_code)
                                await ws.send('{"ack":1}')
                            await ws.wait_closed()
                        self.assertEqual(received, payload)
                        self.assertEqual(ws.close_code, 1000)

if __name__ == "__main__":
    unittest.main()
