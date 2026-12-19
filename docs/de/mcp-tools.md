# MCP-Werkzeuge und -Ressourcen

[English](../en/mcp-tools.md) | **Deutsch** | [Français](../fr/mcp-tools.md)

Die Community Edition stellt **36 Werkzeuge** und **3 Ressourcen** bereit (insgesamt 39 Fähigkeiten). Der Server meldet sich als `contextbridge-mcp` mit dem Titel „Sensifai NGSI MCP“.

## Konventionen

- **Scope.** Jede Anfrage an `/mcp` muss die Scopes aus `MCP_REQUIRED_SCOPES` mitführen (Standard `ngsi:read`). Die Spalte *Scope* zeigt, was das Werkzeug selbst prüft. Im STDIO-Modus besitzt der Aufrufer `ngsi:read` und `sdm:read`.
- **Schalter.** Die Berechtigung der Installation oder des Brokers, die aktiviert sein muss (siehe [Funktionen → Kontrollierte Schreibzugriffe](features.md#kontrollierte-schreibzugriffe)).
- **Annotationen.** Lesewerkzeuge sind mit `readOnlyHint=true` annotiert. `delete_entity` und `delete_subscription` sind mit `destructiveHint=true` annotiert.
- **`broker_id`** ist die ID einer in der Konsole registrierten Verbindung. **`agent_id`** ist die ID eines registrierten IoT Agent.
- **`tenant`** (optional) wählt den NGSI-LD-Tenant bzw. FIWARE-Service. Er muss sowohl für die Verbindung als auch für den Aufrufer erlaubt sein.
- **Ergebnisse** sind JSON (werden zusätzlich als strukturierter Inhalt geliefert). Fehler kommen als `{"error": {"code", "message", "details"}}` mit `isError=true` zurück. Siehe [FAQ](faq.md#fehlercodes).
- **Grenzen:** `limit` ist nach oben begrenzt (meist 100), und Listenparameter wie `pick` und `attrs` nehmen höchstens 50 Einträge an.

## Übersicht

| Werkzeug | Gruppe | L/S | Scope | Schalter |
|---|---|---|---|---|
| `list_brokers` | Discovery | L | `ngsi:read` | – |
| `get_broker_capabilities` | Discovery | L | `ngsi:read` | – |
| `list_entity_types` | Lesen | L | `ngsi:read` | Lesen |
| `get_entity_type_info` | Lesen | L | `ngsi:read` | Lesen |
| `list_entity_attributes` | Lesen | L | `ngsi:read` | Lesen |
| `get_entity` | Lesen | L | `ngsi:read` | Lesen |
| `query_entities` | Lesen | L | `ngsi:read` | Lesen |
| `query_temporal_entities` | Zeitbezogen | L | `ngsi:read` | Zeitbezogenes Lesen + Broker-Schalter Zeitbezogen |
| `list_subscriptions` | Subscriptions | L | `ngsi:read` | Subscriptions lesen |
| `get_subscription` | Subscriptions | L | `ngsi:read` | Subscriptions lesen |
| `get_recent_broker_events` | Ereignisse | L | `ngsi:read` | Broker-Push-Ereignisse |
| `upsert_entity` | Schreiben | **S** | `ngsi:write`¹ | Entitäten schreiben + Broker-Schalter Schreiben |
| `patch_entity` | Schreiben | **S** | `ngsi:write`¹ | Entitäten schreiben + Broker-Schalter Schreiben |
| `delete_entity` | Schreiben | **S** (destruktiv) | `ngsi:write`¹ | Entitäten löschen + Broker-Schalter Löschen |
| `create_subscription` | Schreiben | **S** | `ngsi:write`¹ | Subscriptions schreiben (Installation + Broker) |
| `delete_subscription` | Schreiben | **S** (destruktiv) | `ngsi:write`¹ | Subscriptions schreiben (Installation + Broker) |
| `list_iot_agents` | IoT Agents | L | `ngsi:read` | – |
| `get_iot_agent` | IoT Agents | L | `ngsi:read` | – |
| `get_iot_agent_health` | IoT Agents | L | `ngsi:read` | – |
| `get_iot_agent_capabilities` | IoT Agents | L | `ngsi:read` | – |
| `list_registered_devices` | IoT Agents | L | `ngsi:read` | Lesen |
| `get_device_details` | IoT Agents | L | `ngsi:read` | Lesen |
| `get_device_registration` | IoT Agents | L | `ngsi:read` | Lesen |
| `get_device_entity_mapping` | IoT Agents | L | `ngsi:read` | Lesen |
| `list_device_attributes` | IoT Agents | L | `ngsi:read` | Lesen |
| `diagnose_device` | IoT Agents | L | `ngsi:read` | Lesen |
| `list_device_mappings` | IoT Agents | L | `ngsi:read` | – |
| `plan_query` | Planung | L | `ngsi:read` | – |
| `get_query_cache_stats` | Planung | L | `ngsi:read` | – |
| `traverse_relationship_graph` | Semantischer Graph | L | `ngsi:read` | Lesen |
| `get_asset_hierarchy` | Semantischer Graph | L | `ngsi:read` | Lesen |
| `normalize_entity_provenance` | Semantischer Graph | L | `ngsi:read` | Lesen |
| `validate_sdm_entity` | Smart Data Models | L | `sdm:read` | – |
| `assist_semantic_query` | Smart Data Models | L | `ngsi:read` | – |
| `preview_change_plan` | Änderungskontrolle | L | `ngsi:read` | Lesen |
| `verify_change_outcome` | Änderungskontrolle | L | `ngsi:read` | Lesen |

¹ `ngsi:write`, solange der Installationsschalter *Scope `ngsi:write` erforderlich* aktiviert ist (Standard), andernfalls `ngsi:read`. Alle Schreibwerkzeuge erfordern außerdem mindestens die Rolle `operator` (sofern der Aufrufer eine Organisationsrolle hat) und standardmäßig eine menschliche Freigabe.

| Ressource | URI | Inhalt |
|---|---|---|
| `smart_data_models_catalog` | `sdm://models` | Der mitgelieferte Offline-Katalog der Smart Data Models |
| `smart_data_model_detail` | `sdm://models/{model_name}` | Referenz-Metadaten eines Modells (zum Beispiel `sdm://models/WeatherObserved`) |
| `broker_notification_events` | `events://brokers/{broker_id}` | Die 20 neuesten Push-Benachrichtigungen eines Brokers (`all` für alle Broker). Clients können die Ressource abonnieren, um über Aktualisierungen benachrichtigt zu werden |

---

## Discovery

### `list_brokers`
Listet die Broker-Verbindungen des Workspace des Aufrufers auf: ID, Anzeigename, Vendor, Aktivierungsstatus, Version, erlaubte Mandanten und Ergebnis der letzten Prüfung.
*Parameter:* keine.
*Beispiel-Prompt:* „Auf welche FIWARE-Broker hast du Zugriff?“

### `get_broker_capabilities`
Liefert die verifizierte Fähigkeitsmatrix eines Brokers.
*Parameter:* `broker_id`; `refresh` (bool, Standard `false`) prüft den Broker live.
*Beispiel-Prompt:* „Unterstützt der Broker scorpio-prod zeitbezogene Aggregation und scopeQ? Prüfe ihn erneut.“

## Lesen

### `list_entity_types`
Listet die Entitätstypen eines Brokers auf.
*Parameter:* `broker_id`, `tenant`, `keyword` (Filter), `limit` (1–100, Standard 50).
*Beispiel-Prompt:* „Liste alle Entitätstypen auf orion-ld auf, die ‚Parking‘ enthalten.“

### `get_entity_type_info`
Liefert die Attributdetails eines Typs und seine Zuordnung zu den Smart Data Models.
*Parameter:* `broker_id`, `type_name`, `tenant`.
*Beispiel-Prompt:* „Erkläre die Attribute des Typs WeatherObserved auf stellio.“

### `list_entity_attributes`
Listet die in einem Broker vorhandenen Attribute auf.
*Parameter:* `broker_id`, `tenant`, `keyword`, `limit` (1–100, Standard 50).
*Beispiel-Prompt:* „Welche Attribute auf orion-ld beziehen sich auf die Temperatur?“

### `get_entity`
Ruft eine Entität anhand ihrer ID ab.
*Parameter:* `broker_id`, `entity_id`, `tenant`, `pick` / `omit` (Attributlisten), `projection` (`concise` Standard, `keyValues`, `normalized`, `geojson`).
*Beispiel-Prompt:* „Zeige urn:ngsi-ld:WeatherObserved:Berlin-01 als keyValues, nur temperature und location.“

### `query_entities`
Fragt Entitäten mit Filtern und Paginierung ab.
*Parameter:* `broker_id`, `tenant`, `entity_type`, `id_pattern`, `q`, `scope_q`, `georel` + `geometry` + `coordinates` (alle drei gemeinsam; Koordinaten als GeoJSON-Array oder JSON-Zeichenkette), `pick`, `omit`, `projection`, `limit` (1–100, Standard 20), `offset`.
*Rückgabe:* `entities`, `returned_count`, `total_count`, `has_more`, `truncated`, `truncation_reason`.
*Beispiel-Prompt:* „Finde WeatherObserved-Entitäten im Umkreis von 2 km um Längengrad 13.405, Breitengrad 52.52, bei denen temperature > 25 ist.“

## Zeitbezogen

### `query_temporal_entities`
Fragt die Historie von Entitäten über die NGSI-LD Temporal API (Scorpio, Stellio) oder QuantumLeap ab (Orion-v2-Verbindungen mit Temporal-Basis-URL).
*Parameter:* `broker_id`, `tenant`, `entity_id`, `entity_type`, `id_pattern`, `attrs`, `q`, `scope_q`, Geo-Parameter, `timerel` (`before`/`after`/`between`), `time_at`, `end_time_at`, `timeproperty`, `last_n` (1–1000), `aggr_methods` (`totalCount`, `distinctCount`, `sum`, `avg`, `min`, `max`, `stddev`, `sumsq`), `aggr_period_duration` (z. B. `PT1H`), `limit`, `offset`.
*Beispiel-Prompt:* „Gib mir die stündliche Durchschnittstemperatur des Sensors urn:ngsi-ld:WeatherObserved:Berlin-01 seit gestern 08:00 UTC.“

## Subscriptions

### `list_subscriptions`
Listet die Subscriptions des Brokers auf, mit geschwärzten Zugangsdaten für Benachrichtigungen.
*Parameter:* `broker_id`, `tenant`, `limit` (1–100, Standard 20), `offset`.
*Beispiel-Prompt:* „Welche Subscriptions gibt es auf orion-ld, und wohin senden sie ihre Benachrichtigungen?“

### `get_subscription`
Ruft eine Subscription ab, mit geschwärzten Endpunkt-Tokens.
*Parameter:* `broker_id`, `subscription_id`, `tenant`.
*Beispiel-Prompt:* „Zeige die Details der Subscription urn:ngsi-ld:Subscription:42.“

## Ereignisse

### `get_recent_broker_events`
Liefert Push-Benachrichtigungen, die der Server von Brokern empfangen hat. Die Antwort enthält `delivery_mode` und die passende Ressourcen-URI zum Abonnieren.
*Parameter (alle optional):* `broker_id`, `subscription_id`, `tenant`, `entity_id`, `entity_type`, `since` (ISO 8601), `limit` (1–100, Standard 20).
*Beispiel-Prompt:* „Was hat sich auf orion-ld in den letzten 15 Minuten geändert?“

## Schreiben

Alle Schreibwerkzeuge akzeptieren `confirm` (bool) und `approval_id` (string). Setzen Sie `confirm=true`. Ist eine Freigabe erforderlich (Standard), liefert der erste Aufruf `APPROVAL_REQUIRED` mit einer `approval_id`. Nachdem eine Person die Anfrage freigegeben hat, wiederholen Sie den identischen Aufruf mit dieser `approval_id`. Siehe [Kontrollierte Schreibzugriffe](features.md#kontrollierte-schreibzugriffe).

### `upsert_entity`
Legt eine Entität an oder aktualisiert sie.
*Parameter:* `broker_id`, `entity` (JSON mit `id` und `type`), `tenant`, `context_urls` (max. 20, müssen in der Allowlist stehen), `confirm`, `approval_id`.
*Beispiel-Prompt:* „Lege auf orion-ld eine WeatherObserved-Entität urn:ngsi-ld:WeatherObserved:Test-01 mit temperature 21.5 an. Zeige mir vorher eine Vorschau.“

### `patch_entity`
Aktualisiert ausgewählte Attribute einer bestehenden Entität.
*Parameter:* `broker_id`, `entity_id`, `attributes` (JSON), `tenant`, `context_urls`, `confirm`, `approval_id`.
*Beispiel-Prompt:* „Setze den Status von urn:ngsi-ld:ParkingSpot:12 auf ‚occupied‘.“

### `delete_entity`
Löscht eine Entität. **Destruktiv.**
*Parameter:* `broker_id`, `entity_id`, `tenant`, `confirm`, `approval_id`.
*Beispiel-Prompt:* „Lösche die Testentität urn:ngsi-ld:WeatherObserved:Test-01 aus orion-ld.“

### `create_subscription`
Legt eine NGSI-Subscription an.
*Parameter:* `broker_id`, `subscription` (Nutzdaten), `tenant`, `context_urls`, `confirm`, `approval_id`.
*Beispiel-Prompt:* „Abonniere Änderungen von temperature an allen WeatherObserved-Entitäten und sende Benachrichtigungen an https://mcp.example.eu/webhooks/brokers/orion-ld.“

### `delete_subscription`
Löscht eine Subscription. **Destruktiv.**
*Parameter:* `broker_id`, `subscription_id`, `tenant`, `confirm`, `approval_id`.
*Beispiel-Prompt:* „Entferne die Subscription urn:ngsi-ld:Subscription:42.“

## IoT Agents

### `list_iot_agents`
Listet die registrierten IoT Agents auf (ID, Protokoll, verknüpfter Broker, Mandanten, Status).
*Parameter:* keine.
*Beispiel-Prompt:* „Welche IoT Agents sind konfiguriert?“

### `get_iot_agent`
Liefert das Profil eines Agenten, Konfigurationsmetadaten und gespeicherte Fähigkeiten.
*Parameter:* `agent_id`.

### `get_iot_agent_health`
Prüft live den Northbound-Endpunkt `/iot/about` des Agenten.
*Parameter:* `agent_id`.
*Beispiel-Prompt:* „Ist der JSON-IoT-Agent funktionsfähig, und welche Version läuft?“

### `get_iot_agent_capabilities`
Prüft die gemessenen Fähigkeiten der Northbound API des Agenten und gibt sie zurück.
*Parameter:* `agent_id`.

### `list_registered_devices`
Listet die in einem Agenten registrierten Geräte auf, mit geschwärzten API-Schlüsseln und Secrets.
*Parameter:* `agent_id`, `tenant`, `limit` (1–100, Standard 50), `offset`.
*Beispiel-Prompt:* „Liste die ersten 20 in iota-json registrierten Geräte auf.“

### `get_device_details`
Liefert die vollständige, normalisierte Registrierung eines Geräts.
*Parameter:* `agent_id`, `device_id`, `tenant`.

### `get_device_registration`
Liefert Provisionierungsmetadaten: Entitätsname und -typ, Protokoll, Transport, Zeitzone, explizite Attribute und NGSI-Version.
*Parameter:* `agent_id`, `device_id`, `tenant`.

### `get_device_entity_mapping`
Löst die Verknüpfung zwischen einem Gerät, gespeicherten Asset-Zuordnungen und seiner Live-Zwillingsentität im Broker auf.
*Parameter:* `agent_id`, `device_id`, `tenant`.

### `list_device_attributes`
Vergleicht die an einem Gerät konfigurierten Attribute (active, lazy, command und static) mit den im Broker beobachteten.
*Parameter:* `agent_id`, `device_id`, `tenant`.

### `diagnose_device`
Führt nicht-destruktive Diagnosen der Datenaufnahme durch. Direkt beobachtete Befunde werden getrennt von abgeleiteten Hinweisen dargestellt.
*Parameter:* `agent_id`, `device_id`, `tenant`, `stale_threshold_seconds` (60–604800, Standard 3600).
*Beispiel-Prompt:* „Das Gerät sensor-17 meldet keine Daten mehr. Finde heraus, warum.“

### `list_device_mappings`
Listet explizite Zuordnungen von Geräten zu Assets bzw. Zwillingen auf.
*Parameter (optional):* `agent_id`, `asset_id`, `entity_id`, `limit` (1–200, Standard 100).

## Planung und Cache

### `plan_query`
Erstellt einen deterministischen, gegen die Fähigkeiten geprüften Ausführungsplan, ohne ihn auszuführen.
*Parameter:* `operation` (`entity` Standard oder `temporal`), `broker_ids` (max. 10), `entity_type`, `entity_id`, `id_pattern`, `q`, Geo-Parameter, `scope_q`, `pick`, `omit`, `projection` (Standard `keyValues`), `tenant`, `timerel` (Standard `after`), `time_at`, `end_time_at`, `aggr_methods`, `aggr_period_duration`.
*Beispiel-Prompt:* „Plane, wie du die täglichen Höchsttemperaturen aller WeatherObserved-Entitäten auf meinen Brokern ermitteln würdest. Führe es noch nicht aus.“

### `get_query_cache_stats`
Zeigt die Zähler für Treffer/Fehltreffer, Verdrängungen und Invalidierungen des Abfrage-Cache des Workspace.
*Parameter:* keine.

## Semantischer Graph

### `traverse_relationship_graph`
Durchläuft die Beziehungen digitaler Zwillinge ausgehend von einer Entität, mit Zykluserkennung, Hierarchieklassifizierung und Herkunftsangaben.
*Parameter:* `broker_id`, `root_entity_id`, `tenant`, `max_depth` (1–4, Standard 2), `max_nodes` (1–50, Standard 25), `relationship_filter`, `include_reverse` (Standard `false`), `reverse_relationships`.
*Beispiel-Prompt:* „Zeige ausgehend von urn:ngsi-ld:Building:HQ alles, was innerhalb von zwei Schritten verbunden ist.“

### `get_asset_hierarchy`
Ermittelt eine Hierarchie Site → Building → Line → Machine → Asset → Device aus Beziehungen und Gerätezuordnungen.
*Parameter:* `broker_id`, `root_entity_id`, `tenant`, `max_depth` (1–4, Standard 3), `max_nodes` (1–50, Standard 40).

### `normalize_entity_provenance`
Liefert normalisierte Herkunftsangaben zu einer Entität (Broker, Vendor, Mandant, `observedAt`/`modifiedAt`, verknüpfte IoT-Geräte). Es wird nichts erfunden.
*Parameter:* `broker_id`, `entity_id`, `tenant`.
*Beispiel-Prompt:* „Woher stammt der Temperaturwert von urn:ngsi-ld:WeatherObserved:Berlin-01, und wie aktuell ist er?“

## Smart Data Models

### `validate_sdm_entity`
Validiert die Nutzdaten einer Entität und ihre `@context`-IRIs gegen die mitgelieferten Offline-Smart-Data-Models.
*Parameter:* `entity` (JSON), `model_name` (optional).
*Scope:* `sdm:read`.
*Beispiel-Prompt:* „Prüfe, ob dieses JSON eine gültige AirQualityObserved-Entität ist.“

### `assist_semantic_query`
Übersetzt strukturierte Filter in gültige `q`-Syntax und prüft Attributnamen gegen das Modell.
*Parameter:* `clauses` (1–10 Objekte `{"attribute": …, "operator": …, "value": …}`; Operator `eq` (Standard), `ne`, `gt`, `gte`, `lt`, `lte` oder `match`), `model_name`, `vendor` (Standard `orion-ld`; außerdem `scorpio`, `stellio`, `orion-v2`).
*Beispiel-Prompt:* „Erstelle eine Abfrage für PM2.5 über 25 und PM10 über 50 für Orion v2.“

## Änderungskontrolle

### `preview_change_plan`
Probelauf vor einer Schreiboperation. Liest die Live-Entität und liefert, ob sie existiert, die hinzugefügten und geänderten Attribute, den SHA-256-Hash der Nutzdaten (den Hash, an den die Freigabe gebunden wird, bei Schreiboperationen ohne `context_urls`), ob eine Freigabe erforderlich ist, sowie einen Kompensationsplan (einen Rollback-Patch oder „angelegte Entität löschen“).
*Parameter:* `broker_id`, `operation_type` (`upsert_entity` oder `patch_entity`), `target_id`, `proposed_payload`, `tenant`.
*Beispiel-Prompt:* „Bevor du etwas änderst, zeige mir eine Vorschau, wie temperature an urn:ngsi-ld:WeatherObserved:Test-01 auf 30 gesetzt wird.“

### `verify_change_outcome`
Vergleicht nach einer Schreiboperation die Live-Entität (keyValues) mit den erwarteten Attributwerten und meldet Abweichungen.
*Parameter:* `broker_id`, `entity_id`, `expected_attributes` (JSON), `tenant`.
*Beispiel-Prompt:* „Prüfe, ob der Patch übernommen wurde.“
