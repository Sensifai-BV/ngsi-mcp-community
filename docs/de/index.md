# Sensifai NGSI MCP – Community Edition

[English](../en/index.md) | **Deutsch** | [Français](../fr/index.md)

Sensifai NGSI MCP ist ein Source-available-Server für das [Model Context Protocol](https://modelcontextprotocol.io) (MCP), der KI-Assistenten kontrollierten Zugriff auf FIWARE-Kontextdaten gibt. Claude, ChatGPT, Gemini, VS Code, Cursor, Ollama-basierte Agenten und jeder andere MCP-Client können Broker ermitteln, Entitäten und deren Historie abfragen, IoT-Geräte untersuchen und die Beziehungen digitaler Zwillinge durchlaufen. Auch Schreibzugriffe sind möglich, allerdings nur über Berechtigungsschalter, die ein Administrator aktiviert, und mit menschlicher Freigabe für jede einzelne Änderung.

Die Community Edition steht unter der Business Source License 1.1. Sie ist kostenlos für Evaluierung, Entwicklung, Tests und nicht-kommerzielle Nutzung; die kommerzielle Nutzung erfordert eine Lizenz von Sensifai (siehe [Lizenz](editions.md#lizenz)).

## Dokumentation

| Seite | Inhalt |
|---|---|
| [Schnellstart](quickstart.md) | Lokal starten, ersten Broker anbinden, Claude Desktop verbinden |
| [Installation](installation.md) | Produktionsinstallation: Docker Compose, Helm, PostgreSQL, TLS, OIDC-Provider |
| [Konfiguration](configuration.md) | Alle Umgebungsvariablen mit ihren Standardwerten |
| [Funktionen](features.md) | Der gesamte Funktionsumfang der Community Edition |
| [MCP-Werkzeuge](mcp-tools.md) | Referenz der 36 Werkzeuge und 3 Ressourcen |
| [KI-Clients verbinden](connecting-ai-clients.md) | Claude, ChatGPT, Gemini CLI, VS Code, Cursor, Ollama |
| [Sicherheit](security.md) | Sicherheitsmodell und Härtungs-Checkliste |
| [Betrieb](operations.md) | Health Checks, Metriken, Tracing, Logs, Datensicherung, Upgrades |
| [Editionen](editions.md) | Community und Business im Vergleich |
| [FAQ und Fehlerbehebung](faq.md) | Häufige Fragen und Fehlercodes |

## Unterstützte Back-Ends

| Back-End | Protokoll | Vendor-Schlüssel | Hinweise |
|---|---|---|---|
| FIWARE Orion-LD | NGSI-LD | `orion-ld` | Keine NGSI-LD Temporal API |
| Scorpio | NGSI-LD | `scorpio` | Temporal API unterstützt |
| Stellio | NGSI-LD | `stellio` | Temporal API unterstützt |
| FIWARE Orion (v2) | NGSI-v2 | `orion-v2` | Zeitreihen über eine optionale QuantumLeap-URL |
| FIWARE IoT Agents | IoT Agent Northbound API | – | Protokolle `json`, `ul`, `lwm2m`, `lorawan`, `opcua` |

Der Server setzt nie voraus, dass ein Broker eine Funktion unterstützt. Er prüft jeden Broker und hinterlegt eine Fähigkeitsmatrix (Geo-Abfragen, `scopeQ`, Temporal API, `pick`/`omit`, Concise-Format usw.). Benötigt ein Werkzeug eine Fähigkeit, die dem Broker fehlt, liefert es `CAPABILITY_UNSUPPORTED`, statt zu raten.

## Funktionsweise

1. **Der KI-Client authentifiziert sich.** Ein entfernter Client bezieht ein OAuth-2.1-Access-Token von Ihrem Identity Provider und ruft `https://<host>/mcp` mit `Authorization: Bearer …` auf. Der Server prüft die Token-Signatur anhand des JWKS des Providers sowie Issuer, Audience, Ablaufzeit und Scopes. Lokale Einzelplatz-Setups können stattdessen STDIO ohne Token verwenden (siehe [Schnellstart](quickstart.md)).
2. **Der Aufrufer wird ermittelt.** Das Subject des Tokens wird einer Organisationsmitgliedschaft zugeordnet, aus der sich die Rolle ergibt (`owner`, `admin`, `approver`, `operator` oder `viewer`). Der Workspace ergibt sich aus dem Claim `installation_id` oder dem Header `X-ContextBridge-Workspace`, andernfalls wird der Standard-Workspace verwendet.
3. **Richtlinien und Berechtigungen werden geprüft.** Jeder Werkzeugaufruf durchläuft in dieser Reihenfolge: die in der Konsole verwalteten Berechtigungsschalter der Installation, die Schalter des Brokers, den erforderlichen Scope (`ngsi:read`, `ngsi:write` oder `sdm:read`), die Organisationsrolle, die Mandantentrennung, die Fähigkeiten des Brokers und bei Schreiboperationen die menschliche Freigabe.
4. **Ein Broker-Adapter führt den Aufruf aus.** Ein herstellerspezifischer Adapter (Orion-LD, Scorpio, Stellio, Orion v2 oder IoT Agent) baut die Anfrage auf. Zugangsdaten werden über Referenzen auf Umgebungsvariablen aufgelöst, und der HTTP-Transport prüft beim Verbindungsaufbau jede aufgelöste IP-Adresse erneut gegen die SSRF-Richtlinie. Das Token des Aufrufers wird nie an den Broker weitergereicht.
5. **Ergebnisse kommen begrenzt zurück.** Antworten werden paginiert, in der Größe beschränkt und bei Kürzung entsprechend gekennzeichnet. Jeder Aufruf wird im Audit-Log festgehalten und in den Metriken gezählt.
6. **Ereignisse fließen zurück.** Broker können Subscription-Benachrichtigungen an `/webhooks/brokers/{broker_id}` senden. Der Server authentifiziert sie mit einem gemeinsamen Secret, speichert sie, invalidiert zwischengespeicherte Abfrageergebnisse und benachrichtigt abonnierte MCP-Clients über die Ressource `events://brokers/{broker_id}`.

## Architektur

Der Code folgt unter `src/contextbridge/` einer hexagonalen Architektur (Ports and Adapters):

- `domain/`: reine Geschäftsregeln (Autorisierung, Mandanten, Freigaben, Pläne, Query Planner, semantischer Graph). Kein I/O.
- `ports/`: Schnittstellen, von denen die Anwendung abhängt.
- `application/`: `ContextBridgeService`, der alle Anwendungsfälle orchestriert und Richtlinien sowie Audit durchsetzt.
- `adapters/inbound/`: der MCP-Server (`mcp/`) sowie REST-API (FastAPI), OIDC-Login und Webhooks (`http/`).
- `adapters/outbound/`: Broker-Adapter (`ngsi_ld/`), IoT-Agent-Adapter, PostgreSQL-Repository und persistenter Event-Bus, Secret Store, OIDC-Client und der Offline-Katalog der Smart Data Models.
- `infrastructure/`: Konfiguration, Logging, OpenTelemetry und Metriken.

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

## Funktionen im Überblick

- **36 MCP-Werkzeuge und 3 MCP-Ressourcen** für Discovery, Lesen von Entitäten, zeitbezogene Abfragen, Subscriptions, Broker-Ereignisse, kontrollierte Schreibzugriffe, IoT Agents, Graphen digitaler Zwillinge, Smart Data Models, Abfrageplanung und Änderungsprüfung. Siehe [MCP-Werkzeuge](mcp-tools.md).
- **Standardmäßig nur Lesezugriff.** Schreiben und Löschen von Entitäten sowie Schreiben von Subscriptions sind deaktiviert, bis ein Administrator sie aktiviert – für die gesamte Installation und zusätzlich für jeden einzelnen Broker.
- **Menschliche Freigabe für jede Schreiboperation.** Jede Schreiboperation liefert eine `approval_id`, die an den SHA-256-Hash der exakten Nutzdaten gebunden ist. Eine freigabeberechtigte Person bestätigt sie in der Konsole, und der Agent wiederholt den Aufruf mit dieser ID. Freigaben gelten nur einmal und verfallen nach 10 Minuten.
- **OAuth-2.1-Resource-Server** für `/mcp` (Audience nach RFC 8707, Protected-Resource-Metadaten nach RFC 9728, JWKS) und **OIDC-Login mit PKCE** für die Webkonsole.
- **Organisationen, Workspaces und Rollen**: owner, admin, approver, operator und viewer. Viewer können niemals schreiben.
- **Mandantentrennung** für NGSI-LD-Tenants und FIWARE-Services.
- **SSRF-Schutz**, **Secret-Referenzen** statt gespeicherter Zugangsdaten und eine Offline-**Allowlist für JSON-LD-`@context`**.
- **Audit-Log** aller Aufrufe und Entscheidungen, **Prometheus-Metriken**, **OpenTelemetry**-Traces und -Metriken sowie strukturierte JSON-Logs mit Schwärzung sensibler Werte.
- **Webkonsole** (React) für Verbindungen, Berechtigungen, Freigaben, Team, Audit und Einstellungen, verfügbar auf Englisch, Deutsch und Französisch.
- **Bereitstellung** mit Docker, Docker Compose oder Helm, auf PostgreSQL mit Alembic-Migrationen.

Grenzen der Community Edition: 1 Organisation, 1 Workspace, 5 Benutzerplätze (Seats), 3 Broker und 1 IoT Agent, bei unbegrenzten MCP-Aufrufen. Siehe [Editionen](editions.md).
