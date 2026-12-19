# Configuration

[English](../en/configuration.md) | [Deutsch](../de/configuration.md) | **Français**

Toute la configuration provient de variables d'environnement. Les noms sont sensibles à la casse. Le serveur ne lit **pas** de fichier `.env` de lui-même : exportez les variables, transmettez-les avec `docker run -e` / `--env-file`, ou placez-les dans un bloc `environment:` de Compose ou dans un Secret Kubernetes. Le fichier `.env.example` du dépôt sert de modèle.

Les paramètres sont validés au démarrage. Une valeur invalide arrête le serveur avec le code de sortie 2 et un message `Configuration error: …`.

Les autorisations d'exécution (lectures, requêtes temporelles, écritures, suppressions, écritures d'abonnements, exigence d'approbation) ne sont **pas** des variables d'environnement. Les administrateurs les gèrent dans la console web ; voir [Fonctionnalités → Écritures encadrées](features.md#écritures-encadrées).

## Application et réseau

| Variable | Valeur par défaut | Description |
|---|---|---|
| `APP_ENV` | `production` | `development`, `test` ou `production`. `production` interdit `MCP_AUTH_MODE=stdio_local`. |
| `PUBLIC_APP_URL` | `http://127.0.0.1:8000` | URL de base publique de la console web. Sert à construire l'URI de redirection OIDC (`/api/v1/auth/callback`) et l'URL après déconnexion. Les cookies sont marqués `Secure` lorsqu'elle commence par `https://`. |
| `MCP_PUBLIC_URL` | `http://127.0.0.1:8000/mcp` | URL publique du point de terminaison MCP. Publiée comme `resource` dans les métadonnées de ressource protégée OAuth. |
| `PORT` | `8000` | Port d'écoute HTTP (1–65535). |
| `BIND_HOST` | `0.0.0.0` | Adresse d'écoute en mode HTTP. |
| `MCP_ALLOWED_HOSTS` | `127.0.0.1:8000,localhost:8000` | Valeurs d'en-tête `Host` acceptées sur `/mcp` (protection contre le DNS rebinding). Liste séparée par des virgules ou liste JSON. Alias : `ALLOWED_HOSTS`. |
| `MCP_ALLOWED_ORIGINS` | `http://127.0.0.1:8000,http://localhost:8000` | Origines de navigateur acceptées sur `/mcp` et pour les requêtes de la console qui modifient l'état (contrôle same-origin). Liste séparée par des virgules ou liste JSON. Alias : `ALLOWED_ORIGINS`. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` ou `ERROR`. |
| `WEB_DIST_DIR` | *(vide)* | Répertoire contenant la console web construite (`web/dist`). S'il est vide, la console n'est pas servie. L'image de conteneur définit `/app/web/dist`. |
| `DEFAULT_INSTALLATION_ID` | `default` | Identifiant de l'espace de travail par défaut, utilisé lorsqu'un jeton ne porte aucune revendication `installation_id`/`workspace_id` et pour `/webhooks/brokers/{broker_id}`. Créé au démarrage s'il n'existe pas. |

## Brokers et webhooks

| Variable | Valeur par défaut | Description |
|---|---|---|
| `ALLOW_LOCAL_HTTP_BROKERS` | `false` | Autorise également le `http://` simple et les hôtes `localhost`, `127.0.0.1` et `::1` pour les brokers, les IoT Agents et QuantumLeap. Les adresses privées et internes restent bloquées. Réservé au développement. |
| `BROKER_WEBHOOK_SECRET` | *(vide)* | Secret partagé que les brokers présentent sur `/webhooks/...`. Utilisé lorsqu'un broker n'a pas son propre `webhook_secret_ref`. Si aucun des deux n'est défini, les notifications push de ce broker sont rejetées avec `503 WEBHOOK_NOT_CONFIGURED`. |
| `SECRET_REF_REQUIRED_PREFIX` | *(vide)* | S'il est défini (par exemple `CB_BROKER_`), chaque référence de secret doit désigner une variable d'environnement commençant par ce préfixe. Lu lors de la validation ou de la résolution d'une référence. |

## Base de données

| Variable | Valeur par défaut | Description |
|---|---|---|
| `DATABASE_URL` | *(vide)* | URL SQLAlchemy, par exemple `postgresql+asyncpg://user:pass@host:5432/contextbridge`. Si elle est vide, un stockage en mémoire est utilisé : rien n'est conservé d'un redémarrage à l'autre (réservé aux tests et aux essais STDIO). |
| `DATABASE_POOL_SIZE` | `5` | Taille du pool de connexions (1–50). Alias : `DB_POOL_SIZE`. |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` | `10` | Accepté et validé (1–60). Non appliqué aux connexions dans la version actuelle. |

## Connexion à la console web (OIDC)

| Variable | Valeur par défaut | Description |
|---|---|---|
| `LOGTO_ENDPOINT` | *(vide)* | URL de base du tenant Logto, **sans** `/oidc` (par exemple `https://auth.example.eu`). Le document de découverte est lu à l'adresse `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`. |
| `LOGTO_CLIENT_ID` | *(vide)* | Identifiant client de l'application Traditional Web. |
| `LOGTO_CLIENT_SECRET` | *(vide)* | Secret client. Conservé uniquement côté serveur. |
| `LOGTO_SCOPES` | `openid profile email` | Scopes demandés à la connexion. Ajoutez `roles` pour recevoir les noms de rôles depuis Logto. |
| `SESSION_SECRET` | *(aléatoire par processus)* | Clé servant à signer le cookie `cb_session`. Au moins 32 caractères. Définissez-la en production et conservez-la identique sur chaque réplica. |

`LOGTO_ENDPOINT`, `LOGTO_CLIENT_ID` et `LOGTO_CLIENT_SECRET` doivent être définis ensemble. Si aucun n'est défini, `/api/v1/auth/login` répond `503 OIDC_NOT_CONFIGURED`.

## Authentification MCP (serveur de ressources OAuth 2.1)

| Variable | Valeur par défaut | Description |
|---|---|---|
| `MCP_AUTH_MODE` | `oauth2` | `oauth2` : `/mcp` exige un jeton bearer valide. `stdio_local` : aucun jeton, l'appelant est un opérateur local en lecture seule. Requis pour `--transport stdio`, interdit avec `APP_ENV=production`. |
| `MCP_OAUTH_ISSUER` | *(vide)* | `iss` attendu des jetons d'accès, et serveur d'autorisation annoncé dans les métadonnées de ressource protégée. Requis avec `oauth2`. |
| `MCP_RESOURCE_AUDIENCE` | *(vide)* | `aud` attendu (indicateur de ressource RFC 8707), normalement égal à `MCP_PUBLIC_URL`. Requis avec `oauth2`. |
| `MCP_JWKS_URL` | `{MCP_OAUTH_ISSUER}/.well-known/jwks.json` | JWKS utilisé pour vérifier la signature des jetons. Pour Logto, utilisez `{LOGTO_ENDPOINT}/oidc/jwks`. |
| `MCP_REQUIRED_SCOPES` | `ngsi:read` | Scopes, séparés par des espaces, que chaque requête MCP doit porter. Certains outils ajoutent leur propre exigence (`ngsi:write` pour les écritures, `sdm:read` pour `validate_sdm_entity`). |

## Observabilité et audit

| Variable | Valeur par défaut | Description |
|---|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | *(vide)* | URL de base d'un collecteur OTLP/HTTP, par exemple `http://otel-collector:4318`. Les traces sont envoyées vers `/v1/traces` et les métriques vers `/v1/metrics` (OTLP JSON). Une valeur vide désactive l'export. |
| `OTEL_SERVICE_NAME` | `sensifai-ngsi-mcp` | Attribut de ressource `service.name`. |
| `AUDIT_RETENTION_DAYS` | `90` | Accepté et validé (1–3650). Non appliqué dans la version actuelle : la durée de conservation est enregistrée par organisation (30 jours dans la Community Edition). Voir [Exploitation → Conservation des enregistrements d'audit](operations.md#conservation-des-enregistrements-daudit). |

## Ligne de commande

```text
contextbridge [--transport {http,stdio}]
```

| Option | Par défaut | Description |
|---|---|---|
| `--transport http` | oui | Démarre le serveur FastAPI/Uvicorn : MCP Streamable HTTP sur `/mcp`, API REST, console web, webhooks, santé et métriques. |
| `--transport stdio` | | Exécute le serveur MCP sur stdin/stdout pour un client local. Exige `MCP_AUTH_MODE=stdio_local`. |

## Exemple de fichier `.env` pour la production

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
CB_BROKER_ORION_TOKEN=...     # référencé depuis la console sous la forme bearer-env://CB_BROKER_ORION_TOKEN

OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318
OTEL_SERVICE_NAME=sensifai-ngsi-mcp
```
