# Sensifai NGSI MCP – Community Edition

[English](README.md) | **Deutsch** | [Français](README.fr.md)

[![License: BSL 1.1](https://img.shields.io/badge/License-BSL_1.1-orange.svg)](LICENSE)
[![CI](https://github.com/Sensifai-BV/ngsi-mcp-community/actions/workflows/ci.yml/badge.svg)](https://github.com/Sensifai-BV/ngsi-mcp-community/actions/workflows/ci.yml)
![Python 3.13 | 3.14](https://img.shields.io/badge/python-3.13%20%7C%203.14-blue)
![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP%20%7C%20STDIO-purple)

Sensifai NGSI MCP ist ein Source-available-Server für das [Model Context Protocol](https://modelcontextprotocol.io), der KI-Assistenten mit FIWARE-Kontextdaten verbindet. Über ihn können Claude, ChatGPT, Gemini, VS Code, Cursor und Ollama-basierte Agenten NGSI-LD- und NGSI-v2-Broker ermitteln, Entitäten samt Historie abfragen, IoT Agents und Geräte untersuchen und die Beziehungen digitaler Zwillinge durchlaufen. Jeder Aufruf durchläuft OAuth 2.1, Rollen- und Mandantenprüfungen und landet im Audit-Log. Schreibzugriffe sind möglich, aber erst, wenn ein Administrator sie freischaltet. Jeder Schreibzugriff braucht außerdem eine ausdrückliche Bestätigung und eine menschliche Freigabe in der Web-Konsole.

## Funktionen

- **Broker:** Orion-LD, Scorpio und Stellio (NGSI-LD), Orion (NGSI-v2) mit QuantumLeap-Zeitreihen sowie FIWARE IoT Agents. Die Fähigkeiten jedes Brokers werden ermittelt, nie vorausgesetzt.
- **36 MCP-Werkzeuge und 3 Ressourcen:** Erkundung, Entitäts- und Geoabfragen, zeitbezogene Abfragen und Aggregationen, Subscriptions, Broker-Ereignisse in Echtzeit, kontrollierte Schreibzugriffe, IoT-Gerätediagnose, Beziehungsgraphen und Anlagenhierarchien, Smart Data Models offline, Abfrageplanung sowie Vorschau und Prüfung von Änderungen.
- **Kontrollierte Schreibzugriffe:** standardmäßig nur Lesezugriff, Berechtigungsschalter pro Installation und pro Broker. `viewer` können nie schreiben, und jeder Schreibzugriff braucht eine einmalig verwendbare Freigabe, die an den SHA-256-Hash der Nutzdaten gebunden ist.
- **Sicherheit:** OAuth-2.1-Resource-Server für `/mcp` (Audience-Bindung, JWKS, Scopes `ngsi:read`/`ngsi:write`), OIDC-Anmeldung an der Konsole mit PKCE, Mandantentrennung, SSRF-Schutz mit IP-Prüfung beim Verbindungsaufbau, Secret-Referenzen statt gespeicherter Zugangsdaten und eine Offline-Allowlist für JSON-LD-Kontexte.
- **Web-Konsole** auf Deutsch, Englisch und Französisch für Verbindungen, Berechtigungen, Freigaben, Team, Audit und Einstellungen.
- **Betrieb:** Docker, Docker Compose und Helm, PostgreSQL mit Alembic-Migrationen, Prometheus-Metriken, OpenTelemetry und strukturierte JSON-Logs.
- **Architektur:** Python 3.13/3.14, FastAPI, das offizielle MCP SDK und eine hexagonale Struktur (`domain`, `ports`, `application`, `adapters`).

## Schnellstart

```bash
git clone https://github.com/Sensifai-BV/ngsi-mcp-community.git
cd ngsi-mcp-community
docker compose -f deploy/compose/docker-compose.yml up -d postgres
uv sync && uv run alembic upgrade head
(cd web && npm ci && npm run build)
# Umgebungsvariablen gemäß docs/de/quickstart.md setzen, dann:
uv run contextbridge --transport http
```

Öffnen Sie <http://127.0.0.1:8000>, melden Sie sich über Ihren OIDC-Anbieter an, legen Sie unter **Verbindungen** einen Broker an und richten Sie Ihren KI-Client auf `http://127.0.0.1:8000/mcp` aus. Wer allein entwickelt und keinen Identity Provider hat, kann den Server von Claude Desktop oder einer IDE lokal über STDIO starten lassen (`contextbridge --transport stdio` mit `MCP_AUTH_MODE=stdio_local`).

Die vollständige Anleitung mit Docker Compose und Claude Desktop steht im **[Schnellstart](docs/de/quickstart.md)**.

## Dokumentation

| | |
|---|---|
| [Überblick und Architektur](docs/de/index.md) | [Funktionen](docs/de/features.md) |
| [Schnellstart](docs/de/quickstart.md) | [Referenz der MCP-Werkzeuge](docs/de/mcp-tools.md) |
| [Installation (Compose, Helm, OIDC)](docs/de/installation.md) | [KI-Clients verbinden](docs/de/connecting-ai-clients.md) |
| [Konfiguration](docs/de/configuration.md) | [Sicherheit](docs/de/security.md) |
| [Betrieb](docs/de/operations.md) | [Editionen](docs/de/editions.md) |
| [FAQ und Fehlerbehebung](docs/de/faq.md) | |

## Editionen

- **Community Edition** (dieses Repository): Source-available unter der Business Source License 1.1. Kostenlos für Evaluierung, Entwicklung, Tests und nicht-kommerzielle Nutzung; **die kommerzielle Nutzung erfordert eine Lizenz von Sensifai**. Sie ist die vollständige Brücke für Lesen, zeitbezogene Abfragen und kontrollierte Schreibzugriffe für ein Team: 1 Organisation, 1 Workspace, 5 Benutzerplätze, 3 Broker und 1 IoT Agent, unbegrenzt viele MCP-Aufrufe und 30 Tage Aufbewahrungsfrist für das Audit-Log.
- **Business Edition**: kommerziell, von Sensifai gehostet oder unter Lizenz selbst betrieben. Sie ergänzt Freigaben nach dem Vier-Augen-Prinzip (eine andere Person muss freigeben), föderierte Abfragen über viele Broker, Aktorik für IoT-Geräte, ABAC-Schwärzung von Attributen, externe OPA- und ODRL-Richtlinien, Audit-Export, unbegrenzt viele Organisationen, Broker und Benutzerplätze sowie Support durch Sensifai.

Mehr dazu unter [Editionen](docs/de/editions.md) oder direkt bei uns: <https://sensifai.com/en/contact>.

## Mitwirken

Beiträge sind willkommen. [CONTRIBUTING.md](CONTRIBUTING.md) (auf Englisch) beschreibt die Entwicklungsumgebung, die Coding-Standards und den Ablauf für Pull Requests. Für dieses Projekt gilt ein [Verhaltenskodex](CODE_OF_CONDUCT.md).

## Sicherheit

Bitte melden Sie Sicherheitslücken nicht in öffentlichen Issues, sondern per E-Mail an **info@sensifai.com**, wie in [SECURITY.md](SECURITY.md) beschrieben.

## Lizenz

Lizenziert unter der [Business Source License 1.1](LICENSE) (BSL), einer Source-available-Lizenz. Sie dürfen den Code kopieren, verändern und weitergeben, ihn für Evaluierung, Entwicklung und Tests nutzen und für nicht-kommerzielle Zwecke produktiv betreiben. **Die kommerzielle Nutzung, auch der Produktivbetrieb durch Unternehmen, Behörden und Kommunen sowie das Angebot als gehosteter Dienst, erfordert eine kommerzielle Lizenz von Sensifai:** <https://sensifai.com/en/contact>. Details unter [Editionen › Lizenz](docs/de/editions.md#lizenz).

Jede Version geht vier Jahre nach ihrer Veröffentlichung in die Apache License 2.0 über (aktuelle Version: 19.12.2030).
