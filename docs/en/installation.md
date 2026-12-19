# Installation

**English** | [Deutsch](../de/installation.md) | [Français](../fr/installation.md)

This page covers a production installation. For a local trial, see the [Quickstart](quickstart.md).

## Requirements

| Component | Requirement |
|---|---|
| Runtime | The container image built from `Dockerfile` (Python 3.14, non-root user), or Python 3.13/3.14 with `uv` |
| Database | PostgreSQL (the Compose file uses PostgreSQL 17) with the `asyncpg` driver |
| Identity | An OIDC / OAuth 2.1 provider. The server is built and tested with Logto (see [OIDC provider setup](#oidc-provider-setup-logto)) |
| Network | A public HTTPS hostname behind a TLS-terminating reverse proxy or ingress |
| Brokers | NGSI-LD or NGSI-v2 brokers and IoT Agents reachable over HTTPS on public addresses |

## Get the image

Release tags (`v*`) publish an image to `ghcr.io/sensifai-bv/ngsi-mcp-community` (tags: version, `major.minor`, `latest`). You can also build it yourself:

```bash
docker build -t registry.example.eu/ngsi-mcp-community:0.1.0 .
docker push registry.example.eu/ngsi-mcp-community:0.1.0
```

The build has two stages. It first builds the web console (`npm ci`, `npm run check:i18n`, `npm run build`), then installs the Python package with `uv sync --frozen --no-dev`. The image runs as the unprivileged user `contextbridge` and exposes port 8000. Its entrypoint is `contextbridge` with the default argument `--transport http`, and its health check calls `/healthz`.

## Production settings

Set at least the following (see [Configuration](configuration.md) for the full list):

```bash
APP_ENV=production
PUBLIC_APP_URL=https://mcp.example.eu
MCP_PUBLIC_URL=https://mcp.example.eu/mcp
MCP_ALLOWED_HOSTS=mcp.example.eu
MCP_ALLOWED_ORIGINS=https://mcp.example.eu
DATABASE_URL=postgresql+asyncpg://contextbridge:STRONG_PASSWORD@db.internal:5432/contextbridge

MCP_AUTH_MODE=oauth2
MCP_OAUTH_ISSUER=https://auth.example.eu/oidc
MCP_RESOURCE_AUDIENCE=https://mcp.example.eu/mcp
MCP_JWKS_URL=https://auth.example.eu/oidc/jwks
MCP_REQUIRED_SCOPES=ngsi:read

LOGTO_ENDPOINT=https://auth.example.eu
LOGTO_CLIENT_ID=...
LOGTO_CLIENT_SECRET=...
SESSION_SECRET=...            # at least 32 characters, identical on every replica
BROKER_WEBHOOK_SECRET=...     # optional fallback for broker push notifications
```

The server checks its configuration at startup and exits with code 2 and a `Configuration error` message when something is invalid. For example: `MCP_AUTH_MODE=oauth2` without issuer or audience, only some of the `LOGTO_*` values set, `SESSION_SECRET` shorter than 32 characters, or `stdio_local` combined with `APP_ENV=production`.

Always set `SESSION_SECRET`. Without it, each process generates a random secret at startup, so console sessions do not survive a restart and do not work across replicas.

## Database and migrations

The schema is managed with Alembic (`migrations/`). The server does **not** migrate on startup, so run the migrations before the first start and before starting each new version:

```bash
# From a source checkout
DATABASE_URL=postgresql+asyncpg://... uv run alembic upgrade head

# With the container image
docker run --rm -e DATABASE_URL=postgresql+asyncpg://... \
  --entrypoint /app/.venv/bin/alembic registry.example.eu/ngsi-mcp-community:0.1.0 upgrade head
```

`migrations/env.py` takes the database URL from `DATABASE_URL` and falls back to `sqlalchemy.url` in `alembic.ini`, which points at the local development database.

At startup the server creates the default workspace (`DEFAULT_INSTALLATION_ID`) if it does not exist yet. If `DATABASE_URL` is not set, everything is kept in memory and lost on restart. That is only suitable for tests.

## Docker Compose

`deploy/compose/docker-compose.yml` defines `postgres`, `migrate` and `app`. Adapt it for production as follows:

- Set `POSTGRES_PASSWORD` and every variable listed under [Production settings](#production-settings). Add them to the `app` service (for example in an override file). The Compose file passes only a few variables by itself, and its defaults are for development.
- Remove the published PostgreSQL port (`15432:5432`) unless you need it.
- Put a reverse proxy in front of the `app` port (see [Reverse proxy and TLS](#reverse-proxy-and-tls)).
- Back up the `pg_data` volume (see [Operations](operations.md#backups)).

## Kubernetes with Helm

The chart is in `deploy/helm/contextbridge-mcp`. It contains a Deployment, a Service, an optional Ingress, an optional PodDisruptionBudget and a NetworkPolicy.

1. Create a Secret holding the sensitive settings. The chart loads it with `envFrom` (value `existingSecretName`, default `contextbridge-mcp-secrets`):

   ```bash
   kubectl create secret generic contextbridge-mcp-secrets \
     --from-literal=DATABASE_URL='postgresql+asyncpg://...' \
     --from-literal=PUBLIC_APP_URL='https://mcp.example.eu' \
     --from-literal=MCP_PUBLIC_URL='https://mcp.example.eu/mcp' \
     --from-literal=MCP_ALLOWED_HOSTS='mcp.example.eu' \
     --from-literal=MCP_ALLOWED_ORIGINS='https://mcp.example.eu' \
     --from-literal=MCP_OAUTH_ISSUER='https://auth.example.eu/oidc' \
     --from-literal=MCP_RESOURCE_AUDIENCE='https://mcp.example.eu/mcp' \
     --from-literal=MCP_JWKS_URL='https://auth.example.eu/oidc/jwks' \
     --from-literal=LOGTO_ENDPOINT='https://auth.example.eu' \
     --from-literal=LOGTO_CLIENT_ID='...' \
     --from-literal=LOGTO_CLIENT_SECRET='...' \
     --from-literal=SESSION_SECRET='...'
   ```

2. Run the database migrations, for example with a one-off Job that uses the same image and Secret:

   ```yaml
   apiVersion: batch/v1
   kind: Job
   metadata:
     name: contextbridge-mcp-migrate-0-1-0
   spec:
     backoffLimit: 1
     template:
       spec:
         restartPolicy: Never
         containers:
           - name: migrate
             image: registry.example.eu/ngsi-mcp-community:0.1.0
             command: ["/app/.venv/bin/alembic", "upgrade", "head"]
             envFrom:
               - secretRef:
                   name: contextbridge-mcp-secrets
   ```

3. Install the chart:

   ```bash
   helm upgrade --install ngsi-mcp deploy/helm/contextbridge-mcp \
     --set image.repository=ghcr.io/sensifai-bv/ngsi-mcp-community \
     --set image.tag=0.1.0 \
     --set ingress.enabled=true \
     --set ingress.hosts[0].host=mcp.example.eu \
     --set ingress.hosts[0].paths[0].path=/ \
     --set ingress.hosts[0].paths[0].pathType=Prefix
   ```

Points to know about the chart:

- Always set `image.repository` and `image.tag` (for example `ghcr.io/sensifai-bv/ngsi-mcp-community` and a released version). Do not rely on the chart's default image.
- `env` in `values.yaml` sets non-secret variables (`APP_ENV`, `LOG_LEVEL`, `MCP_AUTH_MODE`, `MCP_REQUIRED_SCOPES`, `ALLOW_LOCAL_HTTP_BROKERS`).
- The container runs as non-root with a read-only root filesystem, all capabilities dropped and the `RuntimeDefault` seccomp profile. `/tmp` is an `emptyDir`.
- The liveness probe is `/healthz` and the readiness probe is `/readyz`.
- The NetworkPolicy allows ingress on port 8000 (restrict the sources with `networkPolicy.ingressFrom`) and egress to TCP ports 5432, 443 and 4318 plus DNS. Add broker, IoT Agent or QuantumLeap ports that are not 443 to `networkPolicy.extraEgressPorts`.
- **Running more than one replica:** MCP Streamable HTTP sessions are held in the memory of the pod that created them. With `replicaCount > 1`, configure session affinity at the ingress (sticky sessions) so a client keeps talking to the same pod. Console sessions, approvals and broker events are stored in PostgreSQL and work on every pod as long as `SESSION_SECRET` is the same everywhere.

## Reverse proxy and TLS

Terminate TLS at the proxy or ingress and forward to port 8000.

- **Host header:** `/mcp` is protected against DNS rebinding. The `Host` header that reaches the server must be listed in `MCP_ALLOWED_HOSTS`, and browser `Origin` headers must be listed in `MCP_ALLOWED_ORIGINS`. Either preserve the original `Host` or list the host name the proxy sends.
- **Streaming:** MCP Streamable HTTP can keep responses open as server-sent events. Turn off response buffering for `/mcp` and allow long read timeouts. With nginx, for example, use `proxy_buffering off;` and `proxy_read_timeout 3600s;`.
- **HTTPS everywhere:** when `PUBLIC_APP_URL` starts with `https://`, the session and OIDC-state cookies are marked `Secure`.
- **Restrict internal endpoints:** `/metrics` has no authentication. Expose it only to your monitoring network.
- The server already sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and `Referrer-Policy: strict-origin-when-cross-origin`. Add HSTS at the proxy.

Paths served by the application:

| Path | Purpose |
|---|---|
| `/mcp` | MCP Streamable HTTP endpoint |
| `/.well-known/oauth-protected-resource/mcp` | OAuth protected-resource metadata (RFC 9728), used by MCP clients to find the authorization server |
| `/api/v1/...` | REST API used by the web console, including `/api/v1/auth/login`, `/api/v1/auth/callback` and `/api/v1/auth/logout` |
| `/webhooks/brokers/{broker_id}` and `/webhooks/installations/{installation_id}/brokers/{broker_id}` | Broker push notifications |
| `/healthz`, `/readyz`, `/metrics` | Operations (see [Operations](operations.md)) |
| `/`, `/connections`, `/tools`, `/access`, `/team`, `/usage`, `/audit`, `/settings`, `/docs`, … | Web console (served when `WEB_DIST_DIR` is set; the image sets it to `/app/web/dist`) |

## OIDC provider setup (Logto)

Sensifai NGSI MCP uses the identity provider in two separate roles:

1. **Console sign-in.** The server is a confidential OIDC client using the authorization code flow with PKCE (S256), a nonce and a state cookie. It is configured with the `LOGTO_*` variables.
2. **MCP resource server.** `/mcp` accepts JWT access tokens issued for its audience. It is configured with the `MCP_*` variables. Tokens are never forwarded to brokers.

### 1. Application for the web console

In the Logto console, create an application of type **Traditional Web**:

| Setting | Value |
|---|---|
| Redirect URI | `https://mcp.example.eu/api/v1/auth/callback` (that is, `PUBLIC_APP_URL` + `/api/v1/auth/callback`) |
| Post sign-out redirect URI | `https://mcp.example.eu/` |
| App ID / App secret | `LOGTO_CLIENT_ID` / `LOGTO_CLIENT_SECRET` |

Set `LOGTO_ENDPOINT` to the Logto base URL **without** `/oidc`, for example `https://auth.example.eu`. The server reads discovery from `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`.

`LOGTO_SCOPES` defaults to `openid profile email`. Only email addresses the provider marks as verified are trusted. Invitations are bound to the invited email address, so make sure users have verified emails.

**Roles from the provider (optional).** If the ID token contains role names (`roles`, `realm_access.roles` or `resource_access.<client_id>.roles`), a user who signs in for the first time gets the highest matching organization role: `owner`, `admin`, `approver`, `operator` or `viewer`. With Logto, create roles with these names, assign them to users and add `roles` to `LOGTO_SCOPES`. After that, the membership stored in the database is authoritative, and admins change roles in **Team & Orgs**.

### 2. API resource for MCP

Create an **API resource**:

| Setting | Value |
|---|---|
| API identifier (indicator) | `https://mcp.example.eu/mcp`. It must equal `MCP_RESOURCE_AUDIENCE`, and normally `MCP_PUBLIC_URL` too |
| Permissions | `ngsi:read` (all read tools), `ngsi:write` (write tools), `sdm:read` (`validate_sdm_entity`) |

Then set:

```bash
MCP_OAUTH_ISSUER=https://auth.example.eu/oidc
MCP_RESOURCE_AUDIENCE=https://mcp.example.eu/mcp
MCP_JWKS_URL=https://auth.example.eu/oidc/jwks
```

Set `MCP_JWKS_URL` explicitly. If you leave it empty, the server falls back to `{MCP_OAUTH_ISSUER}/.well-known/jwks.json`, which Logto does not serve.

Grant the permissions through Logto roles, for example a role "NGSI reader" with `ngsi:read` and `sdm:read`, and a role "NGSI writer" that adds `ngsi:write`. Assign them to users. `MCP_REQUIRED_SCOPES` (default `ngsi:read`) lists the scopes every MCP request must carry.

### 3. Applications for AI clients

Logto does not offer open dynamic client registration. Register one application for each AI client, using the redirect (callback) URI that client documents. Enter the resulting client ID (and secret, if the client asks for one) in the AI client. See [Connecting AI clients](connecting-ai-clients.md).

### Optional token claims

| Claim | Effect |
|---|---|
| `installation_id` or `workspace_id` | Selects the workspace. Without it, the user's default workspace or `DEFAULT_INSTALLATION_ID` is used |
| `tenants` or `ngsild_tenants` | Restricts the NGSI-LD tenants or FIWARE services the caller may use (list or comma-separated string) |

### Other OIDC providers

- **MCP resource server:** works with any provider that issues JWT access tokens signed with RS256, ES256, ES384 or ES512 and containing `iss`, `aud`, `exp`, `sub` and a `scope` claim (space-separated string or list). Set `MCP_OAUTH_ISSUER`, `MCP_RESOURCE_AUDIENCE` and `MCP_JWKS_URL` accordingly. Keycloak role claims are understood.
- **Console sign-in:** the client reads discovery from `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`. This matches Logto. Another provider can only be used if it serves its discovery document at that path.

## Upgrading

See [Operations → Upgrades](operations.md#upgrades).
