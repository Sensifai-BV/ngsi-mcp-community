# Installation

[English](../en/installation.md) | **Deutsch** | [Français](../fr/installation.md)

Diese Seite beschreibt eine Produktionsinstallation. Für einen lokalen Test siehe den [Schnellstart](quickstart.md).

## Voraussetzungen

| Komponente | Anforderung |
|---|---|
| Laufzeitumgebung | Das aus dem `Dockerfile` gebaute Container-Image (Python 3.14, Benutzer ohne Root-Rechte) oder Python 3.13/3.14 mit `uv` |
| Datenbank | PostgreSQL (die Compose-Datei verwendet PostgreSQL 17) mit dem Treiber `asyncpg` |
| Identität | Ein OIDC-/OAuth-2.1-Provider. Der Server wird mit Logto entwickelt und getestet (siehe [OIDC-Provider einrichten](#oidc-provider-einrichten-logto)) |
| Netzwerk | Ein öffentlicher HTTPS-Hostname hinter einem TLS-terminierenden Reverse Proxy oder Ingress |
| Broker | NGSI-LD- oder NGSI-v2-Broker und IoT Agents, die über HTTPS unter öffentlichen Adressen erreichbar sind |

## Image beziehen

Release-Tags (`v*`) veröffentlichen ein Image unter `ghcr.io/sensifai-bv/ngsi-mcp-community` (Tags: Version, `major.minor`, `latest`). Sie können es auch selbst bauen:

```bash
docker build -t registry.example.eu/ngsi-mcp-community:0.1.0 .
docker push registry.example.eu/ngsi-mcp-community:0.1.0
```

Der Build hat zwei Stufen. Zuerst wird die Webkonsole gebaut (`npm ci`, `npm run check:i18n`, `npm run build`), anschließend wird das Python-Paket mit `uv sync --frozen --no-dev` installiert. Das Image läuft als unprivilegierter Benutzer `contextbridge` und stellt Port 8000 bereit. Der Entrypoint ist `contextbridge` mit dem Standardargument `--transport http`; der Health Check ruft `/healthz` auf.

## Produktionseinstellungen

Setzen Sie mindestens Folgendes (die vollständige Liste finden Sie unter [Konfiguration](configuration.md)):

```bash
APP_ENV=production
PUBLIC_APP_URL=https://mcp.example.eu
MCP_PUBLIC_URL=https://mcp.example.eu/mcp
MCP_ALLOWED_HOSTS=mcp.example.eu
MCP_ALLOWED_ORIGINS=https://mcp.example.eu
DATABASE_URL=postgresql+asyncpg://contextbridge:STRONG_PASSWORD@db.internal:5432/contextbridge

MCP_AUTH_MODE=oauth2
MCP_OAUTH_ISSUER=https://auth.example.eu/oidc
MCP_RESOURCE_AUDIENCE=https://mcp.example.eu/mcp
MCP_JWKS_URL=https://auth.example.eu/oidc/jwks
MCP_REQUIRED_SCOPES=ngsi:read

LOGTO_ENDPOINT=https://auth.example.eu
LOGTO_CLIENT_ID=...
LOGTO_CLIENT_SECRET=...
SESSION_SECRET=...            # mindestens 32 Zeichen, auf jedem Replikat identisch
BROKER_WEBHOOK_SECRET=...     # optionaler Fallback für Push-Benachrichtigungen von Brokern
```

Der Server prüft seine Konfiguration beim Start und beendet sich bei ungültigen Werten mit Exit-Code 2 und der Meldung `Configuration error`. Beispiele: `MCP_AUTH_MODE=oauth2` ohne Issuer oder Audience, nur ein Teil der `LOGTO_*`-Werte gesetzt, `SESSION_SECRET` kürzer als 32 Zeichen oder `stdio_local` in Kombination mit `APP_ENV=production`.

Setzen Sie `SESSION_SECRET` in jedem Fall. Andernfalls erzeugt jeder Prozess beim Start ein zufälliges Secret; Konsolensitzungen überstehen dann keinen Neustart und funktionieren nicht replikatübergreifend.

## Datenbank und Migrationen

Das Schema wird mit Alembic verwaltet (`migrations/`). Der Server migriert beim Start **nicht** selbst. Führen Sie die Migrationen deshalb vor dem ersten Start und vor dem Start jeder neuen Version aus:

```bash
# Aus einem Quellcode-Checkout
DATABASE_URL=postgresql+asyncpg://... uv run alembic upgrade head

# Mit dem Container-Image
docker run --rm -e DATABASE_URL=postgresql+asyncpg://... \
  --entrypoint /app/.venv/bin/alembic registry.example.eu/ngsi-mcp-community:0.1.0 upgrade head
```

`migrations/env.py` liest die Datenbank-URL aus `DATABASE_URL` und greift ersatzweise auf `sqlalchemy.url` in `alembic.ini` zurück, das auf die lokale Entwicklungsdatenbank verweist.

Beim Start legt der Server den Standard-Workspace (`DEFAULT_INSTALLATION_ID`) an, falls er noch nicht existiert. Ist `DATABASE_URL` nicht gesetzt, wird alles im Arbeitsspeicher gehalten und geht beim Neustart verloren. Das eignet sich nur für Tests.

## Docker Compose

`deploy/compose/docker-compose.yml` definiert `postgres`, `migrate` und `app`. Passen Sie die Datei für den Produktivbetrieb wie folgt an:

- Setzen Sie `POSTGRES_PASSWORD` und alle unter [Produktionseinstellungen](#produktionseinstellungen) aufgeführten Variablen. Ergänzen Sie diese im Service `app` (zum Beispiel in einer Override-Datei). Die Compose-Datei selbst übergibt nur wenige Variablen, und ihre Standardwerte sind für die Entwicklung gedacht.
- Entfernen Sie den veröffentlichten PostgreSQL-Port (`15432:5432`), sofern Sie ihn nicht benötigen.
- Stellen Sie dem Port von `app` einen Reverse Proxy voran (siehe [Reverse Proxy und TLS](#reverse-proxy-und-tls)).
- Sichern Sie das Volume `pg_data` (siehe [Betrieb](operations.md#datensicherung)).

## Kubernetes mit Helm

Das Chart liegt unter `deploy/helm/contextbridge-mcp`. Es enthält ein Deployment, einen Service, einen optionalen Ingress, ein optionales PodDisruptionBudget und eine NetworkPolicy.

1. Legen Sie ein Secret mit den sensiblen Einstellungen an. Das Chart lädt es per `envFrom` (Wert `existingSecretName`, Standard `contextbridge-mcp-secrets`):

   ```bash
   kubectl create secret generic contextbridge-mcp-secrets \
     --from-literal=DATABASE_URL='postgresql+asyncpg://...' \
     --from-literal=PUBLIC_APP_URL='https://mcp.example.eu' \
     --from-literal=MCP_PUBLIC_URL='https://mcp.example.eu/mcp' \
     --from-literal=MCP_ALLOWED_HOSTS='mcp.example.eu' \
     --from-literal=MCP_ALLOWED_ORIGINS='https://mcp.example.eu' \
     --from-literal=MCP_OAUTH_ISSUER='https://auth.example.eu/oidc' \
     --from-literal=MCP_RESOURCE_AUDIENCE='https://mcp.example.eu/mcp' \
     --from-literal=MCP_JWKS_URL='https://auth.example.eu/oidc/jwks' \
     --from-literal=LOGTO_ENDPOINT='https://auth.example.eu' \
     --from-literal=LOGTO_CLIENT_ID='...' \
     --from-literal=LOGTO_CLIENT_SECRET='...' \
     --from-literal=SESSION_SECRET='...'
   ```

2. Führen Sie die Datenbankmigrationen aus, zum Beispiel mit einem einmaligen Job, der dasselbe Image und dasselbe Secret verwendet:

   ```yaml
   apiVersion: batch/v1
   kind: Job
   metadata:
     name: contextbridge-mcp-migrate-0-1-0
   spec:
     backoffLimit: 1
     template:
       spec:
         restartPolicy: Never
         containers:
           - name: migrate
             image: registry.example.eu/ngsi-mcp-community:0.1.0
             command: ["/app/.venv/bin/alembic", "upgrade", "head"]
             envFrom:
               - secretRef:
                   name: contextbridge-mcp-secrets
   ```

3. Installieren Sie das Chart:

   ```bash
   helm upgrade --install ngsi-mcp deploy/helm/contextbridge-mcp \
     --set image.repository=ghcr.io/sensifai-bv/ngsi-mcp-community \
     --set image.tag=0.1.0 \
     --set ingress.enabled=true \
     --set ingress.hosts[0].host=mcp.example.eu \
     --set ingress.hosts[0].paths[0].path=/ \
     --set ingress.hosts[0].paths[0].pathType=Prefix
   ```

Wichtige Hinweise zum Chart:

- Setzen Sie immer `image.repository` und `image.tag` (zum Beispiel `ghcr.io/sensifai-bv/ngsi-mcp-community` und eine veröffentlichte Version). Verlassen Sie sich nicht auf das Standard-Image des Charts.
- `env` in `values.yaml` setzt nicht geheime Variablen (`APP_ENV`, `LOG_LEVEL`, `MCP_AUTH_MODE`, `MCP_REQUIRED_SCOPES`, `ALLOW_LOCAL_HTTP_BROKERS`).
- Der Container läuft ohne Root-Rechte mit schreibgeschütztem Root-Dateisystem, ohne jegliche Linux-Capabilities und mit dem Seccomp-Profil `RuntimeDefault`. `/tmp` ist ein `emptyDir`.
- Die Liveness-Probe ist `/healthz`, die Readiness-Probe `/readyz`.
- Die NetworkPolicy erlaubt eingehenden Verkehr auf Port 8000 (schränken Sie die Quellen mit `networkPolicy.ingressFrom` ein) sowie ausgehenden Verkehr zu den TCP-Ports 5432, 443 und 4318 und DNS. Ergänzen Sie Ports von Brokern, IoT Agents oder QuantumLeap, die nicht 443 sind, in `networkPolicy.extraEgressPorts`.
- **Betrieb mit mehreren Replikaten:** MCP-Streamable-HTTP-Sitzungen werden im Arbeitsspeicher des Pods gehalten, der sie angelegt hat. Konfigurieren Sie bei `replicaCount > 1` Session-Affinität am Ingress (Sticky Sessions), damit ein Client stets mit demselben Pod kommuniziert. Konsolensitzungen, Freigaben und Broker-Ereignisse werden in PostgreSQL gespeichert und funktionieren auf jedem Pod, solange `SESSION_SECRET` überall gleich ist.

## Reverse Proxy und TLS

Terminieren Sie TLS am Proxy oder Ingress und leiten Sie an Port 8000 weiter.

- **Host-Header:** `/mcp` ist gegen DNS-Rebinding geschützt. Der `Host`-Header, der beim Server ankommt, muss in `MCP_ALLOWED_HOSTS` aufgeführt sein, und `Origin`-Header von Browsern müssen in `MCP_ALLOWED_ORIGINS` stehen. Reichen Sie entweder den ursprünglichen `Host` durch oder tragen Sie den Hostnamen ein, den der Proxy sendet.
- **Streaming:** MCP Streamable HTTP kann Antworten als Server-Sent Events offen halten. Deaktivieren Sie das Response-Buffering für `/mcp` und erlauben Sie lange Lese-Timeouts. Bei nginx etwa mit `proxy_buffering off;` und `proxy_read_timeout 3600s;`.
- **Durchgängig HTTPS:** Beginnt `PUBLIC_APP_URL` mit `https://`, werden die Sitzungs- und OIDC-State-Cookies als `Secure` markiert.
- **Interne Endpunkte einschränken:** `/metrics` ist nicht authentifiziert. Machen Sie den Endpunkt nur in Ihrem Monitoring-Netz zugänglich.
- Der Server setzt bereits `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` und `Referrer-Policy: strict-origin-when-cross-origin`. Ergänzen Sie HSTS am Proxy.

Von der Anwendung bereitgestellte Pfade:

| Pfad | Zweck |
|---|---|
| `/mcp` | MCP-Streamable-HTTP-Endpunkt |
| `/.well-known/oauth-protected-resource/mcp` | OAuth-Protected-Resource-Metadaten (RFC 9728), über die MCP-Clients den Autorisierungsserver finden |
| `/api/v1/...` | Von der Webkonsole genutzte REST-API, einschließlich `/api/v1/auth/login`, `/api/v1/auth/callback` und `/api/v1/auth/logout` |
| `/webhooks/brokers/{broker_id}` und `/webhooks/installations/{installation_id}/brokers/{broker_id}` | Push-Benachrichtigungen von Brokern |
| `/healthz`, `/readyz`, `/metrics` | Betrieb (siehe [Betrieb](operations.md)) |
| `/`, `/connections`, `/tools`, `/access`, `/team`, `/usage`, `/audit`, `/settings`, `/docs`, … | Webkonsole (wird bereitgestellt, wenn `WEB_DIST_DIR` gesetzt ist; das Image setzt den Wert auf `/app/web/dist`) |

## OIDC-Provider einrichten (Logto)

Sensifai NGSI MCP nutzt den Identity Provider in zwei getrennten Rollen:

1. **Anmeldung an der Konsole.** Der Server ist ein vertraulicher OIDC-Client, der den Authorization Code Flow mit PKCE (S256), eine Nonce und ein State-Cookie verwendet. Konfiguriert wird er über die Variablen `LOGTO_*`.
2. **MCP-Resource-Server.** `/mcp` akzeptiert JWT-Access-Tokens, die für seine Audience ausgestellt wurden. Konfiguriert wird er über die Variablen `MCP_*`. Tokens werden nie an Broker weitergereicht.

### 1. Anwendung für die Webkonsole

Legen Sie in der Logto-Konsole eine Anwendung vom Typ **Traditional Web** an:

| Einstellung | Wert |
|---|---|
| Redirect URI | `https://mcp.example.eu/api/v1/auth/callback` (also `PUBLIC_APP_URL` + `/api/v1/auth/callback`) |
| Post sign-out redirect URI | `https://mcp.example.eu/` |
| App ID / App secret | `LOGTO_CLIENT_ID` / `LOGTO_CLIENT_SECRET` |

Setzen Sie `LOGTO_ENDPOINT` auf die Logto-Basis-URL **ohne** `/oidc`, zum Beispiel `https://auth.example.eu`. Der Server liest das Discovery-Dokument von `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`.

`LOGTO_SCOPES` ist standardmäßig `openid profile email`. Nur E-Mail-Adressen, die der Provider als verifiziert kennzeichnet, gelten als vertrauenswürdig. Einladungen sind an die eingeladene E-Mail-Adresse gebunden; stellen Sie daher sicher, dass die E-Mail-Adressen der Benutzer verifiziert sind.

**Rollen aus dem Provider (optional).** Enthält das ID-Token Rollennamen (`roles`, `realm_access.roles` oder `resource_access.<client_id>.roles`), erhält ein Benutzer bei der ersten Anmeldung die höchste passende Organisationsrolle: `owner`, `admin`, `approver`, `operator` oder `viewer`. Legen Sie in Logto Rollen mit diesen Namen an, weisen Sie sie Benutzern zu und ergänzen Sie `roles` in `LOGTO_SCOPES`. Danach ist die in der Datenbank gespeicherte Mitgliedschaft maßgeblich, und Administratoren ändern Rollen unter **Team & Organisation** (Team & Orgs).

### 2. API-Ressource für MCP

Legen Sie eine **API-Ressource** an:

| Einstellung | Wert |
|---|---|
| API identifier (Indikator) | `https://mcp.example.eu/mcp`. Muss `MCP_RESOURCE_AUDIENCE` entsprechen und in der Regel auch `MCP_PUBLIC_URL` |
| Berechtigungen | `ngsi:read` (alle Lesewerkzeuge), `ngsi:write` (Schreibwerkzeuge), `sdm:read` (`validate_sdm_entity`) |

Setzen Sie anschließend:

```bash
MCP_OAUTH_ISSUER=https://auth.example.eu/oidc
MCP_RESOURCE_AUDIENCE=https://mcp.example.eu/mcp
MCP_JWKS_URL=https://auth.example.eu/oidc/jwks
```

Setzen Sie `MCP_JWKS_URL` explizit. Bleibt der Wert leer, greift der Server auf `{MCP_OAUTH_ISSUER}/.well-known/jwks.json` zurück, das Logto nicht bereitstellt.

Vergeben Sie die Berechtigungen über Logto-Rollen, zum Beispiel eine Rolle „NGSI reader“ mit `ngsi:read` und `sdm:read` und eine Rolle „NGSI writer“, die zusätzlich `ngsi:write` enthält. Weisen Sie diese Rollen den Benutzern zu. `MCP_REQUIRED_SCOPES` (Standard `ngsi:read`) legt die Scopes fest, die jede MCP-Anfrage mitführen muss.

### 3. Anwendungen für KI-Clients

Logto bietet keine offene dynamische Client-Registrierung. Registrieren Sie für jeden KI-Client eine eigene Anwendung mit der Redirect-URI (Callback-URI), die der jeweilige Client dokumentiert. Tragen Sie die daraus resultierende Client-ID (und das Secret, falls der Client danach fragt) im KI-Client ein. Siehe [KI-Clients verbinden](connecting-ai-clients.md).

### Optionale Token-Claims

| Claim | Wirkung |
|---|---|
| `installation_id` oder `workspace_id` | Wählt den Workspace. Fehlt der Claim, wird der Standard-Workspace des Benutzers oder `DEFAULT_INSTALLATION_ID` verwendet |
| `tenants` oder `ngsild_tenants` | Beschränkt die NGSI-LD-Tenants bzw. FIWARE-Services, die der Aufrufer nutzen darf (Liste oder kommagetrennte Zeichenkette) |

### Andere OIDC-Provider

- **MCP-Resource-Server:** funktioniert mit jedem Provider, der JWT-Access-Tokens ausstellt, die mit RS256, ES256, ES384 oder ES512 signiert sind und `iss`, `aud`, `exp`, `sub` sowie einen `scope`-Claim (leerzeichengetrennte Zeichenkette oder Liste) enthalten. Setzen Sie `MCP_OAUTH_ISSUER`, `MCP_RESOURCE_AUDIENCE` und `MCP_JWKS_URL` entsprechend. Rollen-Claims von Keycloak werden ausgewertet.
- **Anmeldung an der Konsole:** Der Client liest das Discovery-Dokument von `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`. Das entspricht Logto. Ein anderer Provider ist nur nutzbar, wenn er sein Discovery-Dokument unter diesem Pfad bereitstellt.

## Upgrades

Siehe [Betrieb → Upgrades](operations.md#upgrades).
