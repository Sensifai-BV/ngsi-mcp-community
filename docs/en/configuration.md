# Configuration

**English** | [Deutsch](../de/configuration.md) | [Français](../fr/configuration.md)

All configuration comes from environment variables. Names are case-sensitive. The server does **not** read a `.env` file by itself: export the variables, pass them with `docker run -e` / `--env-file`, put them in a Compose `environment:` block or a Kubernetes Secret. `.env.example` in the repository is a template.

Settings are validated at startup. Invalid values stop the server with exit code 2 and a `Configuration error: …` message.

Runtime permissions (reads, temporal queries, writes, deletes, subscription writes, approval requirement) are **not** environment variables. Administrators manage them in the web console; see [Features → Governed writes](features.md#governed-writes).

## Application and network

| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `production` | `development`, `test` or `production`. `production` forbids `MCP_AUTH_MODE=stdio_local`. |
| `PUBLIC_APP_URL` | `http://127.0.0.1:8000` | Public base URL of the web console. Used to build the OIDC redirect URI (`/api/v1/auth/callback`) and the post-logout URL. Cookies are marked `Secure` when it starts with `https://`. |
| `MCP_PUBLIC_URL` | `http://127.0.0.1:8000/mcp` | Public URL of the MCP endpoint. Published as the `resource` in the OAuth protected-resource metadata. |
| `PORT` | `8000` | HTTP listening port (1–65535). |
| `BIND_HOST` | `0.0.0.0` | Listening address in HTTP mode. |
| `MCP_ALLOWED_HOSTS` | `127.0.0.1:8000,localhost:8000` | `Host` header values accepted on `/mcp` (DNS-rebinding protection). Comma-separated or JSON list. Alias: `ALLOWED_HOSTS`. |
| `MCP_ALLOWED_ORIGINS` | `http://127.0.0.1:8000,http://localhost:8000` | Browser origins accepted on `/mcp` and for state-changing console requests (same-origin check). Comma-separated or JSON list. Alias: `ALLOWED_ORIGINS`. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`. |
| `WEB_DIST_DIR` | *(empty)* | Directory containing the built web console (`web/dist`). If empty, the console is not served. The container image sets `/app/web/dist`. |
| `DEFAULT_INSTALLATION_ID` | `default` | ID of the default workspace, used when a token carries no `installation_id`/`workspace_id` claim and for `/webhooks/brokers/{broker_id}`. Created at startup if missing. |

## Brokers and webhooks

| Variable | Default | Description |
|---|---|---|
| `ALLOW_LOCAL_HTTP_BROKERS` | `false` | Also allows plain `http://` and the hosts `localhost`, `127.0.0.1` and `::1` for brokers, IoT Agents and QuantumLeap. Private and internal addresses stay blocked. Development only. |
| `BROKER_WEBHOOK_SECRET` | *(empty)* | Shared secret that brokers present on `/webhooks/...`. Used when a broker has no `webhook_secret_ref` of its own. If neither is set, push notifications for that broker are rejected with `503 WEBHOOK_NOT_CONFIGURED`. |
| `SECRET_REF_REQUIRED_PREFIX` | *(empty)* | If set (for example `CB_BROKER_`), every secret reference must name an environment variable that starts with this prefix. Read when a reference is validated or resolved. |

## Database

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | *(empty)* | SQLAlchemy URL, for example `postgresql+asyncpg://user:pass@host:5432/contextbridge`. If empty, an in-memory store is used: nothing persists across restarts (tests and STDIO experiments only). |
| `DATABASE_POOL_SIZE` | `5` | Connection pool size (1–50). Alias: `DB_POOL_SIZE`. |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` | `10` | Accepted and validated (1–60). Not applied to connections in the current version. |

## Web console sign-in (OIDC)

| Variable | Default | Description |
|---|---|---|
| `LOGTO_ENDPOINT` | *(empty)* | Base URL of the Logto tenant, **without** `/oidc` (for example `https://auth.example.eu`). Discovery is read from `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`. |
| `LOGTO_CLIENT_ID` | *(empty)* | Client ID of the Traditional Web application. |
| `LOGTO_CLIENT_SECRET` | *(empty)* | Client secret. Kept server-side only. |
| `LOGTO_SCOPES` | `openid profile email` | Scopes requested at sign-in. Add `roles` to receive role names from Logto. |
| `SESSION_SECRET` | *(random per process)* | Key used to sign the `cb_session` cookie. At least 32 characters. Set it in production and keep it identical on every replica. |

`LOGTO_ENDPOINT`, `LOGTO_CLIENT_ID` and `LOGTO_CLIENT_SECRET` must be set together. If none are set, `/api/v1/auth/login` answers `503 OIDC_NOT_CONFIGURED`.

## MCP authentication (OAuth 2.1 resource server)

| Variable | Default | Description |
|---|---|---|
| `MCP_AUTH_MODE` | `oauth2` | `oauth2`: `/mcp` requires a valid bearer token. `stdio_local`: no token, the caller is a local read-only operator. Required for `--transport stdio`, forbidden with `APP_ENV=production`. |
| `MCP_OAUTH_ISSUER` | *(empty)* | Expected `iss` of access tokens, and the authorization server advertised in the protected-resource metadata. Required with `oauth2`. |
| `MCP_RESOURCE_AUDIENCE` | *(empty)* | Expected `aud` (RFC 8707 resource indicator), normally equal to `MCP_PUBLIC_URL`. Required with `oauth2`. |
| `MCP_JWKS_URL` | `{MCP_OAUTH_ISSUER}/.well-known/jwks.json` | JWKS used to verify token signatures. For Logto use `{LOGTO_ENDPOINT}/oidc/jwks`. |
| `MCP_REQUIRED_SCOPES` | `ngsi:read` | Space-separated scopes every MCP request must carry. Individual tools add their own requirement (`ngsi:write` for writes, `sdm:read` for `validate_sdm_entity`). |

## Observability and audit

| Variable | Default | Description |
|---|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | *(empty)* | Base URL of an OTLP/HTTP collector, for example `http://otel-collector:4318`. Traces go to `/v1/traces` and metrics to `/v1/metrics` (OTLP JSON). Empty turns export off. |
| `OTEL_SERVICE_NAME` | `sensifai-ngsi-mcp` | `service.name` resource attribute. |
| `AUDIT_RETENTION_DAYS` | `90` | Accepted and validated (1–3650). Not applied in the current version: the retention period is recorded per organization (30 days in the Community Edition). See [Operations → Audit retention](operations.md#audit-retention). |

## Command line

```text
contextbridge [--transport {http,stdio}]
```

| Option | Default | Description |
|---|---|---|
| `--transport http` | yes | Starts the FastAPI/Uvicorn server: MCP Streamable HTTP on `/mcp`, REST API, web console, webhooks, health and metrics. |
| `--transport stdio` | | Runs the MCP server over stdin/stdout for a local client. Requires `MCP_AUTH_MODE=stdio_local`. |

## Example: `.env` for production

```bash
APP_ENV=production
LOG_LEVEL=INFO
PORT=8000
WEB_DIST_DIR=/app/web/dist
PUBLIC_APP_URL=https://mcp.example.eu
MCP_PUBLIC_URL=https://mcp.example.eu/mcp
MCP_ALLOWED_HOSTS=mcp.example.eu
MCP_ALLOWED_ORIGINS=https://mcp.example.eu
ALLOW_LOCAL_HTTP_BROKERS=false

DATABASE_URL=postgresql+asyncpg://contextbridge:REPLACE@postgres:5432/contextbridge
DATABASE_POOL_SIZE=10

MCP_AUTH_MODE=oauth2
MCP_OAUTH_ISSUER=https://auth.example.eu/oidc
MCP_RESOURCE_AUDIENCE=https://mcp.example.eu/mcp
MCP_JWKS_URL=https://auth.example.eu/oidc/jwks
MCP_REQUIRED_SCOPES=ngsi:read
DEFAULT_INSTALLATION_ID=default

LOGTO_ENDPOINT=https://auth.example.eu
LOGTO_CLIENT_ID=REPLACE
LOGTO_CLIENT_SECRET=REPLACE
LOGTO_SCOPES=openid profile email
SESSION_SECRET=REPLACE_WITH_AT_LEAST_32_RANDOM_CHARACTERS

BROKER_WEBHOOK_SECRET=REPLACE
SECRET_REF_REQUIRED_PREFIX=CB_BROKER_
CB_BROKER_ORION_TOKEN=...     # referenced from the console as bearer-env://CB_BROKER_ORION_TOKEN

OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318
OTEL_SERVICE_NAME=sensifai-ngsi-mcp
```
