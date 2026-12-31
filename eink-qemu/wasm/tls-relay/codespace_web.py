"""Serve a trusted main web artifact and TLS relay on one private Codespaces port."""
import asyncio
from http import HTTPStatus
import hmac
import http.client
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
from urllib.parse import urlencode, urlsplit

from websockets.datastructures import Headers
from websockets.http11 import Response
import server

REPO = "evoll/EInkXT-Emu"


CDN = "fw.cdn-xteink.com"
MAX_IMAGE = 32 * 1024 * 1024
IMAGE_PATH = re.compile(
    r"/firmware/encrypted/ESP32S3_X4_(?:CLA|TL)_(?:Licorice|SSD1677)/"
    r"[a-fA-F0-9-]{36}/ota_type_[01]/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,200}\.xota"
)


RESOURCES = {
    "private.cdn-xteink.com": re.compile(
        r"/appstore/persist/listings/u_[a-f0-9]{32}/[a-f0-9-]{36}/open\.xtapp"),
    "public.cdn-xteink.com": re.compile(
        r"/fonts/system_default_(?:ttf|xtsf)/[0-9]{4}/[0-9]{2}/[0-9]{2}/"
        r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,150}\.(?:ttf|xtsf)"),
}


def download_image(path):
    if not IMAGE_PATH.fullmatch(path):
        raise ValueError("Unsupported firmware path")
    return fetch_file(CDN, path)


def fetch_file(host, path):
    # Never forward cookies, client-supplied headers or follow redirects.
    conn = http.client.HTTPSConnection(host, timeout=15)
    try:
        conn.request("GET", path)
        with conn.getresponse() as response:
            if response.status != 200 or (response.length or 0) > MAX_IMAGE:
                raise ValueError("Unexpected CDN response")
            expected = response.length
            data = response.read(MAX_IMAGE + 1)
            if (not 20 <= len(data) <= MAX_IMAGE
                    or host == CDN and not data.startswith(b"XOTA")
                    or data.lstrip().startswith((b"<", b"{")) and host != CDN
                    or expected is not None and expected != len(data)):
                raise ValueError("Invalid firmware response")
            return data
    finally:
        conn.close()


def origin():
    name = os.environ.get("CODESPACE_NAME", "")
    domain = os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "")
    if not re.fullmatch(r"[a-z0-9-]+", name) or not re.fullmatch(r"[a-z0-9.-]+", domain):
        raise SystemExit("Run in a GitHub Codespace with port forwarding enabled.")
    return f"https://{name}-8765.{domain}"


def download(directory):
    runs = json.loads(subprocess.check_output([
        "gh", "run", "list", "-R", REPO, "--workflow", "build.yml", "--branch", "main",
        "--event", "push", "--status", "success", "--limit", "1", "--json", "databaseId,headSha"]))
    if not runs:
        raise SystemExit("No successful main build is available.")
    run = runs[0]
    print("Downloading verified main run", run["databaseId"], run["headSha"], flush=True)
    subprocess.run(["gh", "run", "download", str(run["databaseId"]), "-R", REPO,
                    "--name", "EInkXT-Emu-g" + run["headSha"][:8] + "-wasm",
                    "--dir", str(directory)], check=True)


async def start(directory, public_origin, token, port=8765):
    root = directory.resolve(strict=True)
    files = {"/" + p.relative_to(root).as_posix(): p for p in root.rglob("*")
             if p.is_file() and p.resolve().is_relative_to(root)}
    files["/"] = files["/index.html"]
    hosts = set(next(line for line in Path(__file__).with_name("relay.env.example")
                     .read_text().splitlines() if line.startswith("RELAY_HOSTS=")).split("=", 1)[1].split(","))
    slots = asyncio.Semaphore(16)

    downloads = asyncio.Semaphore(2)

    async def route(connection, request):
        if request.path.startswith(("/xota/", "/resource/")):
            image = request.path.startswith("/xota/")
            if image:
                host, path = CDN, request.path[len("/xota"):]
                allowed = IMAGE_PATH.fullmatch(path)
            else:
                host, _, tail = request.path[len("/resource/"):].partition("/")
                path = "/" + tail
                allowed = host in RESOURCES and RESOURCES[host].fullmatch(path)
                query = request.headers.get_all("X-EInkXT-Query")
                if query:
                    if len(query) != 1 or not re.fullmatch(r"[!-~]{1,3072}", query[0]):
                        return connection.respond(HTTPStatus.BAD_REQUEST, "Invalid query")
                    path += "?" + query[0]
            auth = request.headers.get_all("X-EInkXT-Relay")
            if (len(auth) != 1 or not hmac.compare_digest(auth[0].encode(), token.encode())
                    or host not in hosts or not allowed):
                return connection.respond(HTTPStatus.FORBIDDEN, "Rejected")
            if downloads.locked():
                return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE, "Busy")
            async with downloads:
                try:
                    if image:
                        data = await asyncio.to_thread(download_image, path)
                    else:
                        data = await asyncio.to_thread(fetch_file, host, path)
                except (OSError, ValueError, http.client.HTTPException):
                    return connection.respond(HTTPStatus.BAD_GATEWAY, "CDN unavailable")
            return Response(200, "OK", Headers({
                "Content-Type": "application/octet-stream", "Content-Length": str(len(data)),
                "Cache-Control": "no-store", "Connection": "close",
                "Cross-Origin-Resource-Policy": "same-origin"}), data)
        path = urlsplit(request.path).path
        if path == "/relay" and request.headers.get_all("Upgrade") == ["websocket"]:
            return None
        if path not in files or "Upgrade" in request.headers:
            return connection.respond(HTTPStatus.NOT_FOUND, "Not found")
        file = files[path]
        body = await asyncio.to_thread(file.read_bytes)
        mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        headers = Headers({"Content-Type": mime, "Content-Length": str(len(body)),
                           "Cache-Control": "no-store", "Connection": "close",
                           "Cross-Origin-Opener-Policy": "same-origin",
                           "Cross-Origin-Embedder-Policy": "require-corp",
                           "Cross-Origin-Resource-Policy": "same-origin",
                           "X-Frame-Options": "SAMEORIGIN", "Referrer-Policy": "no-referrer"})
        return Response(200, "OK", headers, body)

    async def forward(ws):
        if slots.locked():
            await ws.close(code=1013, reason="Relay busy")
            return
        async with slots:
            await server.relay(ws, token, hosts)

    return await server.serve(forward, "127.0.0.1", port, process_request=route,
                              origins=[public_origin], max_size=65536, max_queue=8,
                              compression=None, open_timeout=10)


async def main():
    public = origin()
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        download(directory)
        token = secrets.token_hex(32)
        async with await start(directory, public, token):
            params = urlencode(dict(tlsRelay="wss://" + urlsplit(public).netloc + "/relay",
                                    relayToken=token))
            print("Keep port 8765 private. Open this private link in your browser. "
                  "Do not share it. Ctrl-C stops the session.", flush=True)
            print(public + "/#" + params, flush=True)
            await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
