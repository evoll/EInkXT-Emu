"""Optional TLS byte relay for browser emulation. Run behind a WSS reverse proxy.

Requires Python 3.11+ and websockets 16. Configure RELAY_TOKEN, RELAY_HOSTS
and RELAY_ORIGINS. Only explicitly listed public DNS hosts on port 443 are
reachable. TLS remains between the guest and the destination.
"""
import asyncio
import hmac
import ipaddress
import json
import os
import socket

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed


def public_addresses(records):
    addresses = []
    for family, socktype, proto, _, sockaddr in records:
        address = ipaddress.ip_address(sockaddr[0])
        if not address.is_global or address.is_multicast or address.is_reserved:
            raise ValueError("non-public destination")
        addresses.append((family, socktype, proto, sockaddr))
    if not addresses:
        raise ValueError("no destination addresses")
    return addresses


async def connect_public(host):
    loop = asyncio.get_running_loop()
    records = await asyncio.wait_for(loop.getaddrinfo(
        host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP), 10)
    addresses = public_addresses(records)
    last_error = None
    for family, socktype, proto, sockaddr in addresses:
        sock = socket.socket(family, socktype, proto)
        sock.setblocking(False)
        try:
            # Connect to the checked address, avoiding a second DNS lookup.
            await asyncio.wait_for(loop.sock_connect(sock, sockaddr), 10)
            return await asyncio.open_connection(sock=sock)
        except (OSError, TimeoutError) as error:
            last_error = error
            sock.close()
        except BaseException:
            sock.close()
            raise
    raise OSError("destination unavailable") from last_error


FLOW_WINDOW = 16  # 16 x 16 KiB, at most 256 KiB of unacknowledged TCP data
IDLE_TIMEOUT = 120  # seconds without actual relayed data or guest acknowledgements
CONNECT_TIMEOUT = 20  # total DNS + connection budget, below browser handshake timeout


async def relay(websocket, token, hosts):
    writer = None
    tasks = []
    try:
        message = await asyncio.wait_for(websocket.recv(), 10)
        if not isinstance(message, str) or len(message) > 1024:
            raise ValueError("invalid handshake")
        request = json.loads(message)
        supplied = request.get("token", "")
        host = request.get("host", "")
        if not isinstance(supplied, str) or not hmac.compare_digest(supplied, token):
            raise ValueError("invalid token")
        if not isinstance(host, str) or host not in hosts:
            raise ValueError("host not allowed")
        reader, writer = await asyncio.wait_for(connect_public(host), CONNECT_TIMEOUT)
        flow = request.get("flow") == 1
        await websocket.send('{"ready":true,"flow":1}' if flow else '{"ready":true}')
        credits = asyncio.BoundedSemaphore(FLOW_WINDOW)
        pending = 0
        drained = asyncio.Event()
        drained.set()
        loop = asyncio.get_running_loop()
        last_activity = loop.time()

        async def watch_idle():
            # WebSocket ping/pong is not guest TCP progress. Bound an abandoned
            # connection without imposing a maximum duration on active OTA.
            while True:
                remaining = IDLE_TIMEOUT - (loop.time() - last_activity)
                if remaining <= 0:
                    raise TimeoutError("relay idle")
                await asyncio.sleep(remaining)

        async def upstream():
            nonlocal pending, last_activity
            async for data in websocket:
                if flow and data == '{"ack":1}':
                    if pending <= 0:
                        raise ValueError("unexpected acknowledgement")
                    pending -= 1
                    last_activity = loop.time()
                    credits.release()
                    if not pending:
                        drained.set()
                    continue
                if not isinstance(data, bytes):
                    raise ValueError("binary frames required")
                writer.write(data)
                await writer.drain()
                if data:
                    last_activity = loop.time()

        async def downstream():
            nonlocal pending, last_activity
            while data := await reader.read(16384):
                if flow:
                    await asyncio.wait_for(credits.acquire(), 60)
                    pending += 1
                    drained.clear()
                await websocket.send(data)
                last_activity = loop.time()
            # Do not close the socket while the slow guest is still receiving
            # the already-sent TLS records (including the origin's close).
            if flow:
                await asyncio.wait_for(drained.wait(), 60)

        tasks = [asyncio.create_task(upstream()), asyncio.create_task(downstream()),
                 asyncio.create_task(watch_idle())]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except (ValueError, TypeError, AttributeError, OSError, TimeoutError, ConnectionClosed):
        await websocket.close(code=1008, reason="Relay connection unavailable")
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if writer:
            writer.close()
            await writer.wait_closed()


async def main():
    token = os.environ.get("RELAY_TOKEN", "")
    hosts = {s.strip().lower() for s in os.environ.get("RELAY_HOSTS", "").split(",") if s.strip()}
    origins = [s.strip() for s in os.environ.get("RELAY_ORIGINS", "").split(",") if s.strip()]
    if (not 32 <= len(token) <= 256 or any(not 33 <= ord(c) <= 126 for c in token)
            or token.startswith("REPLACE_") or not hosts or not origins or "*" in origins):
        raise SystemExit("Set RELAY_TOKEN (32–256 printable ASCII characters without spaces), RELAY_HOSTS and RELAY_ORIGINS")
    limit = asyncio.Semaphore(32)

    async def handler(websocket):
        if limit.locked():
            await websocket.close(code=1013, reason="Relay busy")
            return
        async with limit:
            await relay(websocket, token, hosts)

    async with serve(handler, "127.0.0.1", int(os.environ.get("RELAY_PORT", "8765")),
                     origins=origins, max_size=65536, max_queue=8,
                     compression=None, open_timeout=10):
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
