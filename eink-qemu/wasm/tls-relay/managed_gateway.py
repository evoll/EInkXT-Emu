"""Optional private-credential adapter on a separate public edge host."""
import asyncio
import json
import os
import re
from urllib.parse import urlsplit

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

HOSTS = frozenset({
    "api-prod.xteink.cc", "fw.cdn-xteink.com", "private.cdn-xteink.com",
    "public.cdn-xteink.com", "overseas-cdn-file.xteink.com",
    "overseas-static-file.xteink.com", "overseas-static-file.oss-ap-southeast-1.aliyuncs.com",
})
LIMITS = dict(compression=None, max_size=65536, max_queue=8, open_timeout=10,
              close_timeout=3)


class Direct(connect):
    def process_redirect(self, exc):
        # Never forward the server credential to a redirect target.
        return exc


async def copy(source, destination, ack=False):
    async for frame in source:
        if not isinstance(frame, bytes) and not (ack and frame == '{"ack":1}'):
            raise ValueError("unexpected control frame")
        await destination.send(frame)


async def bridge(client, endpoint, secret, origin):
    tasks = []
    try:
        if client.request.path != "/managed/":
            raise ValueError("wrong path")
        raw = await asyncio.wait_for(client.recv(), 8)
        if not isinstance(raw, str) or len(raw) > 1024:
            raise ValueError("invalid hello")
        hello = json.loads(raw)
        host = hello.get("host")
        # A tab nonce identifies the protocol only. Access control is at the edge.
        if (host not in HOSTS or hello.get("flow") != 1 or
                not re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", hello.get("token", ""))):
            raise ValueError("invalid destination")
        async with Direct(endpoint, origin=origin, proxy=None, **LIMITS) as upstream:
            await upstream.send(json.dumps(dict(host=host, token=secret, flow=1)))
            ready = await asyncio.wait_for(upstream.recv(), 20)
            if json.loads(ready) != {"ready": True, "flow": 1}:
                raise ValueError("unexpected upstream response")
            await client.send('{"ready":true,"flow":1}')
            tasks = [asyncio.create_task(copy(client, upstream, True)),
                     asyncio.create_task(copy(upstream, client))]
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
    except Exception:
        # Never reflect upstream URLs, response frames or exception details.
        await client.close(code=1011, reason="Managed relay unavailable")
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def main():
    endpoint = os.environ.get("MANAGED_UPSTREAM", "")
    secret = os.environ.get("MANAGED_TOKEN", "")
    origin = os.environ.get("MANAGED_ORIGIN", "https://evoll.github.io")
    url = urlsplit(endpoint)
    if (url.scheme != "wss" or not url.hostname or url.username is not None or
            url.query or url.fragment or not re.fullmatch(r"[!-~]{32,256}", secret) or
            secret.startswith("REPLACE_") or not re.fullmatch(r"https://[a-zA-Z0-9.-]+", origin)):
        raise SystemExit("Check MANAGED_UPSTREAM, MANAGED_TOKEN and MANAGED_ORIGIN")
    limit = asyncio.Semaphore(12)

    async def handler(client):
        if limit.locked():
            await client.close(code=1013, reason="Busy")
            return
        async with limit:
            await bridge(client, endpoint, secret, origin)

    async with serve(handler, "127.0.0.1", 8766, origins=[origin], **LIMITS):
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
