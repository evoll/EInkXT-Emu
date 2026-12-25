# Optional TLS relay deployment

This directory contains the relay, dependency pin, systemd service, environment
example and an Nginx location. The relay forwards TLS bytes to explicitly
allowlisted public hosts on port 443. It does not decrypt guest traffic.
The browser's default Fetch transport remains available without the relay.

## Linux VPS

Copy this directory to the server. The following example assumes a Debian-like
system with Python 3.11+, Nginx and an existing HTTPS virtual host.

```sh
sudo useradd --system --no-create-home --shell /usr/sbin/nologin einkxt-relay
sudo install -d -m 755 /opt/einkxt-relay
sudo install -m 644 server.py requirements.txt /opt/einkxt-relay/
sudo python3 -m venv /opt/einkxt-relay/.venv
sudo /opt/einkxt-relay/.venv/bin/pip install -r /opt/einkxt-relay/requirements.txt
sudo install -m 600 relay.env.example /etc/einkxt-relay.env
sudoedit /etc/einkxt-relay.env
sudo install -m 644 einkxt-relay.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now einkxt-relay
sudo systemctl status einkxt-relay
```

Generate a secret with `openssl rand -hex 32` and set RELAY_TOKEN in the
environment file before starting. Adjust RELAY_HOSTS to the actual destinations
and redirects you trust. No wildcard hosts or private IP addresses are accepted.
Keep port 8765 on loopback. Add the provided Nginx location to the HTTPS server
block, adapting the port if necessary, then run `sudo nginx -t` and
`sudo systemctl reload nginx`. Configure rate and bandwidth limits at the
reverse proxy for public deployments.

## Browser

Open the emulator with a URL fragment such as
`#tlsRelay=wss%3A%2F%2Frelay.example.org%2Feinkxt-ws%2F&relayToken=YOUR_TOKEN`.
Replace the example domain and token. The fragment is visible to page scripts
and browser history. Do not share it. The relay requires SNI and the guest
must trust the destination certificate. It only handles HTTPS on port 443.
HTTP still uses browser Fetch and its CORS restrictions.

GitHub Pages serves static files. GitHub Actions runners are temporary and do
not provide a persistent publicly reachable WebSocket listener. A VPS or
another independently hosted service is required for this relay.

## Local checks

With the pinned dependency installed in a virtual environment, run
`python3 test_server.py`. Tests use loopback fixtures and do not contact
firmware servers.
