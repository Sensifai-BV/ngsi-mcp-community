# Betrieb

[English](../en/operations.md) | **Deutsch** | [Français](../fr/operations.md)

## Health und Readiness

| Endpunkt | Zweck | Antwort |
|---|---|---|
| `GET /healthz` | Liveness: Der Prozess bedient Anfragen | `200 {"status": "ok"}` |
| `GET /readyz` | Readiness: Die Abhängigkeiten sind nutzbar | `200` mit `{"status": "ok", "checks": [...]}` oder `503` mit `"status": "unavailable"`, wenn eine kritische Prüfung fehlschlägt |

`/readyz` führt `SELECT 1` gegen PostgreSQL aus. Diese Prüfung ist kritisch: Ist die Datenbank nicht erreichbar, antwortet der Endpunkt mit `503` und dem Detail `database_unreachable`. Ohne `DATABASE_URL` meldet die Datenbankprüfung `in-memory mode` und ist nicht kritisch. Die Antwort kann außerdem nicht kritische, rein informative Prüfungen enthalten.

Der `HEALTHCHECK` des Container-Images ruft `/healthz` auf. Das Helm-Chart verwendet `/healthz` für Liveness und `/readyz` für Readiness, die Compose-Datei prüft `/readyz`.

## Metriken (Prometheus)

`GET /metrics` liefert das Prometheus-Textformat. **Der Endpunkt ist nicht authentifiziert.** Schränken Sie ihn am Proxy oder per NetworkPolicy ein.

| Metrik | Typ | Labels | Bedeutung |
|---|---|---|---|
| `contextbridge_mcp_requests_total` | counter | `action`, `decision`, `error_code` | Werkzeugaufrufe und administrative Aktionen nach Ergebnis (`ALLOW`, `DENY`, `ERROR`, `PENDING_APPROVAL`) |
| `contextbridge_mcp_request_duration_ms_sum` / `_count` | counter | `action` | Gesamtlatenz und Anzahl, für Durchschnittswerte |
| `contextbridge_broker_requests_total` | counter | `vendor`, `status_code` | Ausgehende Aufrufe an Broker und IoT Agents (`status_code="0"` bedeutet keine Antwort) |
| `contextbridge_event_bus_published_total` | counter | `kind` | Auf dem persistenten Event-Bus veröffentlichte Ereignisse |
| `contextbridge_auth_checks_total` | counter | `surface`, `outcome` | Authentifizierungsprüfungen (zum Beispiel `surface="mcp_oauth2"` oder `"webhook"`, `outcome="allow"`/`"deny"`) |

Die Labels sind begrenzt, um die Kardinalität niedrig zu halten. `deploy/observability/` enthält fertige Prometheus-Alarmregeln (`prometheus-alerts.yaml`), ein Grafana-Dashboard (`grafana-dashboard.json`) und eine Konfiguration für den OpenTelemetry Collector (`otel-collector-config.yaml`).

## OpenTelemetry

Setzen Sie `OTEL_EXPORTER_OTLP_ENDPOINT` auf die Basis-URL eines OTLP/HTTP-Empfängers (zum Beispiel `http://otel-collector:4318`). Der Server exportiert dann:

- **Traces** an `<endpoint>/v1/traces`: Spans für HTTP-Anfragen (mit begrenzten Routennamen wie `/mcp` oder `/api/v1/connections`), Service-Aufrufe, Token-Prüfung und ausgehende Broker-Aufrufe (httpx-Instrumentierung).
- **Metriken** an `<endpoint>/v1/metrics`.

Der Export erfolgt per OTLP über HTTP mit JSON-Bodys, läuft im Hintergrund und blockiert oder verhindert niemals eine Anfrage. `OTEL_SERVICE_NAME` (Standard `sensifai-ngsi-mcp`) setzt `service.name`. Audit-Einträge enthalten die Trace-ID, sodass Sie von einem Audit-Eintrag direkt zum zugehörigen Trace springen können.

## Logs

- Strukturierte **JSON-Zeilen auf stderr** (stdout bleibt für das MCP-STDIO-Protokoll frei). Erfassen Sie sie mit dem Log-Treiber Ihrer Container-Umgebung.
- Das Level wird über `LOG_LEVEL` gesetzt (`DEBUG`, `INFO`, `WARNING`, `ERROR`).
- Sensible Schlüssel (`authorization`, `token`, `access_token`, `id_token`, `refresh_token`, `client_secret`, `secret`, `password`, `cookie`, `api_key`, `x-api-key` und weitere) werden durch `[REDACTED]` ersetzt.
- Jeder Audit-Eintrag wird zusätzlich als Log-Ereignis geschrieben, sodass Ihre Log-Pipeline eine zweite Kopie des Audit-Trails enthält.

## Datensicherung

Der gesamte Zustand liegt in PostgreSQL: Organisationen, Mitglieder, Workspaces, Broker- und IoT-Agent-Verbindungen (ohne Zugangsdaten), Berechtigungen, Freigaben, Audit-Einträge, Broker-Ereignisse, der Event-Bus, Gerätezuordnungen und Konsolensitzungen. Broker-Zugangsdaten liegen in Ihrer Umgebung oder Ihrem Secret Manager; sichern Sie diese separat.

```bash
# Logische Sicherung
pg_dump --format=custom --file=ngsi-mcp-$(date +%F).dump "$PG_CONN"

# In eine leere Datenbank wiederherstellen, dann dieselbe oder eine neuere Version starten
pg_restore --clean --if-exists --dbname="$PG_CONN" ngsi-mcp-2026-12-06.dump
```

`$PG_CONN` ist ein libpq-Connection-String (`postgresql://user:pass@host:5432/contextbridge`, ohne `+asyncpg`). Mit Docker Compose können Sie `pg_dump` im Service `postgres` ausführen oder das Volume `pg_data` bei gestoppter Datenbank sichern.

## Upgrades

1. Lesen Sie die Release Notes.
2. Sichern Sie die Datenbank.
3. Bauen oder laden Sie das neue Image.
4. Führen Sie die Migrationen mit dem **neuen** Image aus: `alembic upgrade head` (siehe [Installation → Datenbank und Migrationen](installation.md#datenbank-und-migrationen)). Mit Compose übernimmt das der Service `migrate` automatisch, bevor `app` startet: `docker compose up -d --build`.
5. Starten Sie die Anwendung neu bzw. rollen Sie sie aus (`helm upgrade …`).
6. Prüfen Sie `/readyz`, das Audit-Log und die Metriken.

Migrationen sind nur für die Vorwärtsrichtung ausgelegt. Für ein Rollback stellen Sie die Sicherung aus Schritt 2 wieder her und deployen das vorherige Image.

## Aufbewahrung des Audit-Logs

- Für jede Organisation ist eine Aufbewahrungsfrist für das Audit-Log hinterlegt. In der Community Edition beträgt sie **30 Tage**.
- Die aktuelle Version löscht alte Audit-Einträge **nicht** automatisch, und die Einstellung `AUDIT_RETENTION_DAYS` wird noch nicht angewendet. Löschen Sie alte Einträge gemäß Ihren Richtlinien, zum Beispiel mit einem zeitgesteuerten Job:

  ```sql
  DELETE FROM audit_events WHERE occurred_at < now() - interval '30 days';
  ```

  Broker-Benachrichtigungen (`broker_notification_events`, Spalte `received_at`) und abgelaufene Konsolensitzungen (`dashboard_sessions`, Spalte `expires_at`) lassen sich auf dieselbe Weise bereinigen.
- Die Seite **Prüfprotokoll** zeigt die neuesten Einträge des aktuellen Workspace. Der Export des Audit-Logs (CSV/JSON) ist eine Funktion der Business Edition. In der Community Edition können Sie die Tabelle `audit_events` direkt abfragen oder die JSON-Logs nutzen.

## Event-Bus und Dead Letters

Broker-Benachrichtigungen werden über einen persistenten Event-Bus in PostgreSQL zugestellt. Eine Zustellung, die 5-mal fehlschlägt (mit exponentiellem Back-off von bis zu 5 Minuten), wird in eine Dead-Letter-Queue verschoben. Administratoren können Dead Letters auflisten (`GET /api/v1/events/dead-letter`) und erneut zustellen (`POST /api/v1/events/dead-letter/{event_id}/replay`).

## Hinweise zur Kapazität

- `DATABASE_POOL_SIZE` (Standard 5) gilt je Prozess. Bemessen Sie `max_connections` in PostgreSQL für alle Replikate und den Migrations-Job.
- Der Abfrage-Cache liegt je Prozess im Arbeitsspeicher (256 Einträge, TTL 15 Sekunden).
- MCP-Streamable-HTTP-Sitzungen werden im Arbeitsspeicher eines Prozesses gehalten. Verwenden Sie Sticky Sessions, wenn Sie mehrere Replikate betreiben (siehe [Installation](installation.md#kubernetes-mit-helm)).
