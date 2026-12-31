import asyncio
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.request import urlopen

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

import codespace_web


class CodespaceWebTests(unittest.IsolatedAsyncioTestCase):
    async def test_forwarded_web_and_socket(self):
        with patch.dict(os.environ, CODESPACE_NAME="test-space",
                        GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN="app.github.dev"):
            origin = codespace_web.origin()
        self.assertEqual(origin, "https://test-space-8765.app.github.dev")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.html").write_bytes(b"web")
            (root / "guest.wasm").write_bytes(b"wasm")
            async with await codespace_web.start(root, origin, "a"*64, 0) as listener:
                host = "127.0.0.1:" + str(listener.sockets[0].getsockname()[1])
                def check():
                    with urlopen("http://" + host + "/guest.wasm", timeout=5) as response:
                        self.assertEqual(response.headers["Content-Type"], "application/wasm")
                        self.assertEqual(response.headers["Cross-Origin-Embedder-Policy"], "require-corp")
                        self.assertEqual(response.headers["X-Frame-Options"], "SAMEORIGIN")
                        self.assertEqual(response.read(), b"wasm")
                await asyncio.to_thread(check)
                async with connect("ws://" + host + "/relay", origin=origin, proxy=None) as ws:
                    await ws.send('{"host":"api-prod.xteink.cc","token":"invalid"}')
                    with self.assertRaises(ConnectionClosed) as closed:
                        await ws.recv()
                    self.assertEqual(closed.exception.rcvd.code, 1008)

    async def test_private_image_requires_auth_and_exact_path(self):
        from urllib.error import HTTPError
        from urllib.request import Request
        path = "/firmware/encrypted/ESP32S3_X4_CLA_Licorice/368e7fa6-49aa-4778-9cdc-e0dcafaca7f8/ota_type_1/image.xota"
        token = "b" * 64
        with tempfile.TemporaryDirectory() as tmp, patch.object(codespace_web, "download_image", return_value=b"XOTA" + bytes(20)) as get:
            root = Path(tmp)
            (root / "index.html").write_bytes(b"web")
            async with await codespace_web.start(root, "https://example.test", token, 0) as listener:
                prefix = "http://127.0.0.1:" + str(listener.sockets[0].getsockname()[1]) + "/xota"
                def check():
                    def fetch(target, key):
                        req = Request(prefix + target, headers={"X-EInkXT-Relay": key})
                        with urlopen(req, timeout=3) as response:
                            return response.read()
                    for target, key in [(path, "wrong"), (path + "?secret=1", token),
                                        (path.replace("image", "../image"), token)]:
                        with self.assertRaises(HTTPError) as error:
                            fetch(target, key)
                        self.assertEqual(error.exception.code, 403)
                    self.assertEqual(fetch(path, token), b"XOTA" + bytes(20))
                    get.assert_called_once_with(path)
                await asyncio.to_thread(check)

    def test_cdn_response_validation(self):
        path = "/firmware/encrypted/ESP32S3_X4_TL_SSD1677/368e7fa6-49aa-4778-9cdc-e0dcafaca7f8/ota_type_0/image.xota"
        with patch("codespace_web.http.client.HTTPSConnection") as https:
            conn = https.return_value
            response = conn.getresponse.return_value.__enter__.return_value
            data = b"XOTA" + bytes(20)
            for status, length, body in [(302, 24, data), (200, 25, data),
                                         (200, 24, bytes(24)), (200, 33554433, data)]:
                response.status, response.length = status, length
                response.read.return_value = body
                with self.assertRaises(ValueError):
                    codespace_web.download_image(path)
            response.status, response.length = 200, 24
            self.assertEqual(codespace_web.download_image(path), data)
            https.assert_called_with("fw.cdn-xteink.com", timeout=15)
            conn.request.assert_called_with("GET", path)

    async def test_stock_resource_paths(self):
        from urllib.error import HTTPError
        from urllib.request import Request
        font = "/fonts/system_default_ttf/2026/09/10/MiSans-Demibold.ttf"
        host = "public.cdn-xteink.com"
        token = "c" * 64
        with tempfile.TemporaryDirectory() as tmp, patch.object(codespace_web, "fetch_file", return_value=bytes(42)) as get:
            root = Path(tmp)
            (root / "index.html").write_bytes(b"web")
            async with await codespace_web.start(root, "https://example.test", token, 0) as listener:
                prefix = "http://127.0.0.1:" + str(listener.sockets[0].getsockname()[1]) + "/resource/"
                def check():
                    def fetch(path):
                        req = Request(prefix + path, headers={"X-EInkXT-Relay": token, "X-EInkXT-Query": "key=opaque"})
                        with urlopen(req, timeout=3) as response:
                            return response.read()
                    for path in ["private.cdn-xteink.com" + font, host + "/other.ttf",
                                 host + font + "/../test.ttf", host + ".example.org" + font]:
                        with self.assertRaises(HTTPError) as error:
                            fetch(path)
                        self.assertEqual(error.exception.code, 403)
                    self.assertEqual(fetch(host + font), bytes(42))
                    get.assert_called_once_with(host, font + "?key=opaque")
                await asyncio.to_thread(check)
