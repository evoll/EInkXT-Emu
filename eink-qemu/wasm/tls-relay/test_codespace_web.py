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
