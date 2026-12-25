# Optional browser TLS relay

Browsers cannot open arbitrary TCP sockets. By default the web emulator uses
its local TLS endpoint and browser Fetch. Guest firmware that verifies the
server certificate may reject the local certificate. CORS can also block Fetch.
A configured TLS relay forwards encrypted bytes unchanged, so the guest validates
the destination's real certificate. This requires a separately operated server.
HTTP traffic still uses Fetch and its browser restrictions.

## Server

Run `tls-relay.py` with Python 3.11+ and `websockets==16.0` behind a
TLS-terminating reverse proxy that supports WebSocket upgrades. The server
listens on 127.0.0.1:8765 by default. Configure environment variables before
starting it.

- `RELAY_TOKEN` is a randomly generated secret of at least 32 characters.
- `RELAY_HOSTS` is a comma-separated list of exact destination DNS hostnames,
  for example `api-prod.xteink.cc,overseas-cdn-file.xteink.com`. Include
  any required redirect destinations. Only public addresses on port 443 are
  accepted.
- `RELAY_ORIGINS` is a comma-separated list of allowed page origins, for
  example `https://evoll.github.io`.
- `RELAY_PORT` optionally changes the local listening port.

Use an appropriate reverse-proxy connection and bandwidth limit. Keep the token
private. The relay operator can see destination hostnames and traffic sizes.
The relay does not decrypt guest TLS. The exact host allowlist is intentional.

## Browser

Open the emulator with a URL fragment containing `tlsRelay` and `relayToken`.
URL-encode their values. For example, append
`#tlsRelay=wss%3A%2F%2Frelay.example.org%2Fws&relayToken=YOUR_TOKEN`.
The fragment is not sent to the Pages server, but page scripts and browser
history can access it. Do not share the URL. Without configuration the existing
Fetch transport remains active. A relay must be deployed and reachable before
this mode can work. Firmware must send TLS SNI and trust the destination.

Run the relay tests with `python3 test-tls-relay.py` from this directory.
