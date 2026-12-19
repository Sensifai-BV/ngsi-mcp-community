# Schnellstart

[English](../en/quickstart.md) | **Deutsch** | [Français](../fr/quickstart.md)

Auf dieser Seite bringen Sie Sensifai NGSI MCP auf Ihrem Rechner zum Laufen, binden einen ersten Broker an und verbinden den Server mit Claude Desktop. Für eine Produktionsinstallation siehe [Installation](installation.md).

## Weg wählen

| Weg | Voraussetzungen | Geeignet für |
|---|---|---|
| **A. Aus dem Quellcode, mit Webkonsole** | Python 3.13 oder 3.14, [uv](https://docs.astral.sh/uv/), Node.js 22+, Docker, ein OIDC-Provider | Das vollständige Produkt lokal ausprobieren, auch mit lokalen Brokern |
| **B. Docker Compose** | Docker, ein OIDC-Provider, Broker, die über öffentliches HTTPS erreichbar sind | Einen schnellen Test vollständig in Containern |
| **C. STDIO für Einzelentwickler** | Die Datenbank aus Weg A mit bereits registrierten Brokern | Claude Desktop oder eine IDE auf dem eigenen Rechner, ohne Token |

Alle drei Wege benötigen PostgreSQL, um Broker-Verbindungen zu speichern. Die mitgelieferte Compose-Datei stellt eine Instanz bereit.

> **Broker auf dem eigenen Rechner.** Der SSRF-Schutz lässt nur öffentliche HTTPS-Broker zu. Mit `ALLOW_LOCAL_HTTP_BROKERS=true` ist zusätzlich unverschlüsseltes HTTP zu `localhost`, `127.0.0.1` und `[::1]` erlaubt. Private Netzwerkadressen, einschließlich Docker-Bridge-Netzwerken, bleiben gesperrt. Um lokale Broker zu nutzen, betreiben Sie den Server direkt auf dem Host (Weg A) und veröffentlichen die Broker-Ports auf localhost.

## Vorbereitung: eine OIDC-Anwendung

Die Webkonsole meldet Benutzer per OpenID Connect an. Entfernte MCP-Clients verwenden OAuth-2.1-Access-Tokens desselben Providers. Der Server wird mit [Logto](https://logto.io) entwickelt und getestet, wahlweise Logto Cloud oder selbst betriebenes Logto. Richten Sie für lokale Tests Folgendes in Ihrem Logto-Tenant ein:

1. Eine Anwendung vom Typ **Traditional Web** mit der Redirect-URI `http://127.0.0.1:8000/api/v1/auth/callback` (Weg A) bzw. `http://127.0.0.1:18000/api/v1/auth/callback` (Weg B) und der Post-Sign-out-Redirect-URI `http://127.0.0.1:8000/` (bzw. `:18000/`). Notieren Sie App ID und App Secret.
2. Eine **API-Ressource**, deren Indikator die MCP-URL ist, zum Beispiel `http://127.0.0.1:8000/mcp`, mit den Berechtigungen `ngsi:read`, `ngsi:write` und `sdm:read`.

[Installation → OIDC-Provider einrichten](installation.md#oidc-provider-einrichten-logto) erläutert jede Einstellung.

## Weg A: aus dem Quellcode, mit Webkonsole

```bash
git clone https://github.com/Sensifai-BV/ngsi-mcp-community.git
cd ngsi-mcp-community

# 1. PostgreSQL (veröffentlicht auf 127.0.0.1:15432)
docker compose -f deploy/compose/docker-compose.yml up -d postgres

# 2. Optional: lokale FIWARE-Broker (Orion-LD :11026, Scorpio :19090, Stellio :18083,
#    Orion v2 :11027, QuantumLeap :18668, IoT Agent JSON :14041)
docker compose -f scripts/preflight/compose.brokers.yml up -d

# 3. Python-Abhängigkeiten und Datenbankschema
uv sync
uv run alembic upgrade head      # alembic.ini verweist bereits auf die Compose-Datenbank

# 4. Webkonsole bauen
(cd web && npm ci && npm run build)
```

Legen Sie eine Datei wie `local.env` an (nicht committen):

```bash
APP_ENV=development
DATABASE_URL=postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge
WEB_DIST_DIR=web/dist
ALLOW_LOCAL_HTTP_BROKERS=true

PUBLIC_APP_URL=http://127.0.0.1:8000
MCP_PUBLIC_URL=http://127.0.0.1:8000/mcp

# Entfernte MCP-Clients (OAuth-2.1-Resource-Server)
MCP_AUTH_MODE=oauth2
MCP_OAUTH_ISSUER=https://YOUR-TENANT.logto.app/oidc
MCP_JWKS_URL=https://YOUR-TENANT.logto.app/oidc/jwks
MCP_RESOURCE_AUDIENCE=http://127.0.0.1:8000/mcp

# Anmeldung an der Webkonsole
LOGTO_ENDPOINT=https://YOUR-TENANT.logto.app
LOGTO_CLIENT_ID=your-app-id
LOGTO_CLIENT_SECRET=your-app-secret
SESSION_SECRET=replace-with-at-least-32-random-characters
```

Starten Sie den Server:

```bash
set -a; source local.env; set +a
uv run contextbridge --transport http
```

Öffnen Sie <http://127.0.0.1:8000> und melden Sie sich an. Sendet Ihr Provider keinen Rollen-Claim, wird der erste angemeldete Benutzer als Owner der Standardorganisation eingetragen und erhält die Rolle `admin`. Auch jeder weitere neue Benutzer ohne Rollen-Claim erhält `admin`. Schränken Sie die Registrierung daher beim Provider ein (siehe [Sicherheit](security.md#anmeldung-an-der-konsole-oidc)).

### Ersten Broker anbinden

1. Öffnen Sie **Verbindungen → Broker hinzufügen** (Connections → Add Broker).
2. Geben Sie eine **Broker-ID** (Buchstaben, Ziffern, `.`, `_`, `-`), einen Anzeigenamen, den **Vendor** (`orion-ld`, `scorpio`, `stellio` oder `orion-v2`) und die **Basis-URL** ein, zum Beispiel `http://127.0.0.1:11026` für das lokale Orion-LD.
3. Benötigt der Broker eine Authentifizierung, wählen Sie einen Authentifizierungsmodus und tragen eine **Secret-Referenz** wie `bearer-env://ORION_TOKEN` ein – niemals das Token selbst. Die Variable muss in der Umgebung des Servers gesetzt sein. Siehe [Sicherheit → Secret-Referenzen](security.md#secret-referenzen).
4. Lassen Sie die Schreib-Schalter vorerst deaktiviert und speichern Sie.
5. Öffnen Sie die Verbindung und klicken Sie auf **Verbindung testen**. Der Server prüft den Broker und hinterlegt dessen Version und Fähigkeitsmatrix.

Die Community Edition erlaubt bis zu 3 Broker-Verbindungen.

### Mit einem MCP-Client ausprobieren

Jeder entfernte MCP-Client kann sich jetzt mit `http://127.0.0.1:8000/mcp` verbinden, sofern er ein Access-Token für die Audience `http://127.0.0.1:8000/mcp` mit dem Scope `ngsi:read` besitzt. Siehe [KI-Clients verbinden](connecting-ai-clients.md). Um ohne KI-Client zu testen, verwenden Sie den [MCP Inspector](https://github.com/modelcontextprotocol/inspector).

## Weg B: Docker Compose

`deploy/compose/docker-compose.yml` baut das Image (einschließlich Webkonsole) und startet drei Services: `postgres`, `migrate` (führt einmalig `alembic upgrade head` aus) und `app`. Die Anwendung wird auf **Port 18000** veröffentlicht.

Die Compose-Datei setzt nur wenige Variablen. Tragen Sie die übrigen in `deploy/compose/docker-compose.override.yml` ein; Docker Compose lädt diese Datei automatisch, wenn Sie es aus diesem Verzeichnis heraus ausführen:

```yaml
services:
  app:
    environment:
      PUBLIC_APP_URL: http://127.0.0.1:18000
      MCP_PUBLIC_URL: http://127.0.0.1:18000/mcp
      MCP_ALLOWED_HOSTS: 127.0.0.1:18000,localhost:18000
      MCP_ALLOWED_ORIGINS: http://127.0.0.1:18000,http://localhost:18000
      MCP_OAUTH_ISSUER: https://YOUR-TENANT.logto.app/oidc
      MCP_JWKS_URL: https://YOUR-TENANT.logto.app/oidc/jwks
      MCP_RESOURCE_AUDIENCE: http://127.0.0.1:18000/mcp
      LOGTO_ENDPOINT: https://YOUR-TENANT.logto.app
      LOGTO_CLIENT_ID: your-app-id
      LOGTO_CLIENT_SECRET: your-app-secret
      SESSION_SECRET: replace-with-at-least-32-random-characters
```

```bash
cd deploy/compose
docker compose up --build
```

Öffnen Sie <http://127.0.0.1:18000>, melden Sie sich an und fügen Sie einen Broker hinzu, wie unter Weg A beschrieben. Der Broker muss aus dem Container über öffentliches HTTPS erreichbar sein (siehe Hinweis am Anfang dieser Seite).

> `MCP_OAUTH_ISSUER` hat keinen Standardwert und muss gesetzt werden, sonst bricht die Anwendung mit einem Konfigurationsfehler ab. Die Compose-Standardwerte für `PUBLIC_APP_URL`, `MCP_PUBLIC_URL` und `MCP_RESOURCE_AUDIENCE` verwenden Port 8000, während Compose die Anwendung auf Port 18000 veröffentlicht. Deshalb setzt die obige Override-Datei diese Werte.

## Weg C: STDIO für Einzelentwickler (ohne Token)

Im STDIO-Modus startet der KI-Client den Server als Unterprozess und kommuniziert mit ihm über stdin und stdout. Es lauscht nichts im Netzwerk, und es ist kein OAuth-Token beteiligt. Aus diesem Grund wird `MCP_AUTH_MODE=stdio_local` bei `APP_ENV=production` abgelehnt.

Der STDIO-Prozess liest die Broker-Verbindungen aus PostgreSQL, hat aber keine eigene Webkonsole. Registrieren Sie die Broker zuerst, entweder über die Konsole aus Weg A mit derselben `DATABASE_URL` oder mit dem Entwicklerwerkzeug `scripts/run_local_fiware_mcp.py --serve`. Dieses registriert die drei lokalen NGSI-LD-Broker aus `scripts/preflight/compose.brokers.yml` und benötigt keinen OIDC-Provider.

Der STDIO-Aufrufer besitzt nur die Scopes `ngsi:read` und `sdm:read`; die Sitzung ist also rein lesend. Schreibwerkzeuge schlagen mit `INSUFFICIENT_SCOPE` fehl, solange die Installation den Scope `ngsi:write` verlangt, was der Standard ist.

### Claude Desktop verbinden

Bearbeiten Sie `claude_desktop_config.json` (Claude Desktop → Settings → Developer → Edit Config):

```json
{
  "mcpServers": {
    "sensifai-ngsi-mcp": {
      "command": "/absolute/path/to/ngsi-mcp-community/.venv/bin/contextbridge",
      "args": ["--transport", "stdio"],
      "env": {
        "APP_ENV": "development",
        "MCP_AUTH_MODE": "stdio_local",
        "DATABASE_URL": "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
        "ALLOW_LOCAL_HTTP_BROKERS": "true"
      }
    }
  }
}
```

Starten Sie Claude Desktop neu und fragen Sie zum Beispiel:

> Liste meine FIWARE-Broker auf und zeige mir die Fähigkeiten von local-orion-ld.

> Finde alle WeatherObserved-Entitäten im Umkreis von 2 km um 13.405, 52.52.

Der Server schreibt seine Logs als JSON nach stderr, sodass sie sich nie mit dem MCP-Protokoll auf stdout vermischen.

## Nächste Schritte

- [Kontrollierte Schreibzugriffe aktivieren](features.md#kontrollierte-schreibzugriffe) und den Freigabeablauf ausprobieren.
- [ChatGPT, Gemini, VS Code oder Cursor verbinden](connecting-ai-clients.md).
- [Die Installation härten](security.md#härtungs-checkliste), bevor Sie sie öffentlich erreichbar machen.
