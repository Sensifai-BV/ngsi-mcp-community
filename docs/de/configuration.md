# Konfiguration

[English](../en/configuration.md) | **Deutsch** | [Français](../fr/configuration.md)

Die gesamte Konfiguration erfolgt über Umgebungsvariablen. Bei den Namen wird zwischen Groß- und Kleinschreibung unterschieden. Der Server liest eine `.env`-Datei **nicht** selbst ein: Exportieren Sie die Variablen, übergeben Sie sie mit `docker run -e` / `--env-file` oder tragen Sie sie in einen Compose-Block `environment:` oder ein Kubernetes-Secret ein. `.env.example` im Repository dient als Vorlage.

Die Einstellungen werden beim Start validiert. Ungültige Werte beenden den Server mit Exit-Code 2 und der Meldung `Configuration error: …`.

Laufzeitberechtigungen (Lesen, zeitbezogene Abfragen, Schreiben, Löschen, Schreiben von Subscriptions, Freigabepflicht) sind **keine** Umgebungsvariablen. Administratoren verwalten sie in der Webkonsole; siehe [Funktionen → Kontrollierte Schreibzugriffe](features.md#kontrollierte-schreibzugriffe).

## Anwendung und Netzwerk

| Variable | Standard | Beschreibung |
|---|---|---|
| `APP_ENV` | `production` | `development`, `test` oder `production`. `production` verbietet `MCP_AUTH_MODE=stdio_local`. |
| `PUBLIC_APP_URL` | `http://127.0.0.1:8000` | Öffentliche Basis-URL der Webkonsole. Daraus werden die OIDC-Redirect-URI (`/api/v1/auth/callback`) und die URL nach der Abmeldung gebildet. Cookies werden als `Secure` markiert, wenn der Wert mit `https://` beginnt. |
| `MCP_PUBLIC_URL` | `http://127.0.0.1:8000/mcp` | Öffentliche URL des MCP-Endpunkts. Wird in den OAuth-Protected-Resource-Metadaten als `resource` veröffentlicht. |
| `PORT` | `8000` | HTTP-Port (1–65535). |
| `BIND_HOST` | `0.0.0.0` | Listen-Adresse im HTTP-Modus. |
| `MCP_ALLOWED_HOSTS` | `127.0.0.1:8000,localhost:8000` | Auf `/mcp` akzeptierte Werte des `Host`-Headers (Schutz gegen DNS-Rebinding). Kommagetrennt oder als JSON-Liste. Alias: `ALLOWED_HOSTS`. |
| `MCP_ALLOWED_ORIGINS` | `http://127.0.0.1:8000,http://localhost:8000` | Auf `/mcp` und für zustandsändernde Konsolenanfragen akzeptierte Browser-Origins (Same-Origin-Prüfung). Kommagetrennt oder als JSON-Liste. Alias: `ALLOWED_ORIGINS`. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` oder `ERROR`. |
| `WEB_DIST_DIR` | *(leer)* | Verzeichnis mit der gebauten Webkonsole (`web/dist`). Ist der Wert leer, wird die Konsole nicht bereitgestellt. Das Container-Image setzt `/app/web/dist`. |
| `DEFAULT_INSTALLATION_ID` | `default` | ID des Standard-Workspace. Wird verwendet, wenn ein Token keinen Claim `installation_id`/`workspace_id` enthält, sowie für `/webhooks/brokers/{broker_id}`. Wird beim Start angelegt, falls er fehlt. |

## Broker und Webhooks

| Variable | Standard | Beschreibung |
|---|---|---|
| `ALLOW_LOCAL_HTTP_BROKERS` | `false` | Erlaubt für Broker, IoT Agents und QuantumLeap zusätzlich unverschlüsseltes `http://` sowie die Hosts `localhost`, `127.0.0.1` und `::1`. Private und interne Adressen bleiben gesperrt. Nur für die Entwicklung. |
| `BROKER_WEBHOOK_SECRET` | *(leer)* | Gemeinsames Secret, das Broker auf `/webhooks/...` vorweisen. Wird verwendet, wenn ein Broker keine eigene `webhook_secret_ref` hat. Ist keines von beiden gesetzt, werden Push-Benachrichtigungen dieses Brokers mit `503 WEBHOOK_NOT_CONFIGURED` abgelehnt. |
| `SECRET_REF_REQUIRED_PREFIX` | *(leer)* | Ist der Wert gesetzt (zum Beispiel `CB_BROKER_`), muss jede Secret-Referenz eine Umgebungsvariable benennen, die mit diesem Präfix beginnt. Wird beim Validieren oder Auflösen einer Referenz ausgewertet. |

## Datenbank

| Variable | Standard | Beschreibung |
|---|---|---|
| `DATABASE_URL` | *(leer)* | SQLAlchemy-URL, zum Beispiel `postgresql+asyncpg://user:pass@host:5432/contextbridge`. Ist der Wert leer, wird ein In-Memory-Speicher verwendet: Nichts bleibt über einen Neustart hinaus erhalten (nur für Tests und STDIO-Experimente). |
| `DATABASE_POOL_SIZE` | `5` | Größe des Verbindungspools (1–50). Alias: `DB_POOL_SIZE`. |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` | `10` | Wird akzeptiert und validiert (1–60). In der aktuellen Version nicht auf Verbindungen angewendet. |

## Anmeldung an der Webkonsole (OIDC)

| Variable | Standard | Beschreibung |
|---|---|---|
| `LOGTO_ENDPOINT` | *(leer)* | Basis-URL des Logto-Tenants, **ohne** `/oidc` (zum Beispiel `https://auth.example.eu`). Das Discovery-Dokument wird von `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration` gelesen. |
| `LOGTO_CLIENT_ID` | *(leer)* | Client-ID der Traditional-Web-Anwendung. |
| `LOGTO_CLIENT_SECRET` | *(leer)* | Client-Secret. Verbleibt ausschließlich auf dem Server. |
| `LOGTO_SCOPES` | `openid profile email` | Bei der Anmeldung angeforderte Scopes. Ergänzen Sie `roles`, um Rollennamen von Logto zu erhalten. |
| `SESSION_SECRET` | *(zufällig je Prozess)* | Schlüssel zum Signieren des Cookies `cb_session`. Mindestens 32 Zeichen. Setzen Sie den Wert in der Produktion und halten Sie ihn auf allen Replikaten identisch. |

`LOGTO_ENDPOINT`, `LOGTO_CLIENT_ID` und `LOGTO_CLIENT_SECRET` müssen gemeinsam gesetzt werden. Ist keiner der Werte gesetzt, antwortet `/api/v1/auth/login` mit `503 OIDC_NOT_CONFIGURED`.

## MCP-Authentifizierung (OAuth-2.1-Resource-Server)

| Variable | Standard | Beschreibung |
|---|---|---|
| `MCP_AUTH_MODE` | `oauth2` | `oauth2`: `/mcp` verlangt ein gültiges Bearer-Token. `stdio_local`: kein Token, der Aufrufer ist ein lokaler, rein lesender Operator. Erforderlich für `--transport stdio`, bei `APP_ENV=production` verboten. |
| `MCP_OAUTH_ISSUER` | *(leer)* | Erwarteter `iss` der Access-Tokens und der in den Protected-Resource-Metadaten angegebene Autorisierungsserver. Bei `oauth2` erforderlich. |
| `MCP_RESOURCE_AUDIENCE` | *(leer)* | Erwartete `aud` (Resource Indicator nach RFC 8707), in der Regel gleich `MCP_PUBLIC_URL`. Bei `oauth2` erforderlich. |
| `MCP_JWKS_URL` | `{MCP_OAUTH_ISSUER}/.well-known/jwks.json` | JWKS zur Prüfung der Token-Signaturen. Für Logto verwenden Sie `{LOGTO_ENDPOINT}/oidc/jwks`. |
| `MCP_REQUIRED_SCOPES` | `ngsi:read` | Leerzeichengetrennte Scopes, die jede MCP-Anfrage mitführen muss. Einzelne Werkzeuge stellen zusätzliche Anforderungen (`ngsi:write` für Schreiboperationen, `sdm:read` für `validate_sdm_entity`). |

## Observability und Audit

| Variable | Standard | Beschreibung |
|---|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | *(leer)* | Basis-URL eines OTLP/HTTP-Collectors, zum Beispiel `http://otel-collector:4318`. Traces gehen an `/v1/traces`, Metriken an `/v1/metrics` (OTLP-JSON). Ein leerer Wert deaktiviert den Export. |
| `OTEL_SERVICE_NAME` | `sensifai-ngsi-mcp` | Ressourcenattribut `service.name`. |
| `AUDIT_RETENTION_DAYS` | `90` | Wird akzeptiert und validiert (1–3650). In der aktuellen Version nicht angewendet: Die Aufbewahrungsfrist wird je Organisation hinterlegt (30 Tage in der Community Edition). Siehe [Betrieb → Aufbewahrung des Audit-Logs](operations.md#aufbewahrung-des-audit-logs). |

## Kommandozeile

```text
contextbridge [--transport {http,stdio}]
```

| Option | Standard | Beschreibung |
|---|---|---|
| `--transport http` | ja | Startet den FastAPI-/Uvicorn-Server: MCP Streamable HTTP auf `/mcp`, REST-API, Webkonsole, Webhooks, Health Checks und Metriken. |
| `--transport stdio` | | Betreibt den MCP-Server über stdin/stdout für einen lokalen Client. Erfordert `MCP_AUTH_MODE=stdio_local`. |

## Beispiel: `.env` für die Produktion

```bash
APP_ENV=production
LOG_LEVEL=INFO
PORT=8000
WEB_DIST_DIR=/app/web/dist
PUBLIC_APP_URL=https://mcp.example.eu
MCP_PUBLIC_URL=https://mcp.example.eu/mcp
MCP_ALLOWED_HOSTS=mcp.example.eu
MCP_ALLOWED_ORIGINS=https://mcp.example.eu
ALLOW_LOCAL_HTTP_BROKERS=false

DATABASE_URL=postgresql+asyncpg://contextbridge:REPLACE@postgres:5432/contextbridge
DATABASE_POOL_SIZE=10

MCP_AUTH_MODE=oauth2
MCP_OAUTH_ISSUER=https://auth.example.eu/oidc
MCP_RESOURCE_AUDIENCE=https://mcp.example.eu/mcp
MCP_JWKS_URL=https://auth.example.eu/oidc/jwks
MCP_REQUIRED_SCOPES=ngsi:read
DEFAULT_INSTALLATION_ID=default

LOGTO_ENDPOINT=https://auth.example.eu
LOGTO_CLIENT_ID=REPLACE
LOGTO_CLIENT_SECRET=REPLACE
LOGTO_SCOPES=openid profile email
SESSION_SECRET=REPLACE_WITH_AT_LEAST_32_RANDOM_CHARACTERS

BROKER_WEBHOOK_SECRET=REPLACE
SECRET_REF_REQUIRED_PREFIX=CB_BROKER_
CB_BROKER_ORION_TOKEN=...     # in der Konsole referenziert als bearer-env://CB_BROKER_ORION_TOKEN

OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318
OTEL_SERVICE_NAME=sensifai-ngsi-mcp
```
