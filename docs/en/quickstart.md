# Quickstart

**English** | [Deutsch](../de/quickstart.md) | [Français](../fr/quickstart.md)

This page gets Sensifai NGSI MCP running on your machine, connects a first broker and hooks it up to Claude Desktop. For a production install, see [Installation](installation.md).

## Choose a path

| Path | You need | Good for |
|---|---|---|
| **A. From source, with the web console** | Python 3.13 or 3.14, [uv](https://docs.astral.sh/uv/), Node.js 22+, Docker, an OIDC provider | Trying the full product locally, including local brokers |
| **B. Docker Compose** | Docker, an OIDC provider, brokers reachable over public HTTPS | A quick all-in-container trial |
| **C. STDIO for one developer** | Path A's database with brokers already registered | Claude Desktop or an IDE on your own machine, no token needed |

All three paths need PostgreSQL to store broker connections. The bundled Compose file provides one.

> **Brokers on your own machine.** The SSRF guard only allows public HTTPS brokers. Setting `ALLOW_LOCAL_HTTP_BROKERS=true` also allows plain HTTP to `localhost`, `127.0.0.1` and `[::1]`. Private network addresses, including Docker bridge networks, stay blocked. To use local brokers, run the server on the host (path A) and publish the broker ports on localhost.

## Before you start: an OIDC application

The web console signs users in with OpenID Connect. Remote MCP clients use OAuth 2.1 access tokens from the same provider. The server is built and tested with [Logto](https://logto.io), using Logto Cloud or self-hosted Logto. For local testing, set up the following in your Logto tenant:

1. A **Traditional Web** application with redirect URI `http://127.0.0.1:8000/api/v1/auth/callback` (path A) or `http://127.0.0.1:18000/api/v1/auth/callback` (path B), and post sign-out redirect URI `http://127.0.0.1:8000/` (or `:18000/`). Note its App ID and App secret.
2. An **API resource** whose indicator is the MCP URL, for example `http://127.0.0.1:8000/mcp`, with the permissions `ngsi:read`, `ngsi:write` and `sdm:read`.

[Installation → OIDC provider](installation.md#oidc-provider-setup-logto) explains each setting.

## Path A: from source, with the web console

```bash
git clone https://github.com/Sensifai-BV/ngsi-mcp-community.git
cd ngsi-mcp-community

# 1. PostgreSQL (published on 127.0.0.1:15432)
docker compose -f deploy/compose/docker-compose.yml up -d postgres

# 2. Optional: local FIWARE brokers (Orion-LD :11026, Scorpio :19090, Stellio :18083,
#    Orion v2 :11027, QuantumLeap :18668, IoT Agent JSON :14041)
docker compose -f scripts/preflight/compose.brokers.yml up -d

# 3. Python dependencies and database schema
uv sync
uv run alembic upgrade head      # alembic.ini already points at the Compose database

# 4. Build the web console
(cd web && npm ci && npm run build)
```

Create a file such as `local.env` (do not commit it):

```bash
APP_ENV=development
DATABASE_URL=postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge
WEB_DIST_DIR=web/dist
ALLOW_LOCAL_HTTP_BROKERS=true

PUBLIC_APP_URL=http://127.0.0.1:8000
MCP_PUBLIC_URL=http://127.0.0.1:8000/mcp

# Remote MCP clients (OAuth 2.1 resource server)
MCP_AUTH_MODE=oauth2
MCP_OAUTH_ISSUER=https://YOUR-TENANT.logto.app/oidc
MCP_JWKS_URL=https://YOUR-TENANT.logto.app/oidc/jwks
MCP_RESOURCE_AUDIENCE=http://127.0.0.1:8000/mcp

# Web console sign-in
LOGTO_ENDPOINT=https://YOUR-TENANT.logto.app
LOGTO_CLIENT_ID=your-app-id
LOGTO_CLIENT_SECRET=your-app-secret
SESSION_SECRET=replace-with-at-least-32-random-characters
```

Start the server:

```bash
set -a; source local.env; set +a
uv run contextbridge --transport http
```

Open <http://127.0.0.1:8000> and sign in. If your provider sends no role claim, the first user to sign in is recorded as owner of the default organization and gets the `admin` role. Every later new user without a role claim also gets `admin`, so restrict sign-up at the provider (see [Security](security.md#console-sign-in-oidc)).

### Connect your first broker

1. Go to **Connections → Add Broker**.
2. Enter a **broker ID** (letters, digits, `.`, `_`, `-`), a display name, the **vendor** (`orion-ld`, `scorpio`, `stellio` or `orion-v2`) and the **base URL**, for example `http://127.0.0.1:11026` for the local Orion-LD.
3. If the broker needs authentication, pick an auth mode and enter a **secret reference** such as `bearer-env://ORION_TOKEN`, never the token itself. The variable must be set in the server's environment. See [Security → Secret references](security.md#secret-references).
4. Leave the write switches off for now and save.
5. Open the connection and click **Test**. The server probes the broker and records its version and capability matrix.

The Community Edition allows up to 3 broker connections.

### Try it with an MCP client

Any remote MCP client can now connect to `http://127.0.0.1:8000/mcp` with an access token for the audience `http://127.0.0.1:8000/mcp` that includes the `ngsi:read` scope. See [Connecting AI clients](connecting-ai-clients.md). To try without an AI client, use the [MCP Inspector](https://github.com/modelcontextprotocol/inspector).

## Path B: Docker Compose

`deploy/compose/docker-compose.yml` builds the image (web console included) and starts three services: `postgres`, `migrate` (runs `alembic upgrade head` once) and `app`. The app is published on **port 18000**.

The Compose file sets only a few variables. Put the rest in `deploy/compose/docker-compose.override.yml`, which Docker Compose loads automatically when you run it from that directory:

```yaml
services:
  app:
    environment:
      PUBLIC_APP_URL: http://127.0.0.1:18000
      MCP_PUBLIC_URL: http://127.0.0.1:18000/mcp
      MCP_ALLOWED_HOSTS: 127.0.0.1:18000,localhost:18000
      MCP_ALLOWED_ORIGINS: http://127.0.0.1:18000,http://localhost:18000
      MCP_OAUTH_ISSUER: https://YOUR-TENANT.logto.app/oidc
      MCP_JWKS_URL: https://YOUR-TENANT.logto.app/oidc/jwks
      MCP_RESOURCE_AUDIENCE: http://127.0.0.1:18000/mcp
      LOGTO_ENDPOINT: https://YOUR-TENANT.logto.app
      LOGTO_CLIENT_ID: your-app-id
      LOGTO_CLIENT_SECRET: your-app-secret
      SESSION_SECRET: replace-with-at-least-32-random-characters
```

```bash
cd deploy/compose
docker compose up --build
```

Open <http://127.0.0.1:18000>, sign in and add a broker as described in path A. The broker must be reachable from the container over public HTTPS (see the note at the top of this page).

> `MCP_OAUTH_ISSUER` has no default and must be set, otherwise the app stops with a configuration error. The Compose defaults for `PUBLIC_APP_URL`, `MCP_PUBLIC_URL` and `MCP_RESOURCE_AUDIENCE` use port 8000, while Compose publishes the app on port 18000. That is why the override above sets them.

## Path C: STDIO for one developer (no token)

In STDIO mode the AI client starts the server as a subprocess and talks to it over stdin and stdout. Nothing listens on the network and no OAuth token is involved, which is why `MCP_AUTH_MODE=stdio_local` is refused when `APP_ENV=production`.

The STDIO process reads broker connections from PostgreSQL but has no web console of its own. Register brokers first, either through the console from path A using the same `DATABASE_URL`, or with the developer helper `scripts/run_local_fiware_mcp.py --serve`. That helper registers the three local NGSI-LD brokers from `scripts/preflight/compose.brokers.yml` and needs no OIDC provider.

The STDIO caller holds only the `ngsi:read` and `sdm:read` scopes, so it is a read-only session. Write tools fail with `INSUFFICIENT_SCOPE` while the installation requires the `ngsi:write` scope, which is the default.

### Connect Claude Desktop

Edit `claude_desktop_config.json` (Claude Desktop → Settings → Developer → Edit Config):

```json
{
  "mcpServers": {
    "sensifai-ngsi-mcp": {
      "command": "/absolute/path/to/ngsi-mcp-community/.venv/bin/contextbridge",
      "args": ["--transport", "stdio"],
      "env": {
        "APP_ENV": "development",
        "MCP_AUTH_MODE": "stdio_local",
        "DATABASE_URL": "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
        "ALLOW_LOCAL_HTTP_BROKERS": "true"
      }
    }
  }
}
```

Restart Claude Desktop, then ask, for example:

> List my FIWARE brokers and show me the capabilities of local-orion-ld.

> Find all WeatherObserved entities within 2 km of 13.405, 52.52.

The server writes its logs as JSON to stderr, so they never mix with the MCP protocol on stdout.

## Next steps

- [Turn on governed writes](features.md#governed-writes) and try the approval flow.
- [Connect ChatGPT, Gemini, VS Code or Cursor](connecting-ai-clients.md).
- [Harden the installation](security.md#hardening-checklist) before you expose it.
