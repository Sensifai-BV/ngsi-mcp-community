# Funktionen

[English](../en/features.md) | **Deutsch** | [Français](../fr/features.md)

Alles auf dieser Seite ist in der Community Edition enthalten. Funktionen, die nur die Business Edition bietet, finden Sie unter [Editionen](editions.md).

## Broker und Protokolle

- **NGSI-LD-Broker:** FIWARE Orion-LD (`orion-ld`), Scorpio (`scorpio`) und Stellio (`stellio`), jeweils mit eigenem Adapter für herstellerspezifische Unterschiede.
- **NGSI-v2:** FIWARE Orion (`orion-v2`). Zeitreihen stammen aus **QuantumLeap**, wenn für die Verbindung eine *Temporal-Basis-URL* hinterlegt ist.
- **Ermittlung der Fähigkeiten:** **Verbindung testen** in der Konsole oder `get_broker_capabilities` mit `refresh=true` prüft den Broker und hinterlegt seine Version sowie eine Fähigkeitsmatrix: Spezifikationsstand, Formate concise und keyValues, `pick`/`omit`, Geo-Abfragen, `scopeQ`, LanguageProperty, JsonProperty, Temporal API, Auflistung von Attributen, Count-Header, Source Identity und maximale Seitengröße. Unbekannte Fähigkeiten werden nie als unterstützt angenommen.
- **Broker-Zugangsdaten** werden ausschließlich als [Secret-Referenzen](security.md#secret-referenzen) (`env://` oder `bearer-env://`) gespeichert und zum Zeitpunkt des Aufrufs aus der Umgebung des Servers aufgelöst.
- **Mandanten:** Für jede Verbindung lassen sich die erlaubten NGSI-LD-Tenants bzw. FIWARE-Services festlegen. Aufrufer können über Token-Claims zusätzlich eingeschränkt werden.
- **Allowlist für JSON-LD-`@context`** je Verbindung (standardmäßig der ETSI-NGSI-LD-Core-Context v1.9).
- Community Edition: bis zu **3 Broker-Verbindungen** je Installation.

## Kontextdaten lesen

- Broker, Entitätstypen und Attribute ermitteln (`list_brokers`, `list_entity_types`, `list_entity_attributes`).
- Typdetails auf Basis der Smart Data Models (`get_entity_type_info`).
- Einzelne Entitäten lesen und begrenzte Abfragen ausführen (`get_entity`, `query_entities`):
  - Filter nach Typ, ID-Muster, NGSI-Abfragesprache (`q`) und `scopeQ`;
  - Geo-Abfragen (`georel`, `geometry`, `coordinates` als GeoJSON). Längen- und Breitengrade werden validiert;
  - Projektion: `concise` (Standard), `keyValues`, `normalized` oder `geojson`, dazu `pick`/`omit`;
  - Paginierung mit `limit` (max. 100) und `offset`. Antworten enthalten `total_count`, `has_more` und die Angabe, ob das Ergebnis gekürzt wurde (das Antwortbudget beträgt 256 KiB).
- Subscriptions mit geschwärzten Zugangsdaten für Benachrichtigungen einsehen (`list_subscriptions`, `get_subscription`).

## Zeitbezogene Daten

- `query_temporal_entities` führt Abfragen über die NGSI-LD Temporal API auf Brokern aus, die sie unterstützen (Scorpio, Stellio). Für Orion-v2-Verbindungen wird die konfigurierte QuantumLeap-Instanz verwendet.
- Zeitfilter `timerel` (`before`, `after`, `between`), `time_at`, `end_time_at`, `timeproperty` und `last_n`.
- Aggregationen `totalCount`, `distinctCount`, `sum`, `avg`, `min`, `max`, `stddev` und `sumsq` mit `aggr_period_duration` (ISO 8601, z. B. `PT1H`). QuantumLeap unterstützt eine Teilmenge.
- Gesteuert über den Installationsschalter **Zeitbezogenes Lesen** und den Broker-Schalter **Zeitbezogen**. In der Community Edition enthalten.

## Broker-Ereignisse (Push-Benachrichtigungen)

- Broker liefern Subscription-Benachrichtigungen an
  `POST /webhooks/brokers/{broker_id}` (Standard-Workspace) oder
  `POST /webhooks/installations/{installation_id}/brokers/{broker_id}`.
- Jede Anfrage muss das gemeinsame Secret in `X-ContextBridge-Webhook-Secret` (oder `Authorization: Bearer …`) mitführen. Das Secret stammt aus der *Webhook-Secret-Referenz* des Brokers oder, falls diese nicht gesetzt ist, aus `BROKER_WEBHOOK_SECRET`. Der Vergleich erfolgt in konstanter Zeit.
- Nutzdaten über 256 KiB werden abgelehnt. Der Tenant-Header (`NGSILD-Tenant` oder `Fiware-Service`) muss einem der erlaubten Mandanten des Brokers entsprechen.
- Benachrichtigungen werden in PostgreSQL gespeichert und über einen persistenten Event-Bus veröffentlicht (Outbox, Consumer-Checkpoints, Dead-Letter-Queue nach 5 fehlgeschlagenen Versuchen mit exponentiellem Back-off). Sie invalidieren zwischengespeicherte Abfrageergebnisse für diesen Broker.
- KI-Clients lesen Ereignisse mit dem Werkzeug `get_recent_broker_events` oder abonnieren die MCP-Ressource `events://brokers/{broker_id}` (`events://brokers/all` für alle Broker) und werden benachrichtigt, sobald neue Ereignisse eintreffen.
- Gesteuert über den Installationsschalter **Broker-Push-Ereignisse**. In der Community Edition enthalten.

Damit ein Broker Ereignisse an den Server sendet, legen Sie auf dem Broker eine Subscription an, deren Benachrichtigungs-Endpunkt die Webhook-URL ist und deren Benachrichtigungs-Header das Secret enthalten. Bei NGSI-LD tragen Sie den Header in `notification.endpoint.receiverInfo` ein, bei NGSI-v2 in `notification.httpCustom.headers`.

## Kontrollierte Schreibzugriffe

Schreibzugriffe sind standardmäßig deaktiviert. Mehrere voneinander unabhängige Prüfstufen müssen eine Schreiboperation zulassen:

1. **Installationsschalter** (Konsole → **Zugriff & Mandanten**, nur Administratoren):

   | Schalter | Standard | Steuert |
   |---|---|---|
   | Lesen | an | Lesen von Entitäten, Typen, Attributen, Geräten und Graphen |
   | Zeitbezogenes Lesen | an | `query_temporal_entities` |
   | Subscriptions lesen | an | `list_subscriptions`, `get_subscription` |
   | Broker-Push-Ereignisse | an | Webhooks und `get_recent_broker_events` |
   | Entitäten schreiben | **aus** | `upsert_entity`, `patch_entity` |
   | Entitäten löschen | **aus** | `delete_entity` |
   | Subscriptions schreiben | **aus** | `create_subscription`, `delete_subscription` |
   | Freigabe für Schreibzugriffe erforderlich | **an** | Menschliche Freigabe für jede Schreiboperation (siehe unten) |
   | Scope `ngsi:write` erforderlich | **an** | Schreibwerkzeuge benötigen den Scope `ngsi:write` (andernfalls genügt `ngsi:read`) |

2. **Broker-Schalter** (Konsole → Verbindung, nur Administratoren): **Aktiviert**, **Schreiben**, **Löschen**, **Subscriptions schreiben** und **Zeitbezogen**. Bei einer neuen Verbindung sind alle Schreib-Schalter deaktiviert.
3. **Rolle:** Aufrufer mit einer Organisationsrolle müssen mindestens `operator` sein. **Viewer können niemals schreiben**, selbst wenn ihr Token `ngsi:write` enthält.
4. **Scope** `ngsi:write` (siehe oben), **Mandanten**-Autorisierung und die **`@context`-Allowlist** für `context_urls`.
5. **Menschliche Freigabe** (`Freigabe für Schreibzugriffe erforderlich`, standardmäßig aktiviert):
   1. Der Agent ruft ein Schreibwerkzeug mit `confirm=true` auf. Bevor irgendetwas geschrieben wird, legt der Server eine ausstehende Freigabe an und antwortet mit `APPROVAL_REQUIRED`, einer `approval_id`, dem `payload_sha256` und `expires_at`. Der SHA-256-Hash umfasst Operation, Broker, Mandant, Ziel-ID, Nutzdaten und `@context`-URLs.
   2. Eine Person mit der Rolle `approver`, `admin` oder `owner` gibt die Anfrage in der Konsole frei oder lehnt sie ab (ausstehende Anfragen erscheinen auf den Seiten **Übersicht** und **Zugriff & Mandanten**). Die REST-API bietet dasselbe über `POST /api/v1/approvals/{approval_id}/approve` bzw. `/reject`. In der Community Edition dürfen Antragsteller mit einer freigabeberechtigten Rolle ihre eigenen Anfragen freigeben.
   3. Der Agent wiederholt **exakt denselben Aufruf** mit `approval_id`. Der Server berechnet den Hash neu und prüft, ob er übereinstimmt, ob der Aufrufer der ursprüngliche Antragsteller ist und ob die Anfrage freigegeben wurde. Erst dann führt er die Schreiboperation aus. Eine Freigabe kann nur einmal verwendet werden und verfällt 10 Minuten nach ihrer Erstellung. Geänderte Nutzdaten erfordern eine neue Freigabe.

   `confirm=true` bekundet die Absicht des Agenten, autorisiert für sich allein aber niemals eine Schreiboperation.
6. **Vor und nach der Schreiboperation:** `preview_change_plan` zeigt einen Probelauf (ob die Entität existiert, hinzugefügte und geänderte Attribute, den Hash der Nutzdaten und einen Rollback-Patch), und `verify_change_outcome` vergleicht die Live-Entität anschließend mit den erwarteten Werten.

Jeder Schreibversuch wird mit seiner Entscheidung (`ALLOW`, `DENY`, `ERROR` oder `PENDING_APPROVAL`) im Audit-Log festgehalten. Bei Erfolg wird die freigebende Person protokolliert.

## IoT Agents

- FIWARE IoT Agents (Protokolle `json`, `ul`, `lwm2m`, `lorawan`, `opcua`) in der Konsole registrieren, optional verknüpft mit einer Broker-Verbindung. Community Edition: **1 IoT Agent**.
- Rein lesende Werkzeuge: Agentenprofil, aktueller Zustand (`/iot/about`), gemessene Fähigkeiten, registrierte Geräte (API-Schlüssel und Secrets geschwärzt), Gerätedetails und Provisionierungsdaten, konfigurierte im Vergleich zu beobachteten Attributen sowie die Verknüpfung zwischen Gerät und Broker-Entität.
- `diagnose_device` führt nicht-destruktive Diagnosen der Datenaufnahme durch. Es trennt direkt beobachtete Befunde (zum Beispiel ein veraltetes `observedAt`) von abgeleiteten Hinweisen auf die Ursache.
- **Gerätezuordnungen** verknüpfen Geräte mit Assets und Zwillingsentitäten (von Administratoren über Konsole/API verwaltet, gelesen mit `list_device_mappings`).

## Semantischer Graph und Smart Data Models

- `traverse_relationship_graph`: begrenzte Traversierung der Beziehungen digitaler Zwillinge (Tiefe bis 4, bis zu 50 Knoten) mit Zykluserkennung, optionaler Rückwärtssuche und Herkunftsangaben.
- `get_asset_hierarchy`: Hierarchien Site → Building → Line → Machine → Asset → Device, gebildet aus Beziehungen und Gerätezuordnungen.
- `normalize_entity_provenance`: woher ein Wert stammt (Broker, Vendor, Mandant, `observedAt`/`modifiedAt`, verknüpfte Geräte), ohne erfundene Werte.
- **Offline-Katalog der Smart Data Models** (ohne Netzwerkzugriff): WeatherObserved, AirQualityObserved, WaterQualityObserved, Device, Building, Site, ProductionLine und Machine. Er wird als MCP-Ressourcen `sdm://models` und `sdm://models/{model_name}` bereitgestellt.
- `validate_sdm_entity` validiert eine Entität und ihren `@context` gegen die mitgelieferten Schemas (erfordert `sdm:read`).
- `assist_semantic_query` übersetzt strukturierte Filter (`eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `match`) in gültige `q`-Syntax für NGSI-LD oder NGSI-v2 und prüft Attributnamen gegen das Modell.
- Die JSON-LD-Verarbeitung nutzt ausschließlich mitgelieferte oder per Allowlist zugelassene Contexts. Entfernte Contexts werden nie abgerufen.

## Abfrageplanung und Cache

- `plan_query` erstellt für eine Entitäts- oder zeitbezogene Abfrage über bis zu 10 Broker (einschließlich QuantumLeap und verknüpfter IoT Agents) einen deterministischen, gegen die Fähigkeiten geprüften Ausführungsplan, ohne ihn auszuführen.
- Abfrageergebnisse werden je Installation, Broker und Mandant zwischengespeichert (begrenzt auf 256 Einträge, TTL 15 Sekunden). Der Cache wird nach Schreiboperationen und beim Eintreffen von Broker-Benachrichtigungen invalidiert. `get_query_cache_stats` zeigt Treffer, Fehltreffer, Verdrängungen und Invalidierungen.

## Webkonsole

Eine React-Single-Page-Application, die vom selben Prozess bereitgestellt wird (sofern `WEB_DIST_DIR` gesetzt ist), mit Anmeldung über OIDC. Bereiche:

| Bereich | Zweck |
|---|---|
| Übersicht | Status und ausstehende Freigaben für Schreibzugriffe |
| Verbindungen / Broker hinzufügen | Broker registrieren, Konnektivität testen, Fähigkeiten einsehen, Broker-Schalter setzen |
| MCP-Werkzeuge | Alle Werkzeuge mit Modus, erforderlichem Scope und aktuellem Aktivierungsstatus |
| Zugriff & Mandanten | Berechtigungsschalter der Installation, Freigaben für Schreibzugriffe |
| Team & Organisation | Mitglieder, Rollen, Einladungen, Gruppen, Wechsel des Workspace |
| Abonnement & Nutzung | Edition, Grenzen und Nutzung |
| Prüfprotokoll | Letzte Aufrufe und Entscheidungen |
| Sprache & Einstellungen | Sprache der Oberfläche |
| Funktionsweise / Dokumentation | Integrierte Anleitungen und Konfigurationsbeispiele für Clients |

Die Oberfläche ist vollständig auf Englisch, Deutsch und Französisch verfügbar.

## Organisationen, Workspaces und Rollen

- Eine **Organisation** besitzt einen oder mehrere **Workspaces** (intern *Installations* genannt). Jeder Workspace hat eigene Broker-Verbindungen, IoT Agents, Berechtigungen, Freigaben und ein eigenes Audit-Log. Community Edition: 1 Organisation, 1 Workspace, **5 Benutzerplätze** (Mitglieder plus ausstehende Einladungen).
- **Rollen**, von der niedrigsten zur höchsten:

  | Rolle | Darf |
  |---|---|
  | `viewer` | Lesewerkzeuge nutzen und die Konsole einsehen. Kann niemals schreiben. |
  | `operator` | Zusätzlich Schreibwerkzeuge aufrufen (weiterhin abhängig von Schaltern und Freigabe) |
  | `approver` | Zusätzlich Schreibanfragen freigeben oder ablehnen |
  | `admin` | Zusätzlich Verbindungen, IoT Agents, Gerätezuordnungen, Berechtigungen, Mitglieder und Einladungen verwalten |
  | `owner` | Alles, einschließlich der Organisation selbst |

- Rollen ergeben sich aus der in der Datenbank gespeicherten Mitgliedschaft, die bei jeder Anfrage neu gelesen wird. Ein entferntes oder herabgestuftes Mitglied verliert den Zugriff sofort. Rollennamen in einem MCP-Access-Token allein gelten nicht als vertrauenswürdig.
- **Einladungen** gelten nur einmal und sind an die eingeladene E-Mail-Adresse gebunden (diese muss beim Provider verifiziert sein).
- **Gruppen** können Mitglieder auf ausgewählte Broker und Mandanten beschränken.

## Observability

- **Audit-Log** aller Werkzeugaufrufe und administrativen Aktionen: Zeitpunkt, Subject, Client, Aktion, Broker, Mandant, Entscheidung, Fehlercode, Latenz und Trace-ID. Gespeichert in PostgreSQL und als JSON-Logs ausgegeben. Einsehbar auf der Seite **Prüfprotokoll**.
- **Prometheus-Metriken** auf `/metrics` sowie **OpenTelemetry**-Traces und -Metriken über OTLP/HTTP. Siehe [Betrieb](operations.md).
- **Strukturierte JSON-Logs** nach stderr, mit geschwärzten Secrets und Nutzdatenfeldern.
- `/healthz` (Liveness) und `/readyz` (Readiness, prüft die Datenbank).

## Erweiterung

`src/contextbridge/sdk` und `examples/custom_connector_example.py` zeigen, wie Sie einen eigenen Connector gegen die Schnittstelle `BrokerPort` implementieren.
