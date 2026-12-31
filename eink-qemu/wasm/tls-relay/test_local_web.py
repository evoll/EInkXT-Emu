import asyncio
import json
from pathlib import Path
import re
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

import local_web


class LocalWebTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_launch(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            page = '<head></head><input id="setup-relay-enabled">'
            (path / 'index.html').write_text(page)
            ready = asyncio.get_running_loop().create_future()
            task = asyncio.create_task(local_web.run(path, 0, ready))
            try:
                origin = await asyncio.wait_for(ready, 5)
                def read():
                    with urlopen(origin + '/?wifi=on', timeout=3) as response:
                        self.assertIn('no-store', response.headers.get_all('Cache-Control'))
                        self.assertEqual(response.headers['Cross-Origin-Embedder-Policy'], 'require-corp')
                        return response.read().decode()
                html = await asyncio.to_thread(read)
                self.assertEqual((path / 'index.html').read_text(), page)
                port, token = re.search(r'content="([0-9]+)" data-token="([0-9a-f]{64})"', html).groups()
                self.assertNotIn(token, origin)
                with self.assertRaises(HTTPError) as err:
                    await asyncio.to_thread(urlopen, Request(origin, headers={'Host': 'foreign.example'}))
                self.assertEqual(err.exception.code, 403)
                url = 'ws://127.0.0.1:' + port + '/'
                with self.assertRaises(InvalidStatus):
                    async with connect(url, origin='https://foreign.example', proxy=None):
                        self.fail('unexpected foreign connection')
                async with connect(url, origin=origin, proxy=None) as ws:
                    await ws.send(json.dumps(dict(host='unlisted.example', token=token)))
                    with self.assertRaises(ConnectionClosed) as closed:
                        await ws.recv()
                    self.assertEqual(closed.exception.rcvd.code, 1008)
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
