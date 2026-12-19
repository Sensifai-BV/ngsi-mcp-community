# Connexion des clients d'IA

[English](../en/connecting-ai-clients.md) | [Deutsch](../de/connecting-ai-clients.md) | **Français**

Sensifai NGSI MCP parle le protocole MCP standard : tout client conforme fonctionne. Deux modes de connexion sont possibles.

| | Distant (HTTP + OAuth 2.1) | Local (STDIO) |
|---|---|---|
| Transport | Streamable HTTP sur `https://<host>/mcp` | Le client lance `contextbridge --transport stdio` comme sous-processus |
| Authentification | Jeton d'accès bearer émis par votre fournisseur OIDC (audience = `MCP_RESOURCE_AUDIENCE`) | Aucune (`MCP_AUTH_MODE=stdio_local`, interdit en production) |
| Utilisateurs | Plusieurs utilisateurs, chacun avec sa propre identité, son rôle et sa piste d'audit | Un développeur sur une machine |
| Écritures | Possibles (interrupteurs, `ngsi:write`, approbation) | Lecture seule (l'appelant STDIO ne détient que `ngsi:read` et `sdm:read`) |
| Réseau | Le serveur doit être joignable par le client. Les clients cloud (claude.ai, ChatGPT, Gemini web) exigent une adresse HTTPS publique | Rien n'écoute sur le réseau |

## Comment les clients distants trouvent le serveur d'autorisation

Les clients qui prennent en charge l'autorisation MCP commencent par une requête non authentifiée vers `/mcp`, reçoivent une réponse `401`, puis lisent les métadonnées de ressource protégée à l'adresse `/.well-known/oauth-protected-resource/mcp`. Ce document désigne `MCP_OAUTH_ISSUER` comme serveur d'autorisation et `MCP_PUBLIC_URL` comme ressource. Le client exécute alors le flux OAuth authorization code avec PKCE et demande un jeton pour cette ressource.

**Enregistrement des clients.** Logto ne propose pas d'enregistrement dynamique ouvert des clients. Pour chaque client d'IA, enregistrez dans Logto une application avec l'URL de callback du client, accordez-lui l'accès à la ressource API et saisissez l'identifiant client (et le secret, si le client en demande un) dans les paramètres « avancés » ou « client OAuth personnalisé » du client. Voir [Installation → Applications pour les clients d'IA](installation.md#3-applications-pour-les-clients-dia).

**Jetons statiques.** Certains clients ne savent envoyer qu'un en-tête fixe. Dans ce cas, obtenez un jeton d'accès pour la ressource API (par exemple auprès d'une application machine-to-machine Logto dotée d'un rôle qui accorde `ngsi:read`) et configurez `Authorization: Bearer <token>`. Les jetons expirent et doivent être renouvelés. Un jeton machine-to-machine n'est associé à aucune appartenance à une organisation : son sujet apparaît donc dans le journal d'audit sous la forme de l'identifiant client.

**Sélection d'un espace de travail.** L'espace de travail provient de la revendication de jeton `installation_id` / `workspace_id`, à défaut de l'espace par défaut de l'utilisateur. Un client peut aussi envoyer l'en-tête `X-ContextBridge-Workspace: <installation_id>`. L'appelant doit être membre de l'organisation de cet espace de travail.

Dans les exemples ci-dessous, remplacez `https://mcp.example.eu/mcp` par votre `MCP_PUBLIC_URL` et `/opt/ngsi-mcp-community` par le chemin de votre copie des sources.

## Claude

### Claude Desktop, en local (STDIO)

`claude_desktop_config.json` :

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

Les connexions de broker sont lues dans cette base de données : enregistrez-les donc d'abord dans la console web d'une instance HTTP qui utilise la même base. Voir [Démarrage rapide, parcours C](quickstart.md#parcours-c--stdio-pour-un-développeur-sans-jeton).

### Claude (claude.ai, Claude Desktop), connecteur personnalisé distant

1. Dans Claude, ouvrez **Settings → Connectors → Add custom connector**.
2. Saisissez un nom et l'URL du serveur `https://mcp.example.eu/mcp`.
3. Sous **Advanced settings**, saisissez l'identifiant client OAuth (et le secret) de l'application Logto que vous avez enregistrée pour Claude. Dans Logto, utilisez l'URL de callback de Claude `https://claude.ai/api/mcp/auth_callback` comme URI de redirection.
4. Connectez-vous et authentifiez-vous auprès de votre fournisseur d'identité.

Les connecteurs personnalisés sont appelés depuis le cloud d'Anthropic : le serveur doit donc disposer d'une adresse HTTPS publique.

### Claude Code

En distant :

```bash
claude mcp add --transport http sensifai-ngsi-mcp https://mcp.example.eu/mcp
# exécutez ensuite /mcp dans Claude Code pour vous authentifier
```

Si l'authentification OAuth via le client n'est pas possible, transmettez un jeton :

```bash
claude mcp add --transport http sensifai-ngsi-mcp https://mcp.example.eu/mcp \
  --header "Authorization: Bearer $NGSI_MCP_TOKEN"
```

En local :

```bash
claude mcp add sensifai-ngsi-mcp \
  --env APP_ENV=development --env MCP_AUTH_MODE=stdio_local \
  --env DATABASE_URL=postgresql+asyncpg://contextbridge:PASSWORD@127.0.0.1:5432/contextbridge \
  -- /opt/ngsi-mcp-community/.venv/bin/contextbridge --transport stdio
```

## ChatGPT

ChatGPT se connecte aux serveurs MCP distants en HTTPS. La possibilité d'ajouter un serveur MCP personnalisé dépend de votre offre ChatGPT et des paramètres de votre espace de travail.

1. Dans les paramètres des connecteurs ou des applications de ChatGPT, ajoutez un serveur MCP personnalisé.
2. Nom : *Sensifai NGSI MCP*. URL du serveur : `https://mcp.example.eu/mcp`. Authentification : **OAuth**.
3. Si ChatGPT demande un identifiant client OAuth, ouvrez les paramètres OAuth avancés et saisissez l'identifiant client de l'application Logto que vous avez enregistrée pour ChatGPT, avec l'URL de callback affichée par ChatGPT.
4. Terminez la connexion. ChatGPT liste alors les outils.

## Gemini CLI

`~/.gemini/settings.json`, en distant avec un jeton :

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

En local :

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

Exécutez `/mcp list` dans Gemini CLI pour vérifier la connexion. Les connecteurs web et entreprise de Gemini n'acceptent que le Streamable HTTP sur HTTPS, que ce serveur fournit sur `/mcp`.

## VS Code (mode agent de GitHub Copilot)

`.vscode/mcp.json` dans votre espace de travail, en distant (VS Code exécute le flux OAuth lorsque le serveur le demande) :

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

Avec un jeton à la place :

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

En local :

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

`~/.cursor/mcp.json` (global) ou `.cursor/mcp.json` (projet) :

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

Pour un usage local, remplacez l'entrée par `command`, `args` et `env`, comme dans l'exemple Gemini CLI.

## Ollama et autres modèles locaux

Ollama est un environnement d'exécution de modèles, pas un client MCP. Associez-le à un hôte MCP qui prend en charge les modèles Ollama (par exemple `mcphost` ou `ollmcp`), ou écrivez une petite passerelle avec le SDK Python MCP : listez les outils, transmettez leurs schémas à `/api/chat` d'Ollama sous la forme `tools`, exécutez via MCP les appels d'outils renvoyés par le modèle et réinjectez les résultats. Utilisez un modèle qui prend en charge l'appel d'outils (par exemple `qwen2.5` ou `llama3.1`).

```python
import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

headers = {"Authorization": f"Bearer {ACCESS_TOKEN}"}
async with httpx.AsyncClient(headers=headers) as hc:
    async with streamable_http_client("https://mcp.example.eu/mcp", http_client=hc) as (r, w):
        async with ClientSession(r, w) as mcp:
            await mcp.initialize()
            tools = await mcp.list_tools()  # 36 outils
            result = await mcp.call_tool("list_brokers", {})
```

## Premiers prompts conseillés

- « Quels brokers peux-tu joindre, et que peut faire chacun d'eux ? »
- « Liste les types d'entités sur orion-ld et décris le plus courant. »
- « Affiche la température des dernières 24 heures pour urn:ngsi-ld:WeatherObserved:Berlin-01, agrégée par heure. »
- « L'équipement sensor-17 n'envoie plus de données. Diagnostique-le. »
- « Montre-moi un aperçu du passage du statut de urn:ngsi-ld:ParkingSpot:12 à "free", puis applique-le. » (exige que les écritures soient activées, ainsi qu'une approbation humaine)

## Recommandations

- N'accordez que `ngsi:read` aux utilisateurs courants. Réservez `ngsi:write` aux quelques personnes qui en ont besoin, et laissez **Exiger l'approbation des écritures** activé.
- Laissez les suppressions désactivées sauf réel besoin.
- Dans les espaces de travail partagés des produits d'IA (Claude Team/Enterprise, ChatGPT Business et autres), le connecteur agit avec le jeton, le rôle et la piste d'audit propres à l'utilisateur connecté.
