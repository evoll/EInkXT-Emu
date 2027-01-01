import asyncio
import json
import unittest
import uuid

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosedError
import managed_gateway as gateway


class GatewayTest(unittest.IsolatedAsyncioTestCase):
    async def test_flow_and_destinations(self):
        requests = []
        ack = asyncio.Event()
        origin = "https://evoll.github.io"
        secret = "private" * 8

        async def upstream(ws):
            requests.append(json.loads(await ws.recv()))
            await ws.send('{"ready":true,"flow":1}')
            await ws.send(await ws.recv())
            if await ws.recv() == '{"ack":1}':
                ack.set()

        async def edge(ws):
            await gateway.bridge(ws, endpoint, secret, origin)

        async with serve(upstream, "127.0.0.1", 0, origins=[origin]) as server, \
                   serve(edge, "127.0.0.1", 0) as front:
            endpoint = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            url = f"ws://127.0.0.1:{front.sockets[0].getsockname()[1]}/managed/"
            hello = dict(host="api-prod.xteink.cc", token=str(uuid.uuid4()), flow=1)
            for invalid in [dict(hello, host="github.com"), dict(hello, token=secret), []]:
                async with connect(url, proxy=None) as ws:
                    await ws.send(json.dumps(invalid))
                    with self.assertRaises(ConnectionClosedError):
                        await ws.recv()
            self.assertEqual(requests, [])
            async with connect(url, proxy=None) as ws:
                await ws.send(json.dumps(hello))
                self.assertEqual(await ws.recv(), '{"ready":true,"flow":1}')
                await ws.send(b"opaque")
                self.assertEqual(await ws.recv(), b"opaque")
                await ws.send('{"ack":1}')
                await asyncio.wait_for(ack.wait(), 2)
            self.assertEqual(requests, [dict(hello, token=secret)])

    async def test_redirect_is_never_followed(self):
        error = ValueError()
        self.assertIs(gateway.Direct.process_redirect(None, error), error)
