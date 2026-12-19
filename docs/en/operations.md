# Operations

**English** | [Deutsch](../de/operations.md) | [Français](../fr/operations.md)

## Health and readiness

| Endpoint | Purpose | Response |
|---|---|---|
| `GET /healthz` | Liveness: the process is serving | `200 {"status": "ok"}` |
| `GET /readyz` | Readiness: dependencies are usable | `200` with `{"status": "ok", "checks": [...]}`, or `503` with `"status": "unavailable"` when a critical check fails |

`/readyz` runs `SELECT 1` against PostgreSQL. That check is critical: if the database is unreachable, the endpoint answers `503` with detail `database_unreachable`. Without `DATABASE_URL` the database check reports `in-memory mode` and is not critical. The response may also list non-critical informational checks.

The container image's `HEALTHCHECK` calls `/healthz`. The Helm chart uses `/healthz` for liveness and `/readyz` for readiness, and the Compose file checks `/readyz`.

## Metrics (Prometheus)

`GET /metrics` returns Prometheus text format. **It has no authentication.** Restrict it at the proxy or with the NetworkPolicy.

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `contextbridge_mcp_requests_total` | counter | `action`, `decision`, `error_code` | Tool calls and administrative actions by outcome (`ALLOW`, `DENY`, `ERROR`, `PENDING_APPROVAL`) |
| `contextbridge_mcp_request_duration_ms_sum` / `_count` | counter | `action` | Total latency and count, for averages |
| `contextbridge_broker_requests_total` | counter | `vendor`, `status_code` | Outbound calls to brokers and IoT Agents (`status_code="0"` means no response) |
| `contextbridge_event_bus_published_total` | counter | `kind` | Events published on the durable event bus |
| `contextbridge_auth_checks_total` | counter | `surface`, `outcome` | Authentication checks (for example `surface="mcp_oauth2"` or `"webhook"`, `outcome="allow"`/`"deny"`) |

Labels are bounded to keep cardinality low. `deploy/observability/` contains ready-made Prometheus alert rules (`prometheus-alerts.yaml`), a Grafana dashboard (`grafana-dashboard.json`) and an OpenTelemetry Collector configuration (`otel-collector-config.yaml`).

## OpenTelemetry

Set `OTEL_EXPORTER_OTLP_ENDPOINT` to the base URL of an OTLP/HTTP receiver (for example `http://otel-collector:4318`). The server then exports:

- **Traces** to `<endpoint>/v1/traces`: spans for HTTP requests (with bounded route names such as `/mcp` or `/api/v1/connections`), service calls, token verification and outbound broker calls (httpx instrumentation).
- **Metrics** to `<endpoint>/v1/metrics`.

Export uses OTLP over HTTP with JSON bodies, runs in the background and never blocks or fails a request. `OTEL_SERVICE_NAME` (default `sensifai-ngsi-mcp`) sets `service.name`. Audit records carry the trace ID, so you can jump from an audit entry to its trace.

## Logs

- Structured **JSON lines on stderr** (stdout stays free for the MCP STDIO protocol). Collect them with your container log driver.
- Level set by `LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING`, `ERROR`).
- Sensitive keys (`authorization`, `token`, `access_token`, `id_token`, `refresh_token`, `client_secret`, `secret`, `password`, `cookie`, `api_key`, `x-api-key` and others) are replaced with `[REDACTED]`.
- Each audit record is also written as a log event, so your log pipeline holds a second copy of the audit trail.

## Backups

All state lives in PostgreSQL: organizations, members, workspaces, broker and IoT Agent connections (without credentials), permissions, approvals, audit records, broker events, the event bus, device mappings and console sessions. Broker credentials live in your environment or secret manager, so back those up separately.

```bash
# Logical backup
pg_dump --format=custom --file=ngsi-mcp-$(date +%F).dump "$PG_CONN"

# Restore into an empty database, then start the same or a newer version
pg_restore --clean --if-exists --dbname="$PG_CONN" ngsi-mcp-2026-12-06.dump
```

`$PG_CONN` is a libpq connection string (`postgresql://user:pass@host:5432/contextbridge`, without `+asyncpg`). With Docker Compose, you can run `pg_dump` inside the `postgres` service, or back up the `pg_data` volume while the database is stopped.

## Upgrades

1. Read the release notes.
2. Back up the database.
3. Build or pull the new image.
4. Run the migrations with the **new** image: `alembic upgrade head` (see [Installation → Database and migrations](installation.md#database-and-migrations)). With Compose, the `migrate` service does this automatically before `app` starts: `docker compose up -d --build`.
5. Restart or roll out the application (`helm upgrade …`).
6. Check `/readyz`, the audit log and the metrics.

Migrations are written to run forward. To roll back, restore the backup from step 2 and deploy the previous image.

## Audit retention

- Each organization records an audit retention period. In the Community Edition it is **30 days**.
- The current version does **not** delete old audit records automatically, and the `AUDIT_RETENTION_DAYS` setting is not applied yet. Purge old records according to your policy, for example with a scheduled job:

  ```sql
  DELETE FROM audit_events WHERE occurred_at < now() - interval '30 days';
  ```

  Broker notifications (`broker_notification_events`, column `received_at`) and expired console sessions (`dashboard_sessions`, column `expires_at`) can be cleaned up the same way.
- The **Audit Log** page shows the most recent records of the current workspace. Exporting the audit log (CSV/JSON) is a Business Edition feature. In the Community Edition you can query the `audit_events` table directly or use the JSON logs.

## Event bus and dead letters

Broker notifications are delivered through a durable event bus in PostgreSQL. A delivery that fails 5 times (with exponential back-off of up to 5 minutes) moves to a dead-letter queue. Administrators can list dead letters (`GET /api/v1/events/dead-letter`) and replay them (`POST /api/v1/events/dead-letter/{event_id}/replay`).

## Capacity notes

- `DATABASE_POOL_SIZE` (default 5) is per process. Size PostgreSQL `max_connections` for every replica and the migration job.
- The query cache is in memory per process (256 entries, 15-second TTL).
- MCP Streamable HTTP sessions are kept in the memory of a process. Use sticky sessions when you run several replicas (see [Installation](installation.md#kubernetes-with-helm)).
