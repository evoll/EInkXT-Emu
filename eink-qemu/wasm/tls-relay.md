# Optional browser TLS relay

See [tls-relay/README.md](tls-relay/README.md) for deployment files and browser
configuration. Without a relay, browser Fetch requires CORS permission and
firmware must accept the emulator's local TLS certificate. Firmware such as
some CrossPoint builds can use this mode; certificate-verifying firmware may
reject the local certificate before sending an HTTP request.

GitHub Pages cannot host the relay process. GitHub Actions provides temporary
runners, so a persistent relay needs a separately hosted service.
