# Connecting AI clients

**English** | [Deutsch](../de/connecting-ai-clients.md) | [Français](../fr/connecting-ai-clients.md)

Sensifai NGSI MCP speaks standard MCP, so any compliant client works. There are two ways to connect.

| | Remote (HTTP + OAuth 2.1) | Local (STDIO) |
|---|---|---|
| Transport | Streamable HTTP at `https://<host>/mcp` | Client starts `contextbridge --transport stdio` as a subprocess |
| Authentication | Bearer access token from your OIDC provider (audience = `MCP_RESOURCE_AUDIENCE`) | None (`MCP_AUTH_MODE=stdio_local`, not allowed in production) |
| Users | Many users, each with their own identity, role and audit trail | One developer on one machine |
| Writes | Possible (switches, `ngsi:write`, approval) | Read-only (the STDIO caller has `ngsi:read` and `sdm:read` only) |
| Network | Server must be reachable by the client. Cloud clients (claude.ai, ChatGPT, Gemini web) need public HTTPS | Nothing listens on the network |

## How remote clients find the authorization server

Clients that support MCP authorization start with an unauthenticated request to `/mcp`, receive `401`, and read the protected-resource metadata at `/.well-known/oauth-protected-resource/mcp`. That document names `MCP_OAUTH_ISSUER` as the authorization server and `MCP_PUBLIC_URL` as the resource. The client then runs the OAuth authorization-code flow with PKCE and requests a token for that resource.

**Client registration.** Logto has no open dynamic client registration. For each AI client, register an application in Logto with the client's callback URL, grant access to the API resource and enter the client ID (and secret, if the client asks for one) in the client's "advanced" or "custom OAuth client" settings. See [Installation → Applications for AI clients](installation.md#3-applications-for-ai-clients).

**Static tokens.** Some clients can only send a fixed header. In that case, obtain an access token for the API resource (for example from a Logto machine-to-machine application with a role that grants `ngsi:read`) and configure `Authorization: Bearer <token>`. Tokens expire and must be renewed. A machine-to-machine token has no organization membership, so its subject appears in the audit log as the client ID.

**Selecting a workspace.** The workspace comes from the token claim `installation_id` / `workspace_id`, otherwise from the user's default. A client can also send the header `X-ContextBridge-Workspace: <installation_id>`. The caller must be a member of that workspace's organization.

In the examples below, replace `https://mcp.example.eu/mcp` with your `MCP_PUBLIC_URL` and `/opt/ngsi-mcp-community` with your checkout.

## Claude

### Claude Desktop, local (STDIO)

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

The broker connections are read from that database, so register them first in the web console of an HTTP instance that uses the same database. See [Quickstart, path C](quickstart.md#path-c-stdio-for-one-developer-no-token).

### Claude (claude.ai, Claude Desktop), remote custom connector

1. In Claude, open **Settings → Connectors → Add custom connector**.
2. Enter a name and the server URL `https://mcp.example.eu/mcp`.
3. Under **Advanced settings**, enter the OAuth client ID (and secret) of the Logto application you registered for Claude. Use Claude's callback URL `https://claude.ai/api/mcp/auth_callback` as the redirect URI in Logto.
4. Connect and sign in with your identity provider.

Custom connectors are reached from Anthropic's cloud, so the server needs a public HTTPS address.

### Claude Code

Remote:

```bash
claude mcp add --transport http sensifai-ngsi-mcp https://mcp.example.eu/mcp
# then run /mcp inside Claude Code to authenticate
```

If OAuth through the client is not possible, pass a token:

```bash
claude mcp add --transport http sensifai-ngsi-mcp https://mcp.example.eu/mcp \
  --header "Authorization: Bearer $NGSI_MCP_TOKEN"
```

Local:

```bash
claude mcp add sensifai-ngsi-mcp \
  --env APP_ENV=development --env MCP_AUTH_MODE=stdio_local \
  --env DATABASE_URL=postgresql+asyncpg://contextbridge:PASSWORD@127.0.0.1:5432/contextbridge \
  -- /opt/ngsi-mcp-community/.venv/bin/contextbridge --transport stdio
```

## ChatGPT

ChatGPT connects to remote MCP servers over HTTPS. Whether you can add a custom MCP server depends on your ChatGPT plan and workspace settings.

1. In ChatGPT's connector or app settings, add a custom MCP server.
2. Name: *Sensifai NGSI MCP*. Server URL: `https://mcp.example.eu/mcp`. Authentication: **OAuth**.
3. If ChatGPT asks for an OAuth client ID, open the advanced OAuth settings and enter the client ID of the Logto application you registered for ChatGPT, with the callback URL ChatGPT shows.
4. Complete the sign-in. ChatGPT then lists the tools.

## Gemini CLI

`~/.gemini/settings.json`, remote with a token:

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

Local:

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

Run `/mcp list` in Gemini CLI to check the connection. Gemini's web and enterprise connectors accept only Streamable HTTP over HTTPS, which this server provides at `/mcp`.

## VS Code (GitHub Copilot agent mode)

`.vscode/mcp.json` in your workspace, remote (VS Code runs the OAuth flow when the server asks for it):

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

With a token instead:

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

Local:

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

`~/.cursor/mcp.json` (global) or `.cursor/mcp.json` (project):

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

For local use, replace the entry with `command`, `args` and `env` as in the Gemini CLI example.

## Ollama and other local models

Ollama is a model runtime, not an MCP client. Pair it with an MCP host that supports Ollama models (for example `mcphost` or `ollmcp`), or write a small bridge with the MCP Python SDK: list the tools, pass their schemas to Ollama's `/api/chat` as `tools`, run the tool calls the model returns through MCP, and feed the results back. Use a model with tool-calling support (for example `qwen2.5` or `llama3.1`).

```python
import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

headers = {"Authorization": f"Bearer {ACCESS_TOKEN}"}
async with httpx.AsyncClient(headers=headers) as hc:
    async with streamable_http_client("https://mcp.example.eu/mcp", http_client=hc) as (r, w):
        async with ClientSession(r, w) as mcp:
            await mcp.initialize()
            tools = await mcp.list_tools()  # 36 tools
            result = await mcp.call_tool("list_brokers", {})
```

## Good first prompts

- "Which brokers can you reach, and what can each of them do?"
- "List the entity types on orion-ld and describe the most common one."
- "Show the last 24 hours of temperature for urn:ngsi-ld:WeatherObserved:Berlin-01, aggregated per hour."
- "Device sensor-17 stopped sending data. Diagnose it."
- "Preview setting the status of urn:ngsi-ld:ParkingSpot:12 to 'free', then do it." (needs writes to be turned on, and a human approval)

## Recommendations

- Give everyday users only `ngsi:read`. Grant `ngsi:write` to the few who need it, and keep **Require write approval** on.
- Keep deletes off unless they are really needed.
- In shared workspaces of AI products (Claude Team/Enterprise, ChatGPT Business and others), the connector acts with the signed-in user's own token, role and audit trail.
