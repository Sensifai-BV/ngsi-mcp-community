# Security

**English** | [Deutsch](../de/security.md) | [Français](../fr/security.md)

Sensifai NGSI MCP sits between AI assistants and operational context data. The design rule is **fail closed**: anything not explicitly allowed is refused, and every decision is audited.

## Layers at a glance

| Layer | Mechanism |
|---|---|
| MCP endpoint `/mcp` | OAuth 2.1 bearer tokens (JWT): signature via JWKS, `iss`, `aud`, `exp` and scopes. DNS-rebinding protection (allowed hosts and origins) |
| Web console | OIDC authorization-code flow with PKCE (S256), nonce and a browser-bound state cookie. Server-side sessions. Same-origin checks |
| Authorization | Organization roles, installation and broker permission switches, scopes, groups, tenant isolation |
| Writes | Explicit `confirm`, single-use human approval bound to the payload hash, preview and verification tools |
| Outbound calls | SSRF guard with connect-time IP checks. Credentials only through secret references. Caller tokens are never forwarded |
| Inbound events | Per-broker webhook secret, constant-time comparison, size and tenant checks |
| Data | Offline JSON-LD contexts with an allowlist. Redaction of secrets in logs, subscriptions and device data |
| Accountability | Audit log of every call and decision, metrics and traces |

## MCP authentication (OAuth 2.1)

- With `MCP_AUTH_MODE=oauth2` (the default), `/mcp` acts as an OAuth 2.1 resource server. Each request needs `Authorization: Bearer <JWT>`.
- The token is verified against the JWKS at `MCP_JWKS_URL` (algorithms RS256, ES256, ES384, ES512). `iss` must equal `MCP_OAUTH_ISSUER`, and `aud` must equal `MCP_RESOURCE_AUDIENCE` (RFC 8707 audience binding). `exp`, `iss`, `aud` and `sub` are required.
- Scopes: `MCP_REQUIRED_SCOPES` (default `ngsi:read`) on every request. `ngsi:write` for write tools (while *Require `ngsi:write` scope* is on). `sdm:read` for `validate_sdm_entity`.
- The server publishes RFC 9728 protected-resource metadata at `/.well-known/oauth-protected-resource/mcp`, so clients can find the authorization server.
- **No token passthrough:** the caller's access token is never sent to a broker. Broker calls use the connection's own credentials.
- `MCP_AUTH_MODE=stdio_local` turns token checks off for local single-user use. It is refused when `APP_ENV=production`. The local caller holds read scopes only.
- Requests to `/mcp` must carry a `Host` header listed in `MCP_ALLOWED_HOSTS`. Browser requests must carry an `Origin` listed in `MCP_ALLOWED_ORIGINS`.

## Console sign-in (OIDC)

- The server is a confidential OIDC client. The login uses the authorization-code flow with **PKCE S256**, a random **nonce** and a random **state**. The state is also stored in an `HttpOnly` cookie (`cb_oidc_state`, 10 minutes, path `/api/v1/auth`), so a callback started in another browser is refused (protection against login CSRF). Pending attempts are single use.
- The ID token signature is verified via the provider's JWKS, together with `iss`, `aud` (= client ID), `exp`, `iat` and the nonce. Only verified email addresses are trusted.
- Provider tokens stay on the server. The browser gets only the signed, `HttpOnly`, `SameSite=Lax` session cookie `cb_session` (marked `Secure` with an `https://` `PUBLIC_APP_URL`). It is valid for one hour, and the session is stored in PostgreSQL.
- State-changing console requests must come from an origin listed in `MCP_ALLOWED_ORIGINS`.
- Organization membership is checked again on every request. Removed or demoted members lose access immediately.
- **First sign-in:** a user who is not yet a member joins the default organization with the highest role found in the ID token's role claims. If there is none, the first user is recorded as owner and gets `admin`, and **later new users without a role claim also get `admin`**. Only allow trusted users to sign in to the console application at your identity provider (turn off open self-registration or restrict the application), or send role claims.

## Roles and permissions

- Roles: `viewer` < `operator` < `approver` < `admin` < `owner`. See [Features](features.md#organizations-workspaces-and-roles).
- **Viewers can never write.** A caller whose organization role is `viewer` is refused by every write tool, even when the token contains `ngsi:write`.
- Organization role names inside an MCP access token are ignored. The stored membership counts.
- Installation switches (reads, temporal reads, subscription reads, broker push events, entity writes, entity deletes, subscription writes, require write approval, require `ngsi:write` scope) and broker switches (enabled, writes, deletes, subscription writes, temporal) are managed by `admin`/`owner` in the console. All write-related switches are **off** by default. Every change is audited.
- **Groups** can limit members to selected brokers and tenants.

## Governed writes and human approval

- Every write tool takes `confirm`. Set it to `true` to declare intent. It never authorizes a write on its own.
- With **Require write approval** on (the default), the first call creates a pending approval bound to the SHA-256 of operation, broker, tenant, target, payload and `@context` URLs, and returns `APPROVAL_REQUIRED`. An `approver`, `admin` or `owner` approves or rejects it in the console. The original requester then repeats the identical call with the `approval_id`.
- Approvals are **single use**, **expire after 10 minutes**, can only be consumed by the original requester and only for exactly the approved payload. Any change needs a new approval.
- `preview_change_plan` (dry run with diff and rollback patch) and `verify_change_outcome` (post-write check) support a review-then-verify workflow.
- In the Community Edition the requester may approve their own request. Requiring a *different* person (four-eyes principle) is a Business Edition feature (see [Editions](editions.md)).

## Tenant isolation

- Every workspace (installation) is isolated: brokers, IoT Agents, approvals, events and audit records belong to exactly one workspace. A broker profile from another workspace is refused.
- Each connection can restrict the NGSI-LD tenants / FIWARE services it allows. Callers can be restricted through the token claims `tenants` or `ngsild_tenants`. A requested tenant must be allowed on both sides. Without a request, the intersection is used. Otherwise the server answers `TENANT_ACCESS_DENIED`.
- The query cache is partitioned by workspace, broker and tenant.
- Push notifications with a tenant header that the broker does not allow are rejected.

## SSRF protection

Every outbound URL (broker, QuantumLeap, IoT Agent, JSON-LD context) is checked when it is registered and again on each request:

- Only `https://` is allowed. With `ALLOW_LOCAL_HTTP_BROKERS=true`, `http://` and the hosts `localhost`, `127.0.0.1` and `::1` are also allowed for brokers and IoT Agents (development only). `@context` URLs must always use HTTPS.
- URLs with embedded credentials are refused.
- Host names `localhost`, `localhost.localdomain` and `*.internal` are blocked.
- Literal IPs and **all resolved addresses** are rejected if they are private, loopback, link-local (including cloud metadata addresses such as `169.254.169.254`), multicast, reserved or unspecified. IPv4-mapped IPv6 addresses are unwrapped first.
- **DNS rebinding protection:** the HTTP transport resolves the host name itself when it connects, refuses the connection if any address is internal, and connects to the exact IP it checked. TLS still verifies the certificate for the original host name.

Consequence: brokers on private networks (RFC 1918, Docker or Kubernetes cluster networks) cannot be reached directly. Expose them through a public HTTPS endpoint, for example an ingress with authentication.

## Secret references

Broker and IoT Agent credentials are never stored in the database. A connection stores only a **reference** to an environment variable of the server process:

| Scheme | Variable content | Sent to the broker as |
|---|---|---|
| `bearer-env://VAR_NAME` | A token | `Authorization: Bearer <token>` |
| `env://VAR_NAME` | A JSON object of string headers, e.g. `{"X-Api-Key": "…", "Fiware-ServicePath": "/"}` | Those headers |

Rules:

- The variable name must match `[A-Z_][A-Z0-9_]{1,127}`. Raw tokens, passwords or anything else are refused.
- References **cannot name the server's own secrets**. Prefixes such as `LOGTO_`, `MCP_`, `DATABASE_`, `SESSION_`, `OTEL_`, `PG`, `AWS_`, `AZURE_`, `GOOGLE_`, `GCP_`, `KUBERNETES_`, `GITHUB_`, `DOCKER_`, `SSH_`, `CONTEXTBRIDGE_` and names such as `BROKER_WEBHOOK_SECRET`, `PATH`, `HOME` and `PUBLIC_APP_URL` are reserved.
- With `SECRET_REF_REQUIRED_PREFIX` (for example `CB_BROKER_`), every reference must start with that prefix. This is recommended in production.
- Auth mode `none` requires an empty reference. Every other auth mode requires one.
- The console only shows whether a reference is set, never its value.

Webhook secrets use the same schemes (`webhook_secret_ref`).

## Broker push webhooks

- Endpoints: `/webhooks/brokers/{broker_id}` and `/webhooks/installations/{installation_id}/brokers/{broker_id}`.
- The broker must send the shared secret in `X-ContextBridge-Webhook-Secret` or as `Authorization: Bearer …`. The secret comes from the connection's `webhook_secret_ref`, with `BROKER_WEBHOOK_SECRET` as fallback. If neither is set, notifications are refused (`503`). Comparison is constant-time.
- Limits: JSON object bodies only, at most 256 KiB, tenant must be allowed. Webhooks can be turned off with the installation switch **Broker push events**.
- Use a distinct secret per broker and keep the webhook path behind HTTPS.

## JSON-LD and Smart Data Models

- JSON-LD processing uses a document loader that serves only **bundled contexts** (ETSI NGSI-LD core contexts v1.6–v1.9 and a Smart Data Models context) or contexts on the connection's allowlist. Remote contexts are never fetched while processing, which rules out context-injection and SSRF through `@context`.
- `context_urls` passed to write tools must be on the allowlist and use HTTPS.
- The Smart Data Models catalog is bundled and works offline.

## Data protection in responses and logs

- Logs are JSON on stderr. Values of sensitive keys (tokens, secrets, passwords, authorization headers and similar) are replaced with `[REDACTED]`.
- Subscription listings redact notification credentials. IoT device listings redact API keys and secrets.
- Responses are bounded (page sizes, 256 KiB budget) and marked when truncated.

## Audit log

Every tool call and administrative action is recorded with time, subject, client ID, action, broker, tenant, decision (`ALLOW`, `DENY`, `ERROR`, `PENDING_APPROVAL`), error code, latency, trace ID and request ID. Approved writes also record the approver. Records are stored in PostgreSQL (table `audit_events`), emitted as structured logs and shown on the **Audit Log** page. See [Operations → Audit retention](operations.md#audit-retention).

## Hardening checklist

- [ ] `APP_ENV=production`, `MCP_AUTH_MODE=oauth2`.
- [ ] HTTPS everywhere. `PUBLIC_APP_URL` and `MCP_PUBLIC_URL` use `https://`. HSTS set at the proxy.
- [ ] `MCP_ALLOWED_HOSTS` and `MCP_ALLOWED_ORIGINS` list only your public host and origin.
- [ ] `MCP_RESOURCE_AUDIENCE` equals your MCP URL, and the identity provider issues tokens for exactly that audience.
- [ ] `MCP_JWKS_URL` set explicitly.
- [ ] `SESSION_SECRET` set (32+ random characters), identical on all replicas, stored as a secret.
- [ ] Console sign-in at the identity provider restricted to trusted users, or role claims configured. Membership and roles reviewed in **Team & Orgs**.
- [ ] Least privilege: most users get `ngsi:read` only. `ngsi:write` only for those who need it. Viewers for read-only staff.
- [ ] Write switches off unless needed. **Require write approval** and **Require `ngsi:write` scope** left on. Deletes off.
- [ ] `ALLOW_LOCAL_HTTP_BROKERS=false`.
- [ ] `SECRET_REF_REQUIRED_PREFIX` set. Broker credentials injected from a secret manager.
- [ ] A distinct webhook secret per broker (`webhook_secret_ref`). `BROKER_WEBHOOK_SECRET` only as fallback.
- [ ] Allowed tenants set on each connection that serves several tenants.
- [ ] `/metrics` reachable only from monitoring. PostgreSQL not exposed publicly.
- [ ] Database encrypted at rest and backed up. Audit records kept or purged according to your policy.
- [ ] Container runs as non-root with a read-only root filesystem (the Helm chart's default). NetworkPolicy egress limited to the ports you need.
- [ ] Dependencies and image scanned regularly (`pip-audit`, `npm audit`).

## Reporting a vulnerability

Do not open public GitHub issues for security problems. Report them privately to **security@sensifai.com**, as described in [SECURITY.md](../../SECURITY.md).
