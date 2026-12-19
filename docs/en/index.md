# Sensifai NGSI MCP – Community Edition

**English** | [Deutsch](../de/index.md) | [Français](../fr/index.md)

Sensifai NGSI MCP is a source-available [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server that gives AI assistants governed access to FIWARE context data. Claude, ChatGPT, Gemini, VS Code, Cursor, Ollama-based agents and any other MCP client can discover brokers, query entities and their history, inspect IoT devices and walk digital-twin relationships. They can also write data, but only through switches an administrator turns on and with a human approval for every change.

The Community Edition is licensed under the Business Source License 1.1. It is free for evaluation, development, testing and non-commercial use; commercial use requires a license from Sensifai (see [Licensing](editions.md#licensing)).

## Documentation

| Page | What it covers |
|---|---|
| [Quickstart](quickstart.md) | Run it locally, connect a first broker, connect Claude Desktop |
| [Installation](installation.md) | Production install: Docker Compose, Helm, PostgreSQL, TLS, OIDC provider |
| [Configuration](configuration.md) | Every environment variable, with its default |
| [Features](features.md) | Everything the Community Edition does |
| [MCP tools](mcp-tools.md) | Reference for the 36 tools and 3 resources |
| [Connecting AI clients](connecting-ai-clients.md) | Claude, ChatGPT, Gemini CLI, VS Code, Cursor, Ollama |
| [Security](security.md) | Security model and hardening checklist |
| [Operations](operations.md) | Health checks, metrics, tracing, logs, backups, upgrades |
| [Editions](editions.md) | Community compared with Business |
| [FAQ and troubleshooting](faq.md) | Common questions and error codes |

## What it connects to

| Back end | Protocol | Vendor key | Notes |
|---|---|---|---|
| FIWARE Orion-LD | NGSI-LD | `orion-ld` | No NGSI-LD Temporal API |
| Scorpio | NGSI-LD | `scorpio` | Temporal API supported |
| Stellio | NGSI-LD | `stellio` | Temporal API supported |
| FIWARE Orion (v2) | NGSI-v2 | `orion-v2` | Time series through an optional QuantumLeap URL |
| FIWARE IoT Agents | IoT Agent northbound API | – | Protocols `json`, `ul`, `lwm2m`, `lorawan`, `opcua` |

The server never assumes a broker supports a feature. It probes each broker and records a capability matrix (geo queries, `scopeQ`, Temporal API, `pick`/`omit`, concise format and so on). If a tool needs a capability the broker lacks, the tool returns `CAPABILITY_UNSUPPORTED` instead of guessing.

## How it works

1. **The AI client authenticates.** A remote client gets an OAuth 2.1 access token from your identity provider and calls `https://<host>/mcp` with `Authorization: Bearer …`. The server checks the token signature against the provider's JWKS, along with issuer, audience, expiry and scopes. Local single-user setups can use STDIO instead, with no token (see [Quickstart](quickstart.md)).
2. **The caller is resolved.** The token subject is matched to an organization membership, which provides the role (`owner`, `admin`, `approver`, `operator` or `viewer`). The workspace comes from the `installation_id` claim or the `X-ContextBridge-Workspace` header, otherwise from the default.
3. **Policy and permission checks run.** Each tool call goes through, in order: the installation permission switches managed in the console, the broker's own switches, the required scope (`ngsi:read`, `ngsi:write` or `sdm:read`), organization role, tenant isolation, the broker's capabilities and, for writes, human approval.
4. **A broker adapter makes the call.** A vendor-specific adapter (Orion-LD, Scorpio, Stellio, Orion v2 or IoT Agent) builds the request. Credentials are resolved from environment-variable references, and the HTTP transport re-checks every resolved IP address against the SSRF policy when it connects. The caller's own token is never forwarded to the broker.
5. **Results come back bounded.** Responses are paginated, size-limited and marked when truncated. Each call is written to the audit log and counted in the metrics.
6. **Events flow back.** Brokers can push subscription notifications to `/webhooks/brokers/{broker_id}`. The server authenticates them with a shared secret, stores them, invalidates cached query results and notifies subscribed MCP clients through the resource `events://brokers/{broker_id}`.

## Architecture

The code follows a hexagonal (ports and adapters) architecture under `src/contextbridge/`:

- `domain/`: pure business rules (authorization, tenants, approvals, plans, query planner, semantic graph). No I/O.
- `ports/`: interfaces the application depends on.
- `application/`: `ContextBridgeService`, which orchestrates every use case and enforces policy and audit.
- `adapters/inbound/`: the MCP server (`mcp/`) and the FastAPI REST API, OIDC login and webhooks (`http/`).
- `adapters/outbound/`: broker adapters (`ngsi_ld/`), IoT Agent adapter, PostgreSQL repository and durable event bus, secret store, OIDC client and the offline Smart Data Models catalog.
- `infrastructure/`: configuration, logging, OpenTelemetry and metrics.

```mermaid
flowchart LR
    subgraph Clients["AI clients"]
        C1["Claude / ChatGPT / Gemini<br/>(remote, HTTPS + OAuth 2.1)"]
        C2["Claude Desktop / IDE<br/>(local, STDIO)"]
    end
    IdP["OIDC / OAuth 2.1 provider<br/>(e.g. Logto)"]
    subgraph Server["Sensifai NGSI MCP"]
        MCP["MCP server<br/>/mcp (Streamable HTTP) or STDIO"]
        API["REST API + web console<br/>/api/v1, /"]
        WH["Broker webhooks<br/>/webhooks/brokers/{id}"]
        SVC["ContextBridgeService<br/>permissions · roles · scopes · tenants<br/>approvals · audit · cache"]
        ADP["Adapters<br/>Orion-LD · Scorpio · Stellio<br/>Orion v2 + QuantumLeap · IoT Agents"]
        SSRF["SSRF-guarded HTTP transport"]
    end
    DB[("PostgreSQL<br/>config · audit · approvals<br/>events · sessions")]
    subgraph FIWARE["FIWARE"]
        B1["NGSI-LD brokers"]
        B2["Orion v2 / QuantumLeap"]
        B3["IoT Agents"]
    end
    C1 -- "Bearer token" --> MCP
    C2 --> MCP
    C1 -. "sign-in" .-> IdP
    API -. "OIDC login (PKCE)" .-> IdP
    MCP --> SVC
    API --> SVC
    SVC --> ADP --> SSRF
    SSRF --> B1 & B2 & B3
    SVC <--> DB
    B1 & B2 -- "subscription notifications" --> WH
    WH --> DB
    WH -- "resource updated" --> MCP
```

## Feature summary

- **36 MCP tools and 3 MCP resources** for discovery, entity reads, temporal queries, subscriptions, broker events, governed writes, IoT Agents, digital-twin graphs, Smart Data Models, query planning and change verification. See [MCP tools](mcp-tools.md).
- **Read-only by default.** Entity writes, deletes and subscription writes are off until an administrator turns them on, for the whole installation and again per broker.
- **Human approval for every write.** Each write returns an `approval_id` bound to the SHA-256 of the exact payload. An approver confirms it in the console, and the agent retries with that ID. Approvals are single use and expire after 10 minutes.
- **OAuth 2.1 resource server** for `/mcp` (RFC 8707 audience, RFC 9728 protected-resource metadata, JWKS) and **OIDC login with PKCE** for the web console.
- **Organizations, workspaces and roles**: owner, admin, approver, operator and viewer. Viewers can never write.
- **Tenant isolation** for NGSI-LD tenants and FIWARE services.
- **SSRF protection**, **secret references** instead of stored credentials, and an offline **JSON-LD `@context` allowlist**.
- **Audit log** of every call and decision, **Prometheus metrics**, **OpenTelemetry** traces and metrics, and structured JSON logs with redaction.
- **Web console** (React) for connections, permissions, approvals, team, audit and settings, available in English, German and French.
- **Deployment** with Docker, Docker Compose or Helm, on PostgreSQL with Alembic migrations.

Community Edition limits: 1 organization, 1 workspace, 5 seats, 3 brokers and 1 IoT Agent, with unlimited MCP calls. See [Editions](editions.md).
