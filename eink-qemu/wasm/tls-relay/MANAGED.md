# Optional managed relay

Use a **separate edge host** if the upstream address must stay private. A browser always sees the public WebSocket URL. DNS for the edge must not point at the private relay. Do not put an upstream URL, a reusable token or an environment file in Pages, the repository or a client build.

1. On the edge host install the pinned requirements in a Python virtual environment. Run `managed_gateway.py` as an unprivileged service. Supply `MANAGED_UPSTREAM` (the existing private wss URL including path) and `MANAGED_TOKEN` from a protected service environment file. Set `MANAGED_ORIGIN` to the exact HTTPS origin of the app, default `https://evoll.github.io`. Permit that origin and the required Xteink destinations on the upstream. Use a dedicated upstream token and restrict upstream access to trusted sources where possible.
2. Forward only the exact path `/managed/` over HTTPS to the edge service at `127.0.0.1:8766`, preserving the path, Origin and WebSocket upgrade. Require rate limits and connection limits at the edge. For private access require an authenticated edge session too. Origin filtering and the random browser identifier are **not authentication**. A public deployment allows anyone to consume bandwidth to the fixed list of Xteink hosts. The adapter caps simultaneous upstream connections at 12 per process. GitHub forwarding requires the separate opt-in below. Other destinations require a suitable custom relay or ordinary browser mode.
3. In the deployed page head supply a meta element with name `einkxt-gateway` and content equal to the **public edge** WSS URL ending in `/managed/`. Do this only after provisioning the edge. With a valid gateway, the network menu enables the relay and selects Built-in by default. Clear the relay checkbox before Start to use browser Fetch. Imported custom links and the private local launcher retain precedence. Without an edge the page offers custom settings.
4. Use **Network settings → Test connection to Xteink**, then test an actual update. The probe checks the transport only. The firmware verifies the server certificate. Avoid debug frame logging and rotate any private credentials previously published.

Run `python -m unittest discover -s eink-qemu/wasm/tls-relay` from the repository root. The adapter tests use loopback sockets and a simulated upstream.

## CrossPoint updates

Set `MANAGED_GITHUB=1` in the adapter environment to enable the GitHub release API, redirects and asset downloads. The private service must also include the following exact destinations in `RELAY_HOSTS` alongside the Xteink entries, as in `relay.env.example`.

```text
api.github.com,github.com,release-assets.githubusercontent.com,objects.githubusercontent.com,raw.githubusercontent.com
```

With the local systemd layout, install the new `managed_gateway.py`, edit `/etc/einkxt-emu-relay.env`, then restart `einkxt-emu-managed.service`. Restart the private service first only if its allowlist changed. Removing the flag and restarting the adapter restores Xteink-only access.

The adapter cannot limit encrypted traffic by repository or URL path. Public clients can consume outbound traffic and shared GitHub API quotas. Apply edge limits before enabling this option. Passing the Xteink connection test does not verify GitHub access. If the firmware cannot handle GitHub redirects, disable the relay before starting CrossPoint to use the browser download path.

## Existing VPS behind a tunnel

The web build selects `wss://relay.awg-home.ru/managed/` when the user enables the built-in service. Route that exact path to the adapter below. DNS alone does not connect this path to the adapter. Keep the token-authenticated custom relay on its original path.

A managed tunnel can provide the separate public edge while the adapter runs on the VPS alongside the original relay. Keep both services bound to loopback. Do not publish a DNS-only record pointing at the VPS. The one public hostname for the tunnel is visible to the client.

If an older `einkxt-managed.service` is running, stop and disable it before starting the renamed adapter so only one listener binds port 8766. Keep the private relay running. The unit below expects `einkxt-emu-relay.service` and `/opt/einkxt-emu-relay` as in the README. For a legacy installation using `einkxt-relay.service`, adjust the dependency, service account, environment file and paths to the actual private service before installing the adapter.

For the systemd layout in the README, first verify that the existing relay is working and its environment file is root-only. The local adapter reads RELAY_TOKEN and RELAY_PORT from that same file. It cannot forward that token to a configurable host. Leave MANAGED_UPSTREAM and MANAGED_TOKEN unset. Use a single MANAGED_ORIGIN matching an allowed RELAY_ORIGINS entry if the default Pages origin is unsuitable.

```sh
sudo install -m 644 managed_gateway.py /opt/einkxt-emu-relay/
sudo install -m 644 einkxt-emu-managed.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now einkxt-emu-managed.service
sudo systemctl status einkxt-emu-managed.service
```

For Cloudflare Tunnel configure a published application route for the chosen hostname with HTTP service `http://127.0.0.1:8766`. Preserve the path `/managed/`. Apply WebSocket upgrade rate limits at the edge before exposing it. Keep the existing private service separate. Test the public route from the allowed site before advertising availability. To remove the adapter, remove the public route and run `sudo systemctl disable --now einkxt-emu-managed.service`. The original relay remains available.

## Existing HTTPS host with Nginx

The Pages build uses `wss://relay.awg-home.ru/managed/`. Pointing a DNS record directly at a VPS exposes its IP. Use the tunnel option above if the origin must be private. A direct deployment requires a valid TLS certificate for the public hostname. The permanent token stays in the server environment. A public adapter still needs abuse controls.

1. Install the local adapter with the systemd instructions above. Leave the existing private listener and its token in place. The private service must allow the Pages origin and Xteink hosts.
2. Copy `nginx-managed-limits.conf` and `nginx-managed-location.conf` to `/etc/nginx/snippets/`. Include the limits file once in the Nginx `http` block. Include the location file inside the matching HTTPS `server` block. Keep the existing private location. The public path must preserve the trailing slash and reach port 8766. The private path uses port 8765 and requires a user-provided token.
3. Validate with `sudo nginx -t && sudo systemctl reload nginx`. The example limits each client IP to six concurrent connections and two upgrades per second with a burst allowance of twelve. Behind an edge proxy configure trusted client IP handling first or enforce limits at the edge.
4. To roll back, remove both includes, validate and reload Nginx, then stop the adapter. The original private relay can still be selected using Custom in Network settings.

The opt-in integration check runs a temporary Nginx instance and both WebSocket services on loopback with a test certificate and a fake destination. Run `EINKXT_TEST_NGINX=1 python -m unittest test_nginx_managed` from this directory on Linux with Nginx, OpenSSL and the pinned Python dependencies installed. No public host is contacted.
