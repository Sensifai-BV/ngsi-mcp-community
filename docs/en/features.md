# Features

**English** | [Deutsch](../de/features.md) | [Français](../fr/features.md)

Everything on this page is included in the Community Edition. Business-only features are listed in [Editions](editions.md).

## Brokers and protocols

- **NGSI-LD brokers:** FIWARE Orion-LD (`orion-ld`), Scorpio (`scorpio`) and Stellio (`stellio`), each with its own adapter for vendor differences.
- **NGSI-v2:** FIWARE Orion (`orion-v2`). Time series come from **QuantumLeap** when the connection has a *temporal base URL*.
- **Capability probing:** **Test** in the console, or `get_broker_capabilities` with `refresh=true`, probes the broker and records its version and a capability matrix: spec level, concise and keyValues formats, `pick`/`omit`, geo queries, `scopeQ`, LanguageProperty, JsonProperty, Temporal API, attribute listing, count header, source identity and maximum page size. Unknown capabilities are never assumed to be supported.
- **Broker credentials** are stored only as [secret references](security.md#secret-references) (`env://` or `bearer-env://`) and resolved from the server's environment at call time.
- **Tenants:** each connection can list allowed NGSI-LD tenants / FIWARE services. Callers can be restricted further through token claims.
- **JSON-LD `@context` allowlist** per connection (defaults to the ETSI NGSI-LD core context v1.9).
- Community Edition: up to **3 broker connections** per installation.

## Reading context data

- Discover brokers, entity types and attributes (`list_brokers`, `list_entity_types`, `list_entity_attributes`).
- Type details grounded in Smart Data Models (`get_entity_type_info`).
- Read single entities and run bounded queries (`get_entity`, `query_entities`):
  - filters by type, ID pattern, NGSI query language (`q`) and `scopeQ`;
  - geo queries (`georel`, `geometry`, `coordinates` as GeoJSON). Longitude/latitude are validated;
  - projection: `concise` (default), `keyValues`, `normalized` or `geojson`, plus `pick`/`omit`;
  - pagination with `limit` (max. 100) and `offset`. Responses report `total_count`, `has_more` and whether the result was truncated (the response budget is 256 KiB).
- Inspect subscriptions with notification credentials redacted (`list_subscriptions`, `get_subscription`).

## Temporal data

- `query_temporal_entities` runs NGSI-LD Temporal API queries on brokers that support them (Scorpio, Stellio). For Orion v2 connections it uses the configured QuantumLeap instance.
- Time filters `timerel` (`before`, `after`, `between`), `time_at`, `end_time_at`, `timeproperty` and `last_n`.
- Aggregations `totalCount`, `distinctCount`, `sum`, `avg`, `min`, `max`, `stddev` and `sumsq`, with `aggr_period_duration` (ISO 8601, e.g. `PT1H`). QuantumLeap supports a subset.
- Controlled by the installation switch **Temporal reads** and the per-broker switch **Temporal**. Included in the Community Edition.

## Broker events (push notifications)

- Brokers deliver subscription notifications to
  `POST /webhooks/brokers/{broker_id}` (default workspace) or
  `POST /webhooks/installations/{installation_id}/brokers/{broker_id}`.
- Each request must carry the shared secret in `X-ContextBridge-Webhook-Secret` (or `Authorization: Bearer …`). The secret comes from the broker's *webhook secret reference* or, if that is unset, from `BROKER_WEBHOOK_SECRET`. Comparison is constant-time.
- Payloads larger than 256 KiB are rejected. The tenant header (`NGSILD-Tenant` or `Fiware-Service`) must be one of the broker's allowed tenants.
- Notifications are stored in PostgreSQL and published on a durable event bus (outbox, consumer checkpoints, dead-letter queue after 5 failed attempts with exponential back-off). They invalidate cached query results for that broker.
- AI clients read events with the tool `get_recent_broker_events`, or subscribe to the MCP resource `events://brokers/{broker_id}` (`events://brokers/all` for every broker) and are notified when new events arrive.
- Controlled by the installation switch **Broker push events**. Included in the Community Edition.

To have a broker push to the server, create a subscription on the broker whose notification endpoint is the webhook URL and whose notification headers include the secret. For NGSI-LD, put the header in `notification.endpoint.receiverInfo`. For NGSI-v2, use `notification.httpCustom.headers`.

## Governed writes

Writes are off by default. Several independent gates must all allow a write:

1. **Installation switches** (console → **Access & Tenants**, admins only):

   | Switch | Default | Controls |
   |---|---|---|
   | Reads | on | Entity, type, attribute, device and graph reads |
   | Temporal reads | on | `query_temporal_entities` |
   | Subscription reads | on | `list_subscriptions`, `get_subscription` |
   | Broker push events | on | Webhooks and `get_recent_broker_events` |
   | Entity writes | **off** | `upsert_entity`, `patch_entity` |
   | Entity deletes | **off** | `delete_entity` |
   | Subscription writes | **off** | `create_subscription`, `delete_subscription` |
   | Require write approval | **on** | Human approval for each write (see below) |
   | Require `ngsi:write` scope | **on** | Write tools need the `ngsi:write` scope (otherwise `ngsi:read` is enough) |

2. **Broker switches** (console → connection, admins only): **Enabled**, **Writes**, **Deletes**, **Subscription writes** and **Temporal**. All write switches are off for a new connection.
3. **Role:** callers with an organization role must be `operator` or higher. **Viewers can never write**, even if their token carries `ngsi:write`.
4. **Scope** `ngsi:write` (see above), **tenant** authorization and the **`@context` allowlist** for `context_urls`.
5. **Human approval** (`Require write approval`, on by default):
   1. The agent calls a write tool with `confirm=true`. Before anything is written, the server creates a pending approval and answers `APPROVAL_REQUIRED` with an `approval_id`, the `payload_sha256` and `expires_at`. The SHA-256 covers the operation, broker, tenant, target ID, payload and `@context` URLs.
   2. A person with the `approver`, `admin` or `owner` role approves or rejects the request in the console (pending requests appear on the **Overview** and **Access & Tenants** pages). The REST API offers the same through `POST /api/v1/approvals/{approval_id}/approve` or `/reject`. In the Community Edition, requesters with an approver role may approve their own requests.
   3. The agent repeats **exactly the same call** with `approval_id`. The server recomputes the hash and checks that it matches, that the caller is the original requester and that the request is approved. Only then does it execute the write. An approval can be used once and expires 10 minutes after it was created. Changing the payload requires a new approval.

   `confirm=true` states the agent's intent, but it never authorizes a write on its own.
6. **Before and after the write:** `preview_change_plan` shows a dry run (whether the entity exists, added and modified attributes, the payload hash and a rollback patch), and `verify_change_outcome` compares the live entity with the expected values afterwards.

Every write attempt is audited with its decision (`ALLOW`, `DENY`, `ERROR` or `PENDING_APPROVAL`). On success the approver is recorded.

## IoT Agents

- Register FIWARE IoT Agents (protocols `json`, `ul`, `lwm2m`, `lorawan`, `opcua`) in the console, optionally linked to a broker connection. Community Edition: **1 IoT Agent**.
- Read-only tools: agent profile, live health (`/iot/about`), measured capabilities, registered devices (API keys and secrets redacted), device details and provisioning data, configured versus observed attributes, and the link between device and broker entity.
- `diagnose_device` runs non-destructive ingestion diagnostics. It separates directly observed evidence (for example a stale `observedAt`) from inferred root-cause hints.
- **Device mappings** link devices to assets and twin entities (managed by admins through the console/API, read with `list_device_mappings`).

## Semantic graph and Smart Data Models

- `traverse_relationship_graph`: bounded traversal of digital-twin relationships (depth up to 4, up to 50 nodes) with cycle detection, optional reverse lookups and provenance.
- `get_asset_hierarchy`: Site → Building → Line → Machine → Asset → Device hierarchies, combining relationships and device mappings.
- `normalize_entity_provenance`: where a value comes from (broker, vendor, tenant, `observedAt`/`modifiedAt`, linked devices), without invented values.
- **Offline Smart Data Models catalog** (no network access): WeatherObserved, AirQualityObserved, WaterQualityObserved, Device, Building, Site, ProductionLine and Machine. It is exposed as the MCP resources `sdm://models` and `sdm://models/{model_name}`.
- `validate_sdm_entity` validates an entity and its `@context` against the bundled schemas (requires `sdm:read`).
- `assist_semantic_query` turns structured filters (`eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `match`) into valid NGSI-LD or NGSI-v2 `q` syntax and checks attribute names against the model.
- JSON-LD processing uses only bundled or allowlisted contexts. Remote contexts are never fetched.

## Query planning and cache

- `plan_query` builds a deterministic, capability-checked execution plan for an entity or temporal query across up to 10 brokers (including QuantumLeap and linked IoT Agents) without executing it.
- Query results are cached per installation, broker and tenant (bounded, 256 entries, 15-second TTL). The cache is invalidated after writes and when broker notifications arrive. `get_query_cache_stats` shows hits, misses, evictions and invalidations.

## Web console

A React single-page application served by the same process (when `WEB_DIST_DIR` is set), with sign-in through OIDC. Sections:

| Section | Purpose |
|---|---|
| Overview | Status and pending write approvals |
| Connections / Add Broker | Register brokers, test connectivity, view capabilities, set per-broker switches |
| MCP Tools | Every tool with its mode, required scope and whether it is currently enabled |
| Access & Tenants | Installation permission switches, write approvals |
| Team & Orgs | Members, roles, invitations, groups, workspace switching |
| Subscription & Usage | Edition, limits and usage |
| Audit Log | Recent calls and decisions |
| Settings & Language | Interface language |
| How It Works / Documentation | Built-in guides and client set-up snippets |

The interface is fully translated into English, German and French.

## Organizations, workspaces and roles

- An **organization** owns one or more **workspaces** (internally called *installations*). Each workspace has its own broker connections, IoT Agents, permissions, approvals and audit log. Community Edition: 1 organization, 1 workspace, **5 seats** (members plus pending invitations).
- **Roles**, from lowest to highest:

  | Role | Can |
  |---|---|
  | `viewer` | Use read tools and view the console. Can never write. |
  | `operator` | Additionally call write tools (still subject to switches and approval) |
  | `approver` | Additionally approve or reject write requests |
  | `admin` | Additionally manage connections, IoT Agents, device mappings, permissions, members and invitations |
  | `owner` | Everything, including the organization itself |

- Roles come from the membership stored in the database, which is read again on every request. A removed or demoted member loses access immediately. Role names inside an MCP access token are not trusted on their own.
- **Invitations** are single-use and bound to the invited email address (must be verified at the provider).
- **Groups** can restrict members to selected brokers and tenants.

## Observability

- **Audit log** of every tool call and administrative action: time, subject, client, action, broker, tenant, decision, error code, latency and trace ID. Stored in PostgreSQL and written as JSON logs. Visible on the **Audit Log** page.
- **Prometheus metrics** on `/metrics` and **OpenTelemetry** traces and metrics over OTLP/HTTP. See [Operations](operations.md).
- **Structured JSON logs** to stderr, with secrets and payload fields redacted.
- `/healthz` (liveness) and `/readyz` (readiness, checks the database).

## Extending

`src/contextbridge/sdk` and `examples/custom_connector_example.py` show how to implement a custom connector against the `BrokerPort` interface.
