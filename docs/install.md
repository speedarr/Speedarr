# Installing Speedarr

[← Docs index](README.md)

## What you need

A media server: Plex, Emby, Jellyfin, or Silo. And at least one download client: qBittorrent, SABnzbd, NZBGet, Transmission, or Deluge.

## Docker

1. Download the `docker-compose.yml` file from this repository:

```yaml
services:
  speedarr:
    image: speedarr/speedarr:latest
    container_name: speedarr
    ports:
      - "9494:9494"
    volumes:
      - ./data:/data
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:9494/api/status/health')"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 30s
    # Set to your local DNS server/router IP to resolve local hostnames (.lan, .local, etc.)
    #dns:
    #  - 192.168.10.1
    restart: unless-stopped
```

2. Pull the latest image:

```bash
docker compose pull
```

3. Start the container:

```bash
docker compose up -d
```

Open **http://localhost:9494** — the setup wizard will walk you through connecting Plex and your download clients.

## Windows (Docker Desktop)

1. Download and install [Docker Desktop](https://www.docker.com/products/docker-desktop/), default settings are fine
2. Open Docker Desktop **Settings > General** and ensure **Start Docker Desktop when you sign in** is enabled, so Speedarr starts automatically on reboot
3. Open **PowerShell** and run the following commands:

```powershell
mkdir C:\Speedarr
cd C:\Speedarr
curl -o docker-compose.yml https://raw.githubusercontent.com/speedarr/Speedarr/main/docker-compose.yml
docker compose up -d
```

Open **http://localhost:9494** — the setup wizard will walk you through connecting Plex and your download clients.

> **Note**: `C:\Speedarr` is just a suggestion — you can use any folder you like.

## Unraid

1. Open the **Community Applications** (CA) plugin
2. Search for **Speedarr**
3. Click **Install** and apply the default template

The container will be available at **http://[UNRAID-IP]:9494**.

## The container

### Port

Speedarr always listens on port 9494 inside the container. To use a different port on your host, change the host side of the mapping in `docker-compose.yml`, e.g. `"8080:9494"`.

### PUID and PGID

PUID and PGID default to 99:100, which is Unraid's `nobody:users`, so on Unraid there's nothing to set. On any other Linux host it means the files in your data folder end up owned by a user that isn't you. If you'd rather they belonged to your own account, find your ids with `id -u` and `id -g` and add them to the service in `docker-compose.yml`:

```yaml
services:
  speedarr:
    environment:
      - PUID=1000
      - PGID=1000
```

The entrypoint script remaps the container's `speedarr` user to match and takes ownership of `/data` on every start. Docker Desktop on Windows and macOS handles file ownership itself, so leave both unset there.

### Local hostnames

> **Tip**: If your services use `.lan` or `.local` hostnames, add `dns: [192.168.1.1]` (your router IP) to the service in `docker-compose.yml`.

The shipped compose file has this commented out already, ready to uncomment and point at your own router or local DNS server:

```yaml
# Set to your local DNS server/router IP to resolve local hostnames (.lan, .local, etc.)
#dns:
#  - 192.168.10.1
```

### Environment variables

All of these are optional — Speedarr runs fine with none of them set. Set them under `environment:` on the service in `docker-compose.yml`, the same way as [PUID and PGID](#puid-and-pgid). A `.env` file next to the compose file isn't passed into the container: the shipped compose file has no `env_file:`, so Compose only uses `.env` to fill in `${...}` placeholders.

```yaml
services:
  speedarr:
    environment:
      - FORWARDED_ALLOW_IPS=172.18.0.0/16
```

| Variable | What it does | Default |
|---|---|---|
| `AUTH__SECRET_KEY` | JWT signing key for authentication | Auto-generated and saved to `/data/.jwt_secret` if unset |
| `CONFIG_ENCRYPTION_KEY` | Fernet key used to encrypt stored secrets (passwords, tokens, API keys, webhook URLs) at rest | Auto-generated and saved to `/data/.encryption_key` if unset |
| `DEBUG` | `true` forces Debug-level logging regardless of the Log Level setting, and turns on SQL query logging | `false` |
| `FORWARDED_ALLOW_IPS` | Comma-separated addresses or CIDR ranges (such as `172.18.0.0/16`) of reverse proxies whose `X-Forwarded-For` header Speedarr trusts, so the login rate limit sees the real client instead of the proxy. Set it to your proxy's address or its Docker network; `*` trusts every peer, which is only safe when the proxy is the only thing that can reach the port. Left unset behind a proxy, every login arrives from the proxy's address and all of them share one rate-limit bucket; Docker Desktop installs see a single peer address for every client in the same way. | `127.0.0.1` |

The generated keys live in your data folder alongside the database, so make sure they're covered by whatever you use for [backups](operations.md#backups).

## Updating

To update Speedarr, navigate to the folder containing your `docker-compose.yml` and run:

```bash
docker compose pull
docker compose up -d
```

This pulls the latest image and recreates the container. Your data and settings are preserved.

## First run

Open Speedarr in your browser. The first screen asks you to create an admin account — a username and password. Once that's done, the setup wizard starts.

### The wizard

The wizard has seven steps:

1. **Welcome** — an intro screen, nothing to fill in.
2. **Media Servers** (required) — add one or more media servers. Each needs a Server URL and either an X-Plex-Token (Plex) or an API Key (Emby, Jellyfin, or Silo). Test Connection checks each one. Each card has a Display Name, prefilled with the server type and numbered for a second one of the same type (Plex, Plex 2). LAN stream handling isn't set here — that's Settings-only.
3. **Download Client** (required) — add at least one download client. Each needs a Server URL and the auth that client type wants: Username + Password for qBittorrent, NZBGet, and Transmission; an API Key for SABnzbd; a Password only for Deluge. Each card shows that client's own speed units next to Speedarr's Mbps, and has a Display Name too, prefilled with the client type and numbered for a second one of the same type (qBittorrent, qBittorrent 2).
4. **Bandwidth** (required) — enter your total download and upload limits, in Mbps, 10–20% under your real line speed. If you added two or more clients, you'll also set how to split bandwidth between them. Protocol overhead and the download reserve percentage aren't set here — Settings-only.
5. **SNMP** (optional) — skip it if you don't use it.
6. **Notifications** (optional) — skip it if you don't want alerts yet.
7. **Summary** — review what you entered, then click Complete Setup.

If you refresh the page partway through, your progress is saved and the wizard picks up where you left off.

## Finding your token or API key

**Plex**

1. Open any media item in the Plex web app
2. Click **Get Info** → **View XML**
3. Copy the `X-Plex-Token` value from the URL

Plex also has a support article on this: [How to find your X-Plex-Token](https://support.plex.tv/articles/204059436-finding-an-authentication-token-x-plex-token/).

**Emby and Jellyfin**

Dashboard → Advanced → API Keys.

**Silo**

Use the native Silo base URL as seen from Speedarr (for example `http://192.168.1.100:8090` with the default published Docker port), not Silo's Jellyfin-compatible endpoint. Create an API key on a Silo administrator account with the read-only [`admin:monitor:read` scope](https://github.com/Silo-Server/silo-server/blob/main/docs/api-keys-api.md#monitoring-and-session-control-scopes). Speedarr uses the native v2 sessions endpoint for both Test Connection and playback polling.

**SABnzbd**

Config → General → Security → API Key.

## After setup

Once setup's done, everything else lives on the Settings page:

- Whether LAN streams count toward bandwidth, and which networks count as LAN — [Settings → Services](settings.md#services)
- Protocol overhead and the download reserve percentage — [Settings → Bandwidth](settings.md#bandwidth)
- How long bandwidth is held after a stream ends — [Settings → Holding Times](settings.md#holding-times)
- Shutdown speeds, for when Speedarr's own process stops — [Settings → Failsafe](settings.md#failsafe)
- How long history is kept before cleanup — [Settings → History](settings.md#history)
- API keys, for Home Assistant, Unraid, and other automation — [Settings → Integrations](settings.md#integrations)
- Requiring login to view the dashboard — [Settings → General](settings.md#general)
