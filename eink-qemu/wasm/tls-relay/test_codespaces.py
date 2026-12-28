import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import codespaces
from urllib.parse import parse_qs, urlsplit


class CodespacesTests(unittest.TestCase):
    def test_default_hosts_match_deployment_example(self):
        sample = Path(__file__).with_name("relay.env.example").read_text()
        expected = set(next(line.split("=", 1)[1] for line in sample.splitlines()
                            if line.startswith("RELAY_HOSTS=")).split(","))
        self.assertIn("fw.cdn-xteink.com", expected)
        with tempfile.TemporaryDirectory() as home:
            with patch.dict(os.environ, {"HOME": home, "CODESPACE_NAME": "test-space"}, clear=True), \
                 patch.object(sys, "argv", ["codespaces.py"]), patch.object(os, "execve") as launch:
                codespaces.main()
            self.assertEqual(set(launch.call_args.args[2]["RELAY_HOSTS"].split(",")), expected)

    def test_url_uses_private_stable_token(self):
        script = Path(__file__).with_name("codespaces.py")
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home, CODESPACE_NAME="test-space",
                       GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN="app.github.dev",
                       EINKXT_EMULATOR_URL="https://example.test/emu/")
            def url():
                return subprocess.check_output([sys.executable, str(script), "--url"],
                                               env=env, text=True).strip()
            first = url()
            self.assertEqual(first, url())
            parsed = urlsplit(first)
            self.assertEqual(parsed.path, "/emu/")
            params = parse_qs(parsed.fragment)
            self.assertEqual(params["tlsRelay"], ["wss://test-space-8765.app.github.dev/"])
            token = Path(home) / ".config/einkxt-relay/token"
            self.assertEqual(token.stat().st_mode & 0o777, 0o600)
            self.assertEqual(params["relayToken"], [token.read_text()])
            self.assertGreaterEqual(len(token.read_text()), 32)
            del env["EINKXT_EMULATOR_URL"]
            self.assertEqual(urlsplit(url()).path, "/EInkXT-Emu/")


if __name__ == "__main__":
    unittest.main()
