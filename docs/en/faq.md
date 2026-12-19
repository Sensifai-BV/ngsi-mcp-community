# FAQ and troubleshooting

**English** | [Deutsch](../de/faq.md) | [Français](../fr/faq.md)

## General

**Is the Community Edition free for commercial use?**
No. It is licensed under the Business Source License 1.1. Evaluation, development, testing and non-commercial production use are free. Any commercial use, including production use by companies, public authorities and municipalities and offering it as a hosted service, requires a commercial license from Sensifai. See [Licensing](editions.md#licensing).

**Does the AI model see my broker credentials?**
No. Credentials are resolved from environment variables on the server and sent only to the broker. They never appear in tool results, logs or the console.

**Can the AI change data without me knowing?**
Not by default. Writes are off until an administrator turns them on for the installation and the broker. Even then, with *Require write approval* on (the default), every write waits until a person approves the exact payload in the console. All attempts are audited.

**Which NGSI-LD features work on which broker?**
It depends on the broker. Run `get_broker_capabilities` (or **Test** in the console). For example, Orion-LD offers no Temporal API and no `scopeQ`, while Scorpio and Stellio do. Unsupported features return `CAPABILITY_UNSUPPORTED`.

**Does it fetch JSON-LD contexts or Smart Data Models from the internet?**
No. Contexts and models are bundled. Context URLs not on the bundled list or the connection's allowlist are refused.

**Can I use another identity provider than Logto?**
For MCP tokens, yes: any provider that issues JWT access tokens with the right audience and scopes works. Console sign-in reads discovery from `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`, which matches Logto. See [Installation → Other OIDC providers](installation.md#other-oidc-providers).

## Troubleshooting

**The server exits immediately with `Configuration error`.**
Read the message. Common causes: `MCP_OAUTH_ISSUER` or `MCP_RESOURCE_AUDIENCE` missing while `MCP_AUTH_MODE=oauth2`, only some `LOGTO_*` variables set, `SESSION_SECRET` shorter than 32 characters, or `MCP_AUTH_MODE=stdio_local` with `APP_ENV=production` (the default).

**`STDIO mode requires MCP_AUTH_MODE=stdio_local`.**
`--transport stdio` needs `MCP_AUTH_MODE=stdio_local` and a non-production `APP_ENV`.

**STDIO works, but `list_brokers` is empty.**
Without `DATABASE_URL` the server uses an empty in-memory store. Point `DATABASE_URL` at the database where your brokers are registered.

**MCP client gets `401 Unauthorized`.**
Check the token: `iss` must equal `MCP_OAUTH_ISSUER` exactly, `aud` must equal `MCP_RESOURCE_AUDIENCE`, and the token must not be expired. Its signing key must be in `MCP_JWKS_URL`. With Logto, set `MCP_JWKS_URL=https://<logto>/oidc/jwks` and request the token for the API resource (the `resource` parameter).

**MCP client gets `403` with an insufficient-scope error.**
The token lacks a scope in `MCP_REQUIRED_SCOPES`. Assign a role that grants `ngsi:read` at the identity provider.

**Requests to `/mcp` are rejected with "Invalid Host header" or "Invalid Origin header".**
Add the `Host` value the server receives (for example `mcp.example.eu`, or `127.0.0.1:18000` with Compose) to `MCP_ALLOWED_HOSTS`, and the browser origin to `MCP_ALLOWED_ORIGINS`.

**Console sign-in fails or loops.**
- `503 OIDC_NOT_CONFIGURED`: set `LOGTO_ENDPOINT`, `LOGTO_CLIENT_ID` and `LOGTO_CLIENT_SECRET`.
- Redirect URI mismatch at the provider: register exactly `PUBLIC_APP_URL` + `/api/v1/auth/callback`.
- "OIDC state does not belong to this browser": the sign-in was started on another host name or in another browser. Open the console at exactly `PUBLIC_APP_URL`.
- Logged out after every restart or on another replica: set the same `SESSION_SECRET` everywhere.

**Adding a broker fails with `SSRF_BLOCKED`.**
The URL uses `http://`, contains credentials, or resolves to a private, loopback or link-local address. Use a public HTTPS endpoint. For local development, set `ALLOW_LOCAL_HTTP_BROKERS=true` and use `localhost`/`127.0.0.1`. Docker-internal names stay blocked.

**`secret_ref must start with 'bearer-env://' or 'env://'` or `names a reserved server variable`.**
Enter a reference, not the secret itself, and use a dedicated variable name (for example `bearer-env://CB_BROKER_ORION_TOKEN`). See [Security → Secret references](security.md#secret-references).

**`BROKER_UNAVAILABLE: Missing secret environment reference`.**
The variable named in the reference is not set in the server's environment. Set it and restart.

**`Plan quota reached for 'brokers'`.**
The Community Edition allows 3 broker connections, 1 IoT Agent, 1 workspace, 1 organization and 5 seats. Remove an unused connection or see [Editions](editions.md).

**Write tools return `READ_ONLY_ENFORCED`.**
Turn on the matching switch for the installation (**Access & Tenants**) and for the broker (connection settings).

**Write tools return `APPROVAL_REQUIRED`.**
This is expected. Approve the request (the `approval_id` in the error details) on the **Overview** or **Access & Tenants** page, then let the agent repeat the identical call with `approval_id`. If the agent changed the payload, the hash no longer matches and a new approval is needed. Approvals expire after 10 minutes.

**Temporal queries return `FORBIDDEN` or `CAPABILITY_UNSUPPORTED`.**
`FORBIDDEN`: the installation switch *Temporal reads* or the broker switch *Temporal* is off. `CAPABILITY_UNSUPPORTED`: the broker has no Temporal API (Orion-LD), or an Orion v2 connection has no QuantumLeap URL.

**Broker push notifications are rejected.**
`401`: the secret header does not match. `503 WEBHOOK_NOT_CONFIGURED`: no `webhook_secret_ref` on the connection and no `BROKER_WEBHOOK_SECRET`. `403`: *Broker push events* is off, or the tenant header is not allowed for the broker. `413`: the payload is larger than 256 KiB.

**AI client cannot reach `localhost`.**
Cloud-hosted clients (claude.ai, ChatGPT, Gemini web) connect from the provider's cloud and need a public HTTPS URL. Use STDIO or a local client for private networks.

## Error codes

| Code | HTTP | Meaning |
|---|---|---|
| `UNAUTHENTICATED` | 401 | No or invalid identity |
| `INSUFFICIENT_SCOPE` | 403 | Token lacks the required scope |
| `FORBIDDEN` | 403 | Role, switch, group or edition limit refuses the action |
| `READ_ONLY_ENFORCED` | 403 | A write switch is off |
| `APPROVAL_REQUIRED` | 403 | Human approval pending, or the approval does not match |
| `TENANT_ACCESS_DENIED` | 403 | Tenant not allowed for caller or broker |
| `SSRF_BLOCKED` | 400/403 | URL refused by the SSRF policy |
| `CONTEXT_NOT_ALLOWED` | 403 | `@context` URL not bundled or allowlisted |
| `VALIDATION_FAILED` | 400 | Invalid parameters |
| `BROKER_NOT_FOUND` | 404 | No such connection in this workspace |
| `ENTITY_NOT_FOUND` / `NOT_FOUND` | 404 | Entity or resource not found |
| `CAPABILITY_UNSUPPORTED` | 501 | The broker does not support the requested feature |
| `BROKER_UNAVAILABLE` | 503 | Broker disabled, unreachable or its credentials missing |
| `UPSTREAM_ERROR` | 502/503 | Broker or identity provider returned an error |
