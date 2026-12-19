# MCP tools and resources

**English** | [Deutsch](../de/mcp-tools.md) | [Français](../fr/mcp-tools.md)

The Community Edition exposes **36 tools** and **3 resources** (39 capabilities in total). The server identifies itself as `contextbridge-mcp`, with the title "Sensifai NGSI MCP".

## Conventions

- **Scope.** Every request to `/mcp` must carry the scopes in `MCP_REQUIRED_SCOPES` (default `ngsi:read`). The *Scope* column shows what the tool itself checks. In STDIO mode the caller holds `ngsi:read` and `sdm:read`.
- **Switch.** The installation or broker permission that must be on (see [Features → Governed writes](features.md#governed-writes)).
- **Annotations.** Read tools are annotated `readOnlyHint=true`. `delete_entity` and `delete_subscription` are annotated `destructiveHint=true`.
- **`broker_id`** is the ID of a connection registered in the console. **`agent_id`** is the ID of a registered IoT Agent.
- **`tenant`** (optional) selects the NGSI-LD tenant / FIWARE service. It must be allowed both for the connection and for the caller.
- **Results** are JSON (also returned as structured content). Errors come back as `{"error": {"code", "message", "details"}}` with `isError=true`. See [FAQ](faq.md#error-codes).
- **Limits:** `limit` is capped (usually 100), and list parameters such as `pick` and `attrs` take at most 50 items.

## Overview

| Tool | Group | R/W | Scope | Switch |
|---|---|---|---|---|
| `list_brokers` | Discovery | R | `ngsi:read` | – |
| `get_broker_capabilities` | Discovery | R | `ngsi:read` | – |
| `list_entity_types` | Reading | R | `ngsi:read` | Reads |
| `get_entity_type_info` | Reading | R | `ngsi:read` | Reads |
| `list_entity_attributes` | Reading | R | `ngsi:read` | Reads |
| `get_entity` | Reading | R | `ngsi:read` | Reads |
| `query_entities` | Reading | R | `ngsi:read` | Reads |
| `query_temporal_entities` | Temporal | R | `ngsi:read` | Temporal reads + broker Temporal |
| `list_subscriptions` | Subscriptions | R | `ngsi:read` | Subscription reads |
| `get_subscription` | Subscriptions | R | `ngsi:read` | Subscription reads |
| `get_recent_broker_events` | Events | R | `ngsi:read` | Broker push events |
| `upsert_entity` | Writes | **W** | `ngsi:write`¹ | Entity writes + broker Writes |
| `patch_entity` | Writes | **W** | `ngsi:write`¹ | Entity writes + broker Writes |
| `delete_entity` | Writes | **W** (destructive) | `ngsi:write`¹ | Entity deletes + broker Deletes |
| `create_subscription` | Writes | **W** | `ngsi:write`¹ | Subscription writes (installation + broker) |
| `delete_subscription` | Writes | **W** (destructive) | `ngsi:write`¹ | Subscription writes (installation + broker) |
| `list_iot_agents` | IoT Agents | R | `ngsi:read` | – |
| `get_iot_agent` | IoT Agents | R | `ngsi:read` | – |
| `get_iot_agent_health` | IoT Agents | R | `ngsi:read` | – |
| `get_iot_agent_capabilities` | IoT Agents | R | `ngsi:read` | – |
| `list_registered_devices` | IoT Agents | R | `ngsi:read` | Reads |
| `get_device_details` | IoT Agents | R | `ngsi:read` | Reads |
| `get_device_registration` | IoT Agents | R | `ngsi:read` | Reads |
| `get_device_entity_mapping` | IoT Agents | R | `ngsi:read` | Reads |
| `list_device_attributes` | IoT Agents | R | `ngsi:read` | Reads |
| `diagnose_device` | IoT Agents | R | `ngsi:read` | Reads |
| `list_device_mappings` | IoT Agents | R | `ngsi:read` | – |
| `plan_query` | Planning | R | `ngsi:read` | – |
| `get_query_cache_stats` | Planning | R | `ngsi:read` | – |
| `traverse_relationship_graph` | Semantic graph | R | `ngsi:read` | Reads |
| `get_asset_hierarchy` | Semantic graph | R | `ngsi:read` | Reads |
| `normalize_entity_provenance` | Semantic graph | R | `ngsi:read` | Reads |
| `validate_sdm_entity` | Smart Data Models | R | `sdm:read` | – |
| `assist_semantic_query` | Smart Data Models | R | `ngsi:read` | – |
| `preview_change_plan` | Change control | R | `ngsi:read` | Reads |
| `verify_change_outcome` | Change control | R | `ngsi:read` | Reads |

¹ `ngsi:write` while the installation switch *Require `ngsi:write` scope* is on (default). Otherwise `ngsi:read`. All write tools also need an `operator` role or higher (when the caller has an organization role) and, by default, a human approval.

| Resource | URI | Content |
|---|---|---|
| `smart_data_models_catalog` | `sdm://models` | The bundled offline Smart Data Models catalog |
| `smart_data_model_detail` | `sdm://models/{model_name}` | Reference metadata of one model (for example `sdm://models/WeatherObserved`) |
| `broker_notification_events` | `events://brokers/{broker_id}` | The 20 most recent push notifications from a broker (`all` for every broker). Clients can subscribe to be notified of updates |

---

## Discovery

### `list_brokers`
Lists the broker connections of the caller's workspace: ID, display name, vendor, enabled, version, allowed tenants and last probe result.
*Parameters:* none.
*Example prompt:* "Which FIWARE brokers can you access?"

### `get_broker_capabilities`
Returns the verified capability matrix of a broker.
*Parameters:* `broker_id`; `refresh` (bool, default `false`) probes the broker live.
*Example prompt:* "Does broker scorpio-prod support temporal aggregation and scopeQ? Re-probe it."

## Reading

### `list_entity_types`
Lists entity types in a broker.
*Parameters:* `broker_id`, `tenant`, `keyword` (filter), `limit` (1–100, default 50).
*Example prompt:* "List all entity types on orion-ld that contain 'Parking'."

### `get_entity_type_info`
Returns attribute details of a type and its Smart Data Model grounding.
*Parameters:* `broker_id`, `type_name`, `tenant`.
*Example prompt:* "Explain the attributes of the type WeatherObserved on stellio."

### `list_entity_attributes`
Lists attributes present in a broker.
*Parameters:* `broker_id`, `tenant`, `keyword`, `limit` (1–100, default 50).
*Example prompt:* "Which attributes on orion-ld mention temperature?"

### `get_entity`
Retrieves one entity by ID.
*Parameters:* `broker_id`, `entity_id`, `tenant`, `pick` / `omit` (attribute lists), `projection` (`concise` default, `keyValues`, `normalized`, `geojson`).
*Example prompt:* "Show urn:ngsi-ld:WeatherObserved:Berlin-01 as keyValues, only temperature and location."

### `query_entities`
Queries entities with filters and pagination.
*Parameters:* `broker_id`, `tenant`, `entity_type`, `id_pattern`, `q`, `scope_q`, `georel` + `geometry` + `coordinates` (all three together; coordinates as a GeoJSON array or JSON string), `pick`, `omit`, `projection`, `limit` (1–100, default 20), `offset`.
*Returns:* `entities`, `returned_count`, `total_count`, `has_more`, `truncated`, `truncation_reason`.
*Example prompt:* "Find WeatherObserved entities within 2 km of longitude 13.405, latitude 52.52 where temperature > 25."

## Temporal

### `query_temporal_entities`
Queries the history of entities through the NGSI-LD Temporal API (Scorpio, Stellio) or QuantumLeap (Orion v2 connections with a temporal base URL).
*Parameters:* `broker_id`, `tenant`, `entity_id`, `entity_type`, `id_pattern`, `attrs`, `q`, `scope_q`, geo parameters, `timerel` (`before`/`after`/`between`), `time_at`, `end_time_at`, `timeproperty`, `last_n` (1–1000), `aggr_methods` (`totalCount`, `distinctCount`, `sum`, `avg`, `min`, `max`, `stddev`, `sumsq`), `aggr_period_duration` (e.g. `PT1H`), `limit`, `offset`.
*Example prompt:* "Give me the hourly average temperature of sensor urn:ngsi-ld:WeatherObserved:Berlin-01 since yesterday 08:00 UTC."

## Subscriptions

### `list_subscriptions`
Lists the broker's subscriptions, with notification credentials redacted.
*Parameters:* `broker_id`, `tenant`, `limit` (1–100, default 20), `offset`.
*Example prompt:* "Which subscriptions exist on orion-ld and where do they notify?"

### `get_subscription`
Retrieves one subscription, with endpoint tokens redacted.
*Parameters:* `broker_id`, `subscription_id`, `tenant`.
*Example prompt:* "Show the details of subscription urn:ngsi-ld:Subscription:42."

## Events

### `get_recent_broker_events`
Returns push notifications the server has received from brokers. The response includes `delivery_mode` and the matching resource URI to subscribe to.
*Parameters (all optional):* `broker_id`, `subscription_id`, `tenant`, `entity_id`, `entity_type`, `since` (ISO 8601), `limit` (1–100, default 20).
*Example prompt:* "What changed on orion-ld in the last 15 minutes?"

## Writes

All write tools take `confirm` (bool) and `approval_id` (string). Set `confirm=true`. With approvals required (the default), the first call returns `APPROVAL_REQUIRED` with an `approval_id`. After a human approves it, repeat the identical call with that `approval_id`. See [Governed writes](features.md#governed-writes).

### `upsert_entity`
Creates or updates an entity.
*Parameters:* `broker_id`, `entity` (JSON with `id` and `type`), `tenant`, `context_urls` (max. 20, must be allowlisted), `confirm`, `approval_id`.
*Example prompt:* "Create a WeatherObserved entity urn:ngsi-ld:WeatherObserved:Test-01 with temperature 21.5 on orion-ld. Preview it first."

### `patch_entity`
Updates selected attributes of an existing entity.
*Parameters:* `broker_id`, `entity_id`, `attributes` (JSON), `tenant`, `context_urls`, `confirm`, `approval_id`.
*Example prompt:* "Set the status of urn:ngsi-ld:ParkingSpot:12 to 'occupied'."

### `delete_entity`
Deletes an entity. **Destructive.**
*Parameters:* `broker_id`, `entity_id`, `tenant`, `confirm`, `approval_id`.
*Example prompt:* "Delete the test entity urn:ngsi-ld:WeatherObserved:Test-01 from orion-ld."

### `create_subscription`
Creates an NGSI subscription.
*Parameters:* `broker_id`, `subscription` (payload), `tenant`, `context_urls`, `confirm`, `approval_id`.
*Example prompt:* "Subscribe to changes of temperature on all WeatherObserved entities and notify https://mcp.example.eu/webhooks/brokers/orion-ld."

### `delete_subscription`
Deletes a subscription. **Destructive.**
*Parameters:* `broker_id`, `subscription_id`, `tenant`, `confirm`, `approval_id`.
*Example prompt:* "Remove subscription urn:ngsi-ld:Subscription:42."

## IoT Agents

### `list_iot_agents`
Lists the registered IoT Agents (ID, protocol, linked broker, tenants, status).
*Parameters:* none.
*Example prompt:* "Which IoT Agents are configured?"

### `get_iot_agent`
Returns an agent's profile, configuration metadata and stored capabilities.
*Parameters:* `agent_id`.

### `get_iot_agent_health`
Probes the agent's northbound `/iot/about` endpoint live.
*Parameters:* `agent_id`.
*Example prompt:* "Is the JSON IoT Agent healthy and which version is it running?"

### `get_iot_agent_capabilities`
Probes and returns the agent's measured northbound API capabilities.
*Parameters:* `agent_id`.

### `list_registered_devices`
Lists devices registered in an agent, with API keys and secrets redacted.
*Parameters:* `agent_id`, `tenant`, `limit` (1–100, default 50), `offset`.
*Example prompt:* "List the first 20 devices registered in iota-json."

### `get_device_details`
Returns the full normalized registration of a device.
*Parameters:* `agent_id`, `device_id`, `tenant`.

### `get_device_registration`
Returns provisioning metadata: entity name and type, protocol, transport, time zone, explicit attributes and NGSI version.
*Parameters:* `agent_id`, `device_id`, `tenant`.

### `get_device_entity_mapping`
Resolves the link between a device, stored asset mappings and its live twin entity in the broker.
*Parameters:* `agent_id`, `device_id`, `tenant`.

### `list_device_attributes`
Compares the attributes configured on a device (active, lazy, command and static) with those observed in the broker.
*Parameters:* `agent_id`, `device_id`, `tenant`.

### `diagnose_device`
Runs non-destructive ingestion diagnostics. Directly observed evidence is kept separate from inferred hints.
*Parameters:* `agent_id`, `device_id`, `tenant`, `stale_threshold_seconds` (60–604800, default 3600).
*Example prompt:* "Device sensor-17 stopped reporting. Diagnose why."

### `list_device_mappings`
Lists explicit device-to-asset/twin mappings.
*Parameters (optional):* `agent_id`, `asset_id`, `entity_id`, `limit` (1–200, default 100).

## Planning and cache

### `plan_query`
Builds a deterministic, capability-checked execution plan without executing it.
*Parameters:* `operation` (`entity` default or `temporal`), `broker_ids` (max. 10), `entity_type`, `entity_id`, `id_pattern`, `q`, geo parameters, `scope_q`, `pick`, `omit`, `projection` (default `keyValues`), `tenant`, `timerel` (default `after`), `time_at`, `end_time_at`, `aggr_methods`, `aggr_period_duration`.
*Example prompt:* "Plan how you would get daily maximum temperatures for all WeatherObserved entities on my brokers. Don't run it yet."

### `get_query_cache_stats`
Shows hit/miss, eviction and invalidation counters of the workspace's query cache.
*Parameters:* none.

## Semantic graph

### `traverse_relationship_graph`
Traverses digital-twin relationships starting from an entity, with cycle detection, hierarchy classification and provenance.
*Parameters:* `broker_id`, `root_entity_id`, `tenant`, `max_depth` (1–4, default 2), `max_nodes` (1–50, default 25), `relationship_filter`, `include_reverse` (default `false`), `reverse_relationships`.
*Example prompt:* "Starting at urn:ngsi-ld:Building:HQ, show everything connected within two hops."

### `get_asset_hierarchy`
Resolves a Site → Building → Line → Machine → Asset → Device hierarchy from relationships and device mappings.
*Parameters:* `broker_id`, `root_entity_id`, `tenant`, `max_depth` (1–4, default 3), `max_nodes` (1–50, default 40).

### `normalize_entity_provenance`
Returns normalized provenance for an entity (broker, vendor, tenant, `observedAt`/`modifiedAt`, linked IoT devices). Nothing is invented.
*Parameters:* `broker_id`, `entity_id`, `tenant`.
*Example prompt:* "Where does the temperature value of urn:ngsi-ld:WeatherObserved:Berlin-01 come from, and how fresh is it?"

## Smart Data Models

### `validate_sdm_entity`
Validates an entity payload and its `@context` IRIs against the bundled offline Smart Data Models.
*Parameters:* `entity` (JSON), `model_name` (optional).
*Scope:* `sdm:read`.
*Example prompt:* "Check whether this JSON is a valid AirQualityObserved entity."

### `assist_semantic_query`
Compiles structured filters into valid `q` syntax and checks attribute names against the model.
*Parameters:* `clauses` (1–10 objects `{"attribute": …, "operator": …, "value": …}`; operator `eq` (default), `ne`, `gt`, `gte`, `lt`, `lte` or `match`), `model_name`, `vendor` (default `orion-ld`; also `scorpio`, `stellio`, `orion-v2`).
*Example prompt:* "Build a query for PM2.5 above 25 and PM10 above 50 for Orion v2."

## Change control

### `preview_change_plan`
Dry run before a write. It reads the live entity and returns whether it exists, the added and modified attributes, the payload SHA-256 (the hash the approval will be bound to, for writes without `context_urls`), whether approval is required and a compensation plan (a rollback patch or "delete created entity").
*Parameters:* `broker_id`, `operation_type` (`upsert_entity` or `patch_entity`), `target_id`, `proposed_payload`, `tenant`.
*Example prompt:* "Before changing anything, preview setting temperature to 30 on urn:ngsi-ld:WeatherObserved:Test-01."

### `verify_change_outcome`
After a write, compares the live entity (keyValues) with the expected attribute values and reports mismatches.
*Parameters:* `broker_id`, `entity_id`, `expected_attributes` (JSON), `tenant`.
*Example prompt:* "Verify that the patch was applied."
