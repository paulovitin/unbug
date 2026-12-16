# Unbug Server

Minimal, read-only Python HTTP server (`GET`/`HEAD` only, stdlib-only, Python 3.8+) that serves [`../skills/`](../skills) for [`unbug.tech`](https://unbug.tech).

## Run locally

```bash
python3 server.py --check       # validate skills in ../skills
python3 server.py --free-port   # pick a free loopback port (default 8787)
PORT=8787 python3 server.py     # run on 127.0.0.1:8787
```

## Docker Compose

```bash
cp .env.example .env            # set PUBLIC_URL, REQUIRE_PUBLIC_URL, PORT
docker compose up -d
./smoke.sh http://127.0.0.1:8787
```

Runs unprivileged (`65534:65534`) with a read-only root filesystem, dropped capabilities, `no-new-privileges`, loopback-only host port binding, and `../skills` mounted `:ro`.

## systemd (without Docker)

See [`deploy/unbug.service`](deploy/unbug.service) for a hardened unit (`DynamicUser=yes`, `ProtectSystem=strict`, dropped capabilities) expecting the repository in `/opt/unbug` and optional overrides in `/etc/unbug.env`.

## HTTPS edge checklist

- Route your HTTPS tunnel or reverse proxy to `http://127.0.0.1:<PORT>` (or `http://unbug-server:8787` on a shared Docker network).
- Enable **Always Use HTTPS**, **HSTS**, and edge rate limiting.
- Disable **Bot Fight Mode** / AI-bot blocking for this hostname so coding agents receive plain text instead of a `403` or challenge page.
- Set `PUBLIC_URL=https://your-domain.example` and `REQUIRE_PUBLIC_URL=1` in production so rendered links never fall back to request headers.

## Verify & monitor

```bash
python3 -m unittest discover -s tests -v
./smoke.sh https://unbug.tech
docker logs --since 24h unbug-server 2>&1 | python3 -I stats.py
```
