# Ship deployment (Docker + Caddy, LAN HTTPS)

```bash
cd deploy
cp .env.example .env        # vessel IMO, station token, PELORUS_HOSTS
docker compose up -d --build
```

Only Caddy's 443 is published. `backend` (ship server) and `frontend` (bridge UI)
sit on an internal network with no route out. Caddy issues the certificate from its
own CA (`tls internal`); the CA and the ship database live in named volumes, so
rebuilding the containers keeps the same root certificate.

Root CA to the host:

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./pelorus-root-ca.crt
```

Windows clients (as administrator):

```bat
certutil -addstore -f Root pelorus-root-ca.crt
```

`PELORUS_NMEA` needs the backend on the LAN: add `lan` to the backend's networks
(and `ports: ["10110:10110/udp"]` for a UDP feed) when a feed is configured.
