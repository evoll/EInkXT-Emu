# Optional TLS relay deployment

For a separate public edge with server-side credentials see [Managed relay](MANAGED.md).

This directory contains the relay, dependency pin, systemd service, environment
example and an Nginx location. The relay forwards TLS bytes to explicitly
allowlisted public hosts on port 443. It does not decrypt guest traffic.
The web build enables the built-in relay by default when a valid gateway is configured. Browser Fetch remains available by clearing the relay checkbox.

## Run the web emulator locally with automatic TLS forwarding

From the repository root, use Python 3.11+ and a trusted, unpacked web build
containing the relay switch and launcher support. Point the launcher at the
directory containing the built index.html, not the source directory.

```sh
python -m pip install -r eink-qemu/wasm/tls-relay/requirements.txt
python eink-qemu/wasm/tls-relay/local_web.py /path/to/unpacked/web
```

Open the printed loopback address, enable Wi-Fi and start the firmware.
The launcher supplies a fresh token and relay port to this page automatically.
The host list comes from RELAY_HOSTS in relay.env.example. Both listeners
bind only to 127.0.0.1. Use --port 8001 if port 8000 is occupied. Ctrl-C stops
both listeners. Reload the page after restarting. Browser storage is separate
from GitHub Pages and depends on the local port. Pages cannot use this private
launcher session. Firmware that checks server certificates needs a working
end-to-end transport even when the ordinary browser Wi-Fi switch is on.

## Linux VPS

Copy this directory to the server and run the commands below from that directory.
The following fresh-install example assumes a Debian-like system with Python
3.11+, Nginx and an existing HTTPS virtual host. The service, system account,
installation directory and environment file use the name `einkxt-emu-relay`.
Do not overwrite an existing environment file when upgrading; preserve the
existing token and allowlist. If migrating an earlier installation, stop the
old service before starting the new service on the same loopback port.

```sh
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin einkxt-emu-relay
sudo install -d -m 755 /opt/einkxt-emu-relay
sudo install -m 644 server.py requirements.txt /opt/einkxt-emu-relay/
sudo python3 -m venv /opt/einkxt-emu-relay/.venv
sudo /opt/einkxt-emu-relay/.venv/bin/pip install -r /opt/einkxt-emu-relay/requirements.txt
sudo install -m 600 relay.env.example /etc/einkxt-emu-relay.env
sudoedit /etc/einkxt-emu-relay.env
sudo install -m 644 einkxt-emu-relay.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now einkxt-emu-relay
sudo systemctl status einkxt-emu-relay
```

Generate a secret with `openssl rand -hex 32` and set RELAY_TOKEN in the
environment file before starting. Keep the token out of public Pages assets,
logs and repository files. Adjust RELAY_HOSTS to the actual destinations
and redirects you trust. No wildcard hosts or private IP addresses are accepted.
Keep port 8765 on loopback. Add the provided Nginx location to the HTTPS server
block, adapting the port if necessary, then run `sudo nginx -t` and
`sudo systemctl reload nginx`. Configure rate and bandwidth limits at the
reverse proxy for public deployments. The `enable --now` command starts the
service immediately and enables it after reboot; systemd restarts it five
seconds after a failure. Check `systemctl is-enabled einkxt-emu-relay`,
`systemctl is-active einkxt-emu-relay` and
`sudo journalctl -u einkxt-emu-relay -n 50 --no-pager` after deployment.
The Nginx path `/einkxt-ws/` is unchanged. For example, with your HTTPS host,
use `wss://<your-relay-host>/einkxt-ws/` in the browser settings.
The standalone relay does not provide the private launcher's stock resource
HTTP routes (see below).

## Browser

Open **Network settings** beside Wi-Fi. **Use an end-to-end TLS relay** and **Use built-in relay** start checked on the hosted web build. The managed route supports the Xteink allowlist. GitHub downloads require the [CrossPoint option](MANAGED.md#crosspoint-updates) on the managed gateway, browser Fetch or a suitable custom relay. For a custom relay, clear **Use built-in relay** and enter the `wss://` endpoint
and a 32–256 character printable ASCII access token (no spaces), then Start.
The settings are kept only in the open page; turn the checkbox off to return to
browser Fetch. Autofilled fields do not enable the relay. If an explicitly
enabled relay is invalid, Wi-Fi still starts with DNS, time and HTTP available.
HTTPS connections fail closed until the relay is corrected or disabled and
the emulation restarted.

Legacy URL fragment links are also accepted, such as
`#tlsRelay=wss%3A%2F%2Frelay.example.org%2Feinkxt-ws%2F&relayToken=YOUR_TOKEN`.
Replace the example domain and token. The page removes these two fragment parameters after initialization. The
original fragment can still be visible to browser history, extensions or page
scripts before initialization; prefer the fields and do not share token links. The relay requires SNI and the guest
must trust the destination certificate. It only handles HTTPS on port 443.
HTTP still uses browser Fetch and its CORS restrictions.

GitHub Pages serves static files. GitHub Actions runners are temporary and do
not provide a persistent publicly reachable WebSocket listener. The
`TLS relay tests` workflow runs offline TLS verification and relay tests.
It also checks the public origin certificates from the runner daily and
uploads a JSON report. It can be started manually from the Actions tab.
These probes do not serve TLS connections from Actions to browser guests.

## GitHub Codespaces

[Open a Codespace](https://codespaces.new/evoll/EInkXT-Emu) on main. Keep port
8765 **Private**. If reusing a Codespace created with an older environment,
rebuild its dev container first so the new virtual environment is created.
After container setup, run this in the Codespace terminal.

```sh
"$HOME/.venvs/einkxt-emu-relay/bin/python" eink-qemu/wasm/tls-relay/codespace_web.py
```

The launcher uses the signed-in GitHub CLI to download the newest successful
main web build from Actions. It needs permission to read Actions artifacts.
Open the **complete private link** printed in the terminal in a browser signed
in to GitHub. The page and the relay use the same forwarded port. A random
session token in the URL fragment is imported automatically, then removed.
Do not share this link. Turn on Wi-Fi. Test connection checks the relay and
outbound TCP connection, while the firmware validates the remote certificate.
Storage is separate from Pages. Ctrl-C ends the session. Stop the Codespace
to avoid further compute usage. GitHub billing and idle limits apply.

### Stock firmware downloads in the private session

Guest TLS uses the WebSocket on /relay. Some stock clients also issue a plain
HTTP request for the encrypted image. If the browser cannot read that response,
the same-origin private launcher can retrieve the image over HTTPS directly
from fw.cdn-xteink.com. This path accepts only X4 Classic and Pro encrypted
XOTA files up to 32 MiB. It requires the session token, rejects redirects,
and forwards no browser cookies or guest headers. This feature requires both
a matching web package and the private launcher. It is unavailable on Pages
alone and on the standalone WebSocket server.

The private launcher also handles browser transport failures for stock
application downloads under private.cdn-xteink.com/appstore/persist/listings/
and system fonts under public.cdn-xteink.com/fonts/. Only the observed file
formats and path patterns are accepted. A signed resource query is passed to
the launcher in a request header and sent only to its matching CDN over HTTPS.

### Separate relay for a Pages tab

1. Open a Codespace for this repository. Codespaces compute and storage may
   incur charges. The dev container installs the relay dependencies.
2. In its terminal run

   ```sh
   "$HOME/.venvs/einkxt-emu-relay/bin/python" eink-qemu/wasm/tls-relay/codespaces.py
   ```

3. In the Ports panel, set port 8765 to **Public** for this experiment.
   The relay authenticates requests and restricts destination hosts. Public
   visibility exposes the listener to the internet. Keep the token private.
4. In a second terminal run

   ```sh
   "$HOME/.venvs/einkxt-emu-relay/bin/python" eink-qemu/wasm/tls-relay/codespaces.py --url
   ```

   Open the printed URL in the browser. It contains the token in the fragment.
   Do not share it or paste it into logs. Set `EINKXT_EMULATOR_URL` if the
   emulator is hosted at a different HTTPS URL, and `RELAY_ORIGINS` to its
   origin before starting the relay.

The script stores the token in `~/.config/einkxt-emu-relay/token` with mode 0600.
After upgrading from an earlier launcher, generate a fresh link for the new token location.
Delete that file and restart the relay to rotate it. Stop the relay with Ctrl-C
and return the port to Private after testing. Codespaces can stop on idle and
has a maximum lifetime of 12 hours. Forwarding and WebSocket connectivity
depend on Codespaces policy and must be checked in the actual Codespace.
This is a temporary test environment. For continuous service use the VPS setup.

To test Licorice, open its system update screen and look for the response after
the TLS handshake. A successful relay connection still requires the guest to
trust the real origin certificate. The default browser transport remains
available when the URL has no relay parameters.

## Local checks

With the pinned dependency installed in a virtual environment, run
`python3 -m unittest discover -s . -p 'test_*.py' -v`. By default tests use loopback fixtures. The TLS stream test requires
OpenSSL and checks both trusted and untrusted certificates. Set
`EINKXT_LIVE_TLS=1` to also test the official public HTTPS origins through
the WebSocket relay (automatically enabled in the dedicated TLS relay tests workflow). These checks
validate the origin certificates and HTTP response without downloading firmware.
The WASM browser-network suite also launches `integration_fixture.py` using
Python with the pinned WebSocket dependency installed. Set
`EINKXT_RELAY_PYTHON` to the virtual environment Python if needed. That test
verifies the real lwIP stack, WebSocket flow control and a multi-megabyte
HTTPS download, including rejection of an untrusted certificate.

### Large OTA downloads

Current clients request flow-control negotiation (`flow:1`). A current
relay waits for acknowledgements from the browser as bytes are accepted by
the guest TCP stack, limiting outstanding WebSocket payload to 256 KiB.
The relay also has a 20-second origin connection budget and closes idle
connections after 120 seconds without actual relayed bytes or guest
acknowledgements; active streams have no fixed duration limit.
This avoids aborting multi-megabyte OTA downloads when the emulated reader
consumes data more slowly than the origin sends it. Existing clients and
servers remain protocol-compatible without this negotiation, but do not
have that protection. Update both the relay and browser for large downloads.
The default destination list includes `api.github.com` as well as GitHub
release asset hosts; add other exact public hostnames to `RELAY_HOSTS` if
the firmware needs them.
