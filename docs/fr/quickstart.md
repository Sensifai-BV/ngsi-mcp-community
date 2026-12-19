# Démarrage rapide

[English](../en/quickstart.md) | [Deutsch](../de/quickstart.md) | **Français**

Cette page vous permet de faire tourner Sensifai NGSI MCP sur votre machine, d'y connecter un premier broker et de le relier à Claude Desktop. Pour une installation en production, consultez [Installation](installation.md).

## Choisir un parcours

| Parcours | Prérequis | Adapté pour |
|---|---|---|
| **A. Depuis les sources, avec la console web** | Python 3.13 ou 3.14, [uv](https://docs.astral.sh/uv/), Node.js 22+, Docker, un fournisseur OIDC | Essayer le produit complet en local, y compris avec des brokers locaux |
| **B. Docker Compose** | Docker, un fournisseur OIDC, des brokers joignables en HTTPS public | Un essai rapide entièrement en conteneurs |
| **C. STDIO pour un développeur** | La base de données du parcours A, avec des brokers déjà enregistrés | Claude Desktop ou un IDE sur votre propre machine, sans jeton |

Les trois parcours nécessitent PostgreSQL pour stocker les connexions de broker. Le fichier Compose fourni en inclut une instance.

> **Brokers sur votre propre machine.** La protection SSRF n'autorise que les brokers en HTTPS public. Avec `ALLOW_LOCAL_HTTP_BROKERS=true`, le HTTP simple vers `localhost`, `127.0.0.1` et `[::1]` est également autorisé. Les adresses de réseaux privés, y compris les réseaux bridge de Docker, restent bloquées. Pour utiliser des brokers locaux, exécutez le serveur sur l'hôte (parcours A) et publiez les ports des brokers sur localhost.

## Avant de commencer, créer une application OIDC

La console web authentifie les utilisateurs via OpenID Connect. Les clients MCP distants utilisent des jetons d'accès OAuth 2.1 émis par le même fournisseur. Le serveur est conçu et testé avec [Logto](https://logto.io), en version Logto Cloud ou auto-hébergée. Pour un test local, configurez les éléments suivants dans votre tenant Logto :

1. Une application **Traditional Web** avec l'URI de redirection `http://127.0.0.1:8000/api/v1/auth/callback` (parcours A) ou `http://127.0.0.1:18000/api/v1/auth/callback` (parcours B), et l'URI de redirection après déconnexion `http://127.0.0.1:8000/` (ou `:18000/`). Notez son App ID et son App secret.
2. Une **ressource API** dont l'indicateur est l'URL MCP, par exemple `http://127.0.0.1:8000/mcp`, avec les permissions `ngsi:read`, `ngsi:write` et `sdm:read`.

La section [Installation → Fournisseur OIDC](installation.md#configuration-du-fournisseur-oidc-logto) détaille chaque paramètre.

## Parcours A – depuis les sources, avec la console web

```bash
git clone https://github.com/Sensifai-BV/ngsi-mcp-community.git
cd ngsi-mcp-community

# 1. PostgreSQL (publié sur 127.0.0.1:15432)
docker compose -f deploy/compose/docker-compose.yml up -d postgres

# 2. Facultatif : brokers FIWARE locaux (Orion-LD :11026, Scorpio :19090, Stellio :18083,
#    Orion v2 :11027, QuantumLeap :18668, IoT Agent JSON :14041)
docker compose -f scripts/preflight/compose.brokers.yml up -d

# 3. Dépendances Python et schéma de la base de données
uv sync
uv run alembic upgrade head      # alembic.ini pointe déjà vers la base de données Compose

# 4. Construction de la console web
(cd web && npm ci && npm run build)
```

Créez un fichier, par exemple `local.env` (ne le versionnez pas) :

```bash
APP_ENV=development
DATABASE_URL=postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge
WEB_DIST_DIR=web/dist
ALLOW_LOCAL_HTTP_BROKERS=true

PUBLIC_APP_URL=http://127.0.0.1:8000
MCP_PUBLIC_URL=http://127.0.0.1:8000/mcp

# Clients MCP distants (serveur de ressources OAuth 2.1)
MCP_AUTH_MODE=oauth2
MCP_OAUTH_ISSUER=https://YOUR-TENANT.logto.app/oidc
MCP_JWKS_URL=https://YOUR-TENANT.logto.app/oidc/jwks
MCP_RESOURCE_AUDIENCE=http://127.0.0.1:8000/mcp

# Connexion à la console web
LOGTO_ENDPOINT=https://YOUR-TENANT.logto.app
LOGTO_CLIENT_ID=your-app-id
LOGTO_CLIENT_SECRET=your-app-secret
SESSION_SECRET=replace-with-at-least-32-random-characters
```

Démarrez le serveur :

```bash
set -a; source local.env; set +a
uv run contextbridge --transport http
```

Ouvrez <http://127.0.0.1:8000> et connectez-vous. Si votre fournisseur n'envoie aucune revendication de rôle, le premier utilisateur qui se connecte est enregistré comme propriétaire de l'organisation par défaut et reçoit le rôle `admin`. Chaque nouvel utilisateur ultérieur sans revendication de rôle reçoit également `admin` : restreignez donc l'inscription au niveau du fournisseur (voir [Sécurité](security.md#connexion-à-la-console-oidc)).

### Connecter votre premier broker

1. Allez dans **Connexions → Ajouter un broker**.
2. Saisissez un **identifiant de broker** (lettres, chiffres, `.`, `_`, `-`), un nom d'affichage, le **fournisseur** (`orion-ld`, `scorpio`, `stellio` ou `orion-v2`) et l'**URL de base**, par exemple `http://127.0.0.1:11026` pour l'Orion-LD local.
3. Si le broker exige une authentification, choisissez un mode d'authentification et saisissez une **référence de secret** telle que `bearer-env://ORION_TOKEN`, jamais le jeton lui-même. La variable doit être définie dans l'environnement du serveur. Voir [Sécurité → Références de secret](security.md#références-de-secret).
4. Laissez pour l'instant les interrupteurs d'écriture désactivés et enregistrez.
5. Ouvrez la connexion et cliquez sur **Test**. Le serveur sonde le broker et enregistre sa version et sa matrice de capacités.

La Community Edition autorise jusqu'à 3 connexions de broker.

### Essayer avec un client MCP

Tout client MCP distant peut désormais se connecter à `http://127.0.0.1:8000/mcp` avec un jeton d'accès émis pour l'audience `http://127.0.0.1:8000/mcp` et comportant le scope `ngsi:read`. Voir [Connexion des clients d'IA](connecting-ai-clients.md). Pour tester sans client d'IA, utilisez le [MCP Inspector](https://github.com/modelcontextprotocol/inspector).

## Parcours B – Docker Compose

`deploy/compose/docker-compose.yml` construit l'image (console web incluse) et démarre trois services : `postgres`, `migrate` (exécute une fois `alembic upgrade head`) et `app`. L'application est publiée sur le **port 18000**.

Le fichier Compose ne définit que quelques variables. Placez les autres dans `deploy/compose/docker-compose.override.yml`, que Docker Compose charge automatiquement lorsque vous le lancez depuis ce répertoire :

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

Ouvrez <http://127.0.0.1:18000>, connectez-vous et ajoutez un broker comme décrit dans le parcours A. Le broker doit être joignable depuis le conteneur en HTTPS public (voir la remarque en haut de cette page).

> `MCP_OAUTH_ISSUER` n'a pas de valeur par défaut et doit être défini, faute de quoi l'application s'arrête avec une erreur de configuration. Les valeurs par défaut de Compose pour `PUBLIC_APP_URL`, `MCP_PUBLIC_URL` et `MCP_RESOURCE_AUDIENCE` utilisent le port 8000, alors que Compose publie l'application sur le port 18000. C'est pourquoi le fichier d'override ci-dessus les redéfinit.

## Parcours C – STDIO pour un développeur (sans jeton)

En mode STDIO, le client d'IA lance le serveur comme sous-processus et communique avec lui via stdin et stdout. Rien n'écoute sur le réseau et aucun jeton OAuth n'intervient, c'est pourquoi `MCP_AUTH_MODE=stdio_local` est refusé lorsque `APP_ENV=production`.

Le processus STDIO lit les connexions de broker dans PostgreSQL, mais ne dispose pas de sa propre console web. Enregistrez d'abord les brokers, soit via la console du parcours A en utilisant le même `DATABASE_URL`, soit avec l'utilitaire de développement `scripts/run_local_fiware_mcp.py --serve`. Cet utilitaire enregistre les trois brokers NGSI-LD locaux définis dans `scripts/preflight/compose.brokers.yml` et ne nécessite aucun fournisseur OIDC.

L'appelant STDIO ne détient que les scopes `ngsi:read` et `sdm:read` : il s'agit donc d'une session en lecture seule. Les outils d'écriture échouent avec `INSUFFICIENT_SCOPE` tant que l'installation exige le scope `ngsi:write`, ce qui est le cas par défaut.

### Connecter Claude Desktop

Modifiez `claude_desktop_config.json` (Claude Desktop → Settings → Developer → Edit Config) :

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

Redémarrez Claude Desktop, puis posez par exemple ces questions :

> Liste mes brokers FIWARE et montre-moi les capacités de local-orion-ld.

> Trouve toutes les entités WeatherObserved dans un rayon de 2 km autour de 13.405, 52.52.

Le serveur écrit ses journaux au format JSON sur stderr, de sorte qu'ils ne se mélangent jamais au protocole MCP sur stdout.

## Étapes suivantes

- [Activez les écritures encadrées](features.md#écritures-encadrées) et essayez le circuit d'approbation.
- [Connectez ChatGPT, Gemini, VS Code ou Cursor](connecting-ai-clients.md).
- [Durcissez l'installation](security.md#liste-de-contrôle-de-durcissement) avant de l'exposer.
