import asyncio
import json
import unittest
import uuid

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosedError
import managed_gateway as gateway


class GatewayTest(unittest.IsolatedAsyncioTestCase):
    def test_local_token_cannot_be_forwarded_to_an_external_host(self):
        env = dict(MANAGED_LOCAL="1", RELAY_TOKEN="a" * 64)
        self.assertEqual(gateway.settings(env)[:2], ("ws://127.0.0.1:8765/", "a" * 64))
        for override in [dict(RELAY_PORT="8766"), dict(RELAY_PORT="8765@other"),
                         dict(MANAGED_UPSTREAM="wss://other.invalid/"), dict(RELAY_TOKEN="")]:
            with self.assertRaises(SystemExit):
                gateway.settings(env | override)
        with self.assertRaises(SystemExit):
            gateway.settings(dict(MANAGED_TOKEN="x" * 64, MANAGED_UPSTREAM="ws://other.invalid"))

    async def test_flow_and_destinations(self):
        hosts = gateway.managed_hosts({"RELAY_HOSTS": "github.com"})
        self.assertEqual(hosts, gateway.HOSTS)
        self.assertEqual(gateway.managed_hosts({"MANAGED_GITHUB": "0"}), hosts)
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
            await gateway.bridge(ws, endpoint, secret, origin, hosts)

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

            hosts = gateway.managed_hosts({"MANAGED_GITHUB": "1"})
            for host in ("github.com.invalid", "user.github.io", "api.github.com:443", "127.0.0.1"):
                async with connect(url, proxy=None) as ws:
                    await ws.send(json.dumps(dict(hello, host=host)))
                    with self.assertRaises(ConnectionClosedError):
                        await ws.recv()
            self.assertEqual(len(requests), 1)
            for host in ("api.github.com", "github.com", "release-assets.githubusercontent.com",
                         "objects.githubusercontent.com", "raw.githubusercontent.com", hello["host"]):
                ack.clear()
                async with connect(url, proxy=None) as ws:
                    await ws.send(json.dumps(dict(hello, host=host)))
                    self.assertEqual(await ws.recv(), '{"ready":true,"flow":1}')
                    self.assertEqual(requests[-1], dict(hello, host=host, token=secret))
                    await ws.send(b"opaque")
                    self.assertEqual(await ws.recv(), b"opaque")
                    await ws.send('{"ack":1}')
                    await asyncio.wait_for(ack.wait(), 2)

    async def test_redirect_is_never_followed(self):
        error = ValueError()
        self.assertIs(gateway.Direct.process_redirect(None, error), error)
