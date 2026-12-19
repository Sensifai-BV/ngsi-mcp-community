# KI-Clients verbinden

[English](../en/connecting-ai-clients.md) | **Deutsch** | [Français](../fr/connecting-ai-clients.md)

Sensifai NGSI MCP spricht Standard-MCP, daher funktioniert jeder konforme Client. Es gibt zwei Verbindungsarten.

| | Entfernt (HTTP + OAuth 2.1) | Lokal (STDIO) |
|---|---|---|
| Transport | Streamable HTTP unter `https://<host>/mcp` | Der Client startet `contextbridge --transport stdio` als Unterprozess |
| Authentifizierung | Bearer-Access-Token Ihres OIDC-Providers (Audience = `MCP_RESOURCE_AUDIENCE`) | Keine (`MCP_AUTH_MODE=stdio_local`, in der Produktion nicht zulässig) |
| Benutzer | Viele Benutzer, jeweils mit eigener Identität, Rolle und eigenem Audit-Trail | Eine Entwicklerin bzw. ein Entwickler auf einem Rechner |
| Schreibzugriffe | Möglich (Schalter, `ngsi:write`, Freigabe) | Nur Lesezugriff (der STDIO-Aufrufer besitzt ausschließlich `ngsi:read` und `sdm:read`) |
| Netzwerk | Der Server muss für den Client erreichbar sein. Cloud-Clients (claude.ai, ChatGPT, Gemini im Web) benötigen öffentliches HTTPS | Es lauscht nichts im Netzwerk |

## Wie entfernte Clients den Autorisierungsserver finden

Clients mit Unterstützung für MCP-Autorisierung beginnen mit einer nicht authentifizierten Anfrage an `/mcp`, erhalten `401` und lesen die Protected-Resource-Metadaten unter `/.well-known/oauth-protected-resource/mcp`. Dieses Dokument nennt `MCP_OAUTH_ISSUER` als Autorisierungsserver und `MCP_PUBLIC_URL` als Ressource. Der Client durchläuft anschließend den OAuth Authorization Code Flow mit PKCE und fordert ein Token für diese Ressource an.

**Client-Registrierung.** Logto bietet keine offene dynamische Client-Registrierung. Registrieren Sie für jeden KI-Client eine Anwendung in Logto mit der Callback-URL des Clients, gewähren Sie Zugriff auf die API-Ressource und tragen Sie die Client-ID (und das Secret, falls der Client danach fragt) in den „erweiterten“ Einstellungen bzw. den Einstellungen für einen „benutzerdefinierten OAuth-Client“ des Clients ein. Siehe [Installation → Anwendungen für KI-Clients](installation.md#3-anwendungen-für-ki-clients).

**Statische Tokens.** Manche Clients können nur einen festen Header senden. Beschaffen Sie in diesem Fall ein Access-Token für die API-Ressource (zum Beispiel über eine Machine-to-Machine-Anwendung in Logto mit einer Rolle, die `ngsi:read` gewährt) und konfigurieren Sie `Authorization: Bearer <token>`. Tokens laufen ab und müssen erneuert werden. Ein Machine-to-Machine-Token hat keine Organisationsmitgliedschaft; sein Subject erscheint im Audit-Log daher als Client-ID.

**Workspace auswählen.** Der Workspace ergibt sich aus dem Token-Claim `installation_id` / `workspace_id`, andernfalls aus dem Standard des Benutzers. Ein Client kann auch den Header `X-ContextBridge-Workspace: <installation_id>` senden. Der Aufrufer muss Mitglied der Organisation dieses Workspace sein.

Ersetzen Sie in den folgenden Beispielen `https://mcp.example.eu/mcp` durch Ihre `MCP_PUBLIC_URL` und `/opt/ngsi-mcp-community` durch Ihren Checkout.

## Claude

### Claude Desktop, lokal (STDIO)

`claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "sensifai-ngsi-mcp": {
      "command": "/opt/ngsi-mcp-community/.venv/bin/contextbridge",
      "args": ["--transport", "stdio"],
      "env": {
        "APP_ENV": "development",
        "MCP_AUTH_MODE": "stdio_local",
        "DATABASE_URL": "postgresql+asyncpg://contextbridge:PASSWORD@127.0.0.1:5432/contextbridge"
      }
    }
  }
}
```

Die Broker-Verbindungen werden aus dieser Datenbank gelesen. Registrieren Sie sie daher zuerst in der Webkonsole einer HTTP-Instanz, die dieselbe Datenbank verwendet. Siehe [Schnellstart, Weg C](quickstart.md#weg-c-stdio-für-einzelentwickler-ohne-token).

### Claude (claude.ai, Claude Desktop), entfernter benutzerdefinierter Connector

1. Öffnen Sie in Claude **Settings → Connectors → Add custom connector**.
2. Geben Sie einen Namen und die Server-URL `https://mcp.example.eu/mcp` ein.
3. Tragen Sie unter **Advanced settings** die OAuth-Client-ID (und das Secret) der Logto-Anwendung ein, die Sie für Claude registriert haben. Verwenden Sie die Callback-URL von Claude, `https://claude.ai/api/mcp/auth_callback`, als Redirect-URI in Logto.
4. Stellen Sie die Verbindung her und melden Sie sich bei Ihrem Identity Provider an.

Benutzerdefinierte Connectoren werden aus der Cloud von Anthropic angesprochen; der Server benötigt daher eine öffentliche HTTPS-Adresse.

### Claude Code

Entfernt:

```bash
claude mcp add --transport http sensifai-ngsi-mcp https://mcp.example.eu/mcp
# anschließend /mcp in Claude Code ausführen, um sich zu authentifizieren
```

Ist OAuth über den Client nicht möglich, übergeben Sie ein Token:

```bash
claude mcp add --transport http sensifai-ngsi-mcp https://mcp.example.eu/mcp \
  --header "Authorization: Bearer $NGSI_MCP_TOKEN"
```

Lokal:

```bash
claude mcp add sensifai-ngsi-mcp \
  --env APP_ENV=development --env MCP_AUTH_MODE=stdio_local \
  --env DATABASE_URL=postgresql+asyncpg://contextbridge:PASSWORD@127.0.0.1:5432/contextbridge \
  -- /opt/ngsi-mcp-community/.venv/bin/contextbridge --transport stdio
```

## ChatGPT

ChatGPT verbindet sich über HTTPS mit entfernten MCP-Servern. Ob Sie einen benutzerdefinierten MCP-Server hinzufügen können, hängt von Ihrem ChatGPT-Tarif und den Einstellungen Ihres Workspace ab.

1. Fügen Sie in den Connector- bzw. App-Einstellungen von ChatGPT einen benutzerdefinierten MCP-Server hinzu.
2. Name: *Sensifai NGSI MCP*. Server-URL: `https://mcp.example.eu/mcp`. Authentifizierung: **OAuth**.
3. Fragt ChatGPT nach einer OAuth-Client-ID, öffnen Sie die erweiterten OAuth-Einstellungen und tragen Sie die Client-ID der Logto-Anwendung ein, die Sie für ChatGPT registriert haben – mit der Callback-URL, die ChatGPT anzeigt.
4. Schließen Sie die Anmeldung ab. ChatGPT listet daraufhin die Werkzeuge auf.

## Gemini CLI

`~/.gemini/settings.json`, entfernt mit Token:

```json
{
  "mcpServers": {
    "sensifai-ngsi-mcp": {
      "httpUrl": "https://mcp.example.eu/mcp",
      "headers": {
        "Authorization": "Bearer ${NGSI_MCP_TOKEN}"
      }
    }
  }
}
```

Lokal:

```json
{
  "mcpServers": {
    "sensifai-ngsi-mcp": {
      "command": "/opt/ngsi-mcp-community/.venv/bin/contextbridge",
      "args": ["--transport", "stdio"],
      "env": {
        "APP_ENV": "development",
        "MCP_AUTH_MODE": "stdio_local",
        "DATABASE_URL": "postgresql+asyncpg://contextbridge:PASSWORD@127.0.0.1:5432/contextbridge"
      }
    }
  }
}
```

Führen Sie in der Gemini CLI `/mcp list` aus, um die Verbindung zu prüfen. Die Web- und Enterprise-Connectoren von Gemini akzeptieren ausschließlich Streamable HTTP über HTTPS, das dieser Server unter `/mcp` bereitstellt.

## VS Code (GitHub Copilot im Agent-Modus)

`.vscode/mcp.json` in Ihrem Workspace, entfernt (VS Code führt den OAuth-Ablauf aus, sobald der Server ihn anfordert):

```json
{
  "servers": {
    "sensifai-ngsi-mcp": {
      "type": "http",
      "url": "https://mcp.example.eu/mcp"
    }
  }
}
```

Alternativ mit Token:

```json
{
  "inputs": [
    { "id": "ngsi-token", "type": "promptString", "description": "NGSI MCP access token", "password": true }
  ],
  "servers": {
    "sensifai-ngsi-mcp": {
      "type": "http",
      "url": "https://mcp.example.eu/mcp",
      "headers": { "Authorization": "Bearer ${input:ngsi-token}" }
    }
  }
}
```

Lokal:

```json
{
  "servers": {
    "sensifai-ngsi-mcp": {
      "type": "stdio",
      "command": "/opt/ngsi-mcp-community/.venv/bin/contextbridge",
      "args": ["--transport", "stdio"],
      "env": {
        "APP_ENV": "development",
        "MCP_AUTH_MODE": "stdio_local",
        "DATABASE_URL": "postgresql+asyncpg://contextbridge:PASSWORD@127.0.0.1:5432/contextbridge"
      }
    }
  }
}
```

## Cursor

`~/.cursor/mcp.json` (global) oder `.cursor/mcp.json` (Projekt):

```json
{
  "mcpServers": {
    "sensifai-ngsi-mcp": {
      "url": "https://mcp.example.eu/mcp",
      "headers": { "Authorization": "Bearer YOUR_TOKEN" }
    }
  }
}
```

Für die lokale Nutzung ersetzen Sie den Eintrag durch `command`, `args` und `env` wie im Beispiel für die Gemini CLI.

## Ollama und andere lokale Modelle

Ollama ist eine Laufzeitumgebung für Modelle, kein MCP-Client. Kombinieren Sie es mit einem MCP-Host, der Ollama-Modelle unterstützt (zum Beispiel `mcphost` oder `ollmcp`), oder schreiben Sie mit dem MCP Python SDK eine kleine Brücke: Werkzeuge auflisten, deren Schemas als `tools` an `/api/chat` von Ollama übergeben, die vom Modell zurückgegebenen Werkzeugaufrufe über MCP ausführen und die Ergebnisse zurückspielen. Verwenden Sie ein Modell mit Unterstützung für Tool Calling (zum Beispiel `qwen2.5` oder `llama3.1`).

```python
import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

headers = {"Authorization": f"Bearer {ACCESS_TOKEN}"}
async with httpx.AsyncClient(headers=headers) as hc:
    async with streamable_http_client("https://mcp.example.eu/mcp", http_client=hc) as (r, w):
        async with ClientSession(r, w) as mcp:
            await mcp.initialize()
            tools = await mcp.list_tools()  # 36 Werkzeuge
            result = await mcp.call_tool("list_brokers", {})
```

## Gute erste Prompts

- „Welche Broker kannst du erreichen, und was kann jeder davon?“
- „Liste die Entitätstypen auf orion-ld auf und beschreibe den häufigsten.“
- „Zeige die Temperatur der letzten 24 Stunden für urn:ngsi-ld:WeatherObserved:Berlin-01, stündlich aggregiert.“
- „Das Gerät sensor-17 sendet keine Daten mehr. Diagnostiziere es.“
- „Zeige mir eine Vorschau, wie der Status von urn:ngsi-ld:ParkingSpot:12 auf ‚free‘ gesetzt wird, und führe es dann aus.“ (erfordert aktivierte Schreibzugriffe und eine menschliche Freigabe)

## Empfehlungen

- Geben Sie Benutzern im Alltag nur `ngsi:read`. Gewähren Sie `ngsi:write` den wenigen, die es benötigen, und lassen Sie **Freigabe für Schreibzugriffe erforderlich** aktiviert.
- Lassen Sie das Löschen deaktiviert, sofern es nicht wirklich benötigt wird.
- In gemeinsam genutzten Workspaces von KI-Produkten (Claude Team/Enterprise, ChatGPT Business und andere) handelt der Connector mit dem eigenen Token, der Rolle und dem Audit-Trail des angemeldeten Benutzers.
