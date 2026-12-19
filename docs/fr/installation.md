# Installation

[English](../en/installation.md) | [Deutsch](../de/installation.md) | **Français**

Cette page décrit une installation en production. Pour un essai en local, consultez le [Démarrage rapide](quickstart.md).

## Prérequis

| Composant | Exigence |
|---|---|
| Environnement d'exécution | L'image de conteneur construite à partir du `Dockerfile` (Python 3.14, utilisateur non root), ou Python 3.13/3.14 avec `uv` |
| Base de données | PostgreSQL (le fichier Compose utilise PostgreSQL 17) avec le pilote `asyncpg` |
| Identité | Un fournisseur OIDC / OAuth 2.1. Le serveur est conçu et testé avec Logto (voir [Configuration du fournisseur OIDC](#configuration-du-fournisseur-oidc-logto)) |
| Réseau | Un nom d'hôte HTTPS public derrière un reverse proxy ou un ingress assurant la terminaison TLS |
| Brokers | Brokers NGSI-LD ou NGSI-v2 et IoT Agents joignables en HTTPS sur des adresses publiques |

## Obtenir l'image

Les tags de version (`v*`) publient une image sur `ghcr.io/sensifai-bv/ngsi-mcp-community` (tags : version, `major.minor`, `latest`). Vous pouvez aussi la construire vous-même :

```bash
docker build -t registry.example.eu/ngsi-mcp-community:0.1.0 .
docker push registry.example.eu/ngsi-mcp-community:0.1.0
```

La construction comporte deux étapes. Elle construit d'abord la console web (`npm ci`, `npm run check:i18n`, `npm run build`), puis installe le paquet Python avec `uv sync --frozen --no-dev`. L'image s'exécute sous l'utilisateur non privilégié `contextbridge` et expose le port 8000. Son point d'entrée est `contextbridge` avec l'argument par défaut `--transport http`, et son contrôle de santé appelle `/healthz`.

## Paramètres de production

Définissez au minimum les variables suivantes (la liste complète figure dans [Configuration](configuration.md)) :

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
SESSION_SECRET=...            # au moins 32 caractères, identique sur chaque réplica
BROKER_WEBHOOK_SECRET=...     # valeur de repli facultative pour les notifications push des brokers
```

Le serveur vérifie sa configuration au démarrage et s'arrête avec le code 2 et un message `Configuration error` en cas d'anomalie. Par exemple : `MCP_AUTH_MODE=oauth2` sans émetteur ni audience, seule une partie des valeurs `LOGTO_*` définie, `SESSION_SECRET` de moins de 32 caractères, ou `stdio_local` combiné à `APP_ENV=production`.

Définissez toujours `SESSION_SECRET`. En son absence, chaque processus génère un secret aléatoire au démarrage : les sessions de la console ne survivent alors pas à un redémarrage et ne fonctionnent pas d'un réplica à l'autre.

## Base de données et migrations

Le schéma est géré avec Alembic (`migrations/`). Le serveur n'effectue **pas** de migration au démarrage : exécutez donc les migrations avant le premier démarrage et avant de démarrer chaque nouvelle version :

```bash
# Depuis une copie des sources
DATABASE_URL=postgresql+asyncpg://... uv run alembic upgrade head

# Avec l'image de conteneur
docker run --rm -e DATABASE_URL=postgresql+asyncpg://... \
  --entrypoint /app/.venv/bin/alembic registry.example.eu/ngsi-mcp-community:0.1.0 upgrade head
```

`migrations/env.py` lit l'URL de la base de données dans `DATABASE_URL` et se rabat sur `sqlalchemy.url` dans `alembic.ini`, qui pointe vers la base de développement locale.

Au démarrage, le serveur crée l'espace de travail par défaut (`DEFAULT_INSTALLATION_ID`) s'il n'existe pas encore. Si `DATABASE_URL` n'est pas défini, tout est conservé en mémoire et perdu au redémarrage. Cela ne convient qu'aux tests.

## Docker Compose

`deploy/compose/docker-compose.yml` définit `postgres`, `migrate` et `app`. Adaptez-le pour la production comme suit :

- Définissez `POSTGRES_PASSWORD` et toutes les variables listées sous [Paramètres de production](#paramètres-de-production). Ajoutez-les au service `app` (par exemple dans un fichier d'override). Le fichier Compose ne transmet lui-même que quelques variables, et ses valeurs par défaut sont prévues pour le développement.
- Supprimez le port PostgreSQL publié (`15432:5432`) si vous n'en avez pas besoin.
- Placez un reverse proxy devant le port de `app` (voir [Reverse proxy et TLS](#reverse-proxy-et-tls)).
- Sauvegardez le volume `pg_data` (voir [Exploitation](operations.md#sauvegardes)).

## Kubernetes avec Helm

Le chart se trouve dans `deploy/helm/contextbridge-mcp`. Il contient un Deployment, un Service, un Ingress facultatif, un PodDisruptionBudget facultatif et une NetworkPolicy.

1. Créez un Secret contenant les paramètres sensibles. Le chart le charge avec `envFrom` (valeur `existingSecretName`, par défaut `contextbridge-mcp-secrets`) :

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

2. Exécutez les migrations de la base de données, par exemple avec un Job ponctuel utilisant la même image et le même Secret :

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

3. Installez le chart :

   ```bash
   helm upgrade --install ngsi-mcp deploy/helm/contextbridge-mcp \
     --set image.repository=ghcr.io/sensifai-bv/ngsi-mcp-community \
     --set image.tag=0.1.0 \
     --set ingress.enabled=true \
     --set ingress.hosts[0].host=mcp.example.eu \
     --set ingress.hosts[0].paths[0].path=/ \
     --set ingress.hosts[0].paths[0].pathType=Prefix
   ```

Points à connaître sur le chart :

- Définissez toujours `image.repository` et `image.tag` (par exemple `ghcr.io/sensifai-bv/ngsi-mcp-community` et une version publiée). Ne vous fiez pas à l'image par défaut du chart.
- `env` dans `values.yaml` définit les variables non secrètes (`APP_ENV`, `LOG_LEVEL`, `MCP_AUTH_MODE`, `MCP_REQUIRED_SCOPES`, `ALLOW_LOCAL_HTTP_BROKERS`).
- Le conteneur s'exécute sans privilèges root, avec un système de fichiers racine en lecture seule, toutes les capabilities Linux retirées et le profil seccomp `RuntimeDefault`. `/tmp` est un `emptyDir`.
- La sonde de vivacité (liveness) est `/healthz` et la sonde de disponibilité (readiness) est `/readyz`.
- La NetworkPolicy autorise le trafic entrant sur le port 8000 (restreignez les sources avec `networkPolicy.ingressFrom`) et le trafic sortant vers les ports TCP 5432, 443 et 4318, ainsi que le DNS. Ajoutez à `networkPolicy.extraEgressPorts` les ports des brokers, IoT Agents ou QuantumLeap autres que 443.
- **Exécution de plusieurs réplicas :** les sessions MCP Streamable HTTP sont conservées dans la mémoire du pod qui les a créées. Avec `replicaCount > 1`, configurez l'affinité de session au niveau de l'ingress (sessions persistantes, ou « sticky sessions ») afin qu'un client continue de dialoguer avec le même pod. Les sessions de la console, les approbations et les événements des brokers sont stockés dans PostgreSQL et fonctionnent sur tous les pods, à condition que `SESSION_SECRET` soit identique partout.

## Reverse proxy et TLS

Terminez TLS au niveau du proxy ou de l'ingress et redirigez vers le port 8000.

- **En-tête Host :** `/mcp` est protégé contre le DNS rebinding. L'en-tête `Host` qui parvient au serveur doit figurer dans `MCP_ALLOWED_HOSTS`, et les en-têtes `Origin` des navigateurs dans `MCP_ALLOWED_ORIGINS`. Conservez l'en-tête `Host` d'origine ou listez le nom d'hôte transmis par le proxy.
- **Streaming :** MCP Streamable HTTP peut maintenir les réponses ouvertes sous forme de server-sent events. Désactivez la mise en tampon des réponses pour `/mcp` et autorisez des délais de lecture longs. Avec nginx, par exemple, utilisez `proxy_buffering off;` et `proxy_read_timeout 3600s;`.
- **HTTPS partout :** lorsque `PUBLIC_APP_URL` commence par `https://`, les cookies de session et d'état OIDC sont marqués `Secure`.
- **Restreindre les points de terminaison internes :** `/metrics` n'a pas d'authentification. Ne l'exposez qu'à votre réseau de supervision.
- Le serveur définit déjà `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` et `Referrer-Policy: strict-origin-when-cross-origin`. Ajoutez HSTS au niveau du proxy.

Chemins servis par l'application :

| Chemin | Rôle |
|---|---|
| `/mcp` | Point de terminaison MCP Streamable HTTP |
| `/.well-known/oauth-protected-resource/mcp` | Métadonnées de ressource protégée OAuth (RFC 9728), utilisées par les clients MCP pour trouver le serveur d'autorisation |
| `/api/v1/...` | API REST utilisée par la console web, y compris `/api/v1/auth/login`, `/api/v1/auth/callback` et `/api/v1/auth/logout` |
| `/webhooks/brokers/{broker_id}` et `/webhooks/installations/{installation_id}/brokers/{broker_id}` | Notifications push des brokers |
| `/healthz`, `/readyz`, `/metrics` | Exploitation (voir [Exploitation](operations.md)) |
| `/`, `/connections`, `/tools`, `/access`, `/team`, `/usage`, `/audit`, `/settings`, `/docs`, … | Console web (servie lorsque `WEB_DIST_DIR` est défini ; l'image le définit à `/app/web/dist`) |

## Configuration du fournisseur OIDC (Logto)

Sensifai NGSI MCP utilise le fournisseur d'identité dans deux rôles distincts :

1. **Connexion à la console.** Le serveur est un client OIDC confidentiel qui utilise le flux authorization code avec PKCE (S256), un nonce et un cookie d'état. Il est configuré via les variables `LOGTO_*`.
2. **Serveur de ressources MCP.** `/mcp` accepte les jetons d'accès JWT émis pour son audience. Il est configuré via les variables `MCP_*`. Les jetons ne sont jamais transmis aux brokers.

### 1. Application pour la console web

Dans la console Logto, créez une application de type **Traditional Web** :

| Paramètre | Valeur |
|---|---|
| Redirect URI | `https://mcp.example.eu/api/v1/auth/callback` (c'est-à-dire `PUBLIC_APP_URL` + `/api/v1/auth/callback`) |
| Post sign-out redirect URI | `https://mcp.example.eu/` |
| App ID / App secret | `LOGTO_CLIENT_ID` / `LOGTO_CLIENT_SECRET` |

Définissez `LOGTO_ENDPOINT` sur l'URL de base de Logto **sans** `/oidc`, par exemple `https://auth.example.eu`. Le serveur lit le document de découverte à l'adresse `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`.

`LOGTO_SCOPES` vaut par défaut `openid profile email`. Seules les adresses e-mail que le fournisseur marque comme vérifiées sont considérées comme fiables. Les invitations sont liées à l'adresse e-mail invitée : veillez donc à ce que les utilisateurs disposent d'adresses vérifiées.

**Rôles fournis par le fournisseur (facultatif).** Si le jeton d'identité contient des noms de rôles (`roles`, `realm_access.roles` ou `resource_access.<client_id>.roles`), un utilisateur qui se connecte pour la première fois reçoit le rôle d'organisation correspondant le plus élevé : `owner`, `admin`, `approver`, `operator` ou `viewer`. Avec Logto, créez des rôles portant ces noms, attribuez-les aux utilisateurs et ajoutez `roles` à `LOGTO_SCOPES`. Par la suite, c'est l'appartenance enregistrée dans la base de données qui fait foi, et les administrateurs modifient les rôles dans **Équipe & Orgs**.

### 2. Ressource API pour MCP

Créez une **ressource API** :

| Paramètre | Valeur |
|---|---|
| Identifiant d'API (indicateur) | `https://mcp.example.eu/mcp`. Il doit être égal à `MCP_RESOURCE_AUDIENCE`, et normalement aussi à `MCP_PUBLIC_URL` |
| Permissions | `ngsi:read` (tous les outils de lecture), `ngsi:write` (outils d'écriture), `sdm:read` (`validate_sdm_entity`) |

Puis définissez :

```bash
MCP_OAUTH_ISSUER=https://auth.example.eu/oidc
MCP_RESOURCE_AUDIENCE=https://mcp.example.eu/mcp
MCP_JWKS_URL=https://auth.example.eu/oidc/jwks
```

Définissez `MCP_JWKS_URL` explicitement. Si vous le laissez vide, le serveur se rabat sur `{MCP_OAUTH_ISSUER}/.well-known/jwks.json`, que Logto ne sert pas.

Accordez les permissions via des rôles Logto, par exemple un rôle « NGSI reader » avec `ngsi:read` et `sdm:read`, et un rôle « NGSI writer » qui y ajoute `ngsi:write`. Attribuez-les aux utilisateurs. `MCP_REQUIRED_SCOPES` (par défaut `ngsi:read`) liste les scopes que chaque requête MCP doit porter.

### 3. Applications pour les clients d'IA

Logto ne propose pas d'enregistrement dynamique ouvert des clients. Enregistrez une application pour chaque client d'IA, avec l'URI de redirection (callback) documentée par ce client. Saisissez ensuite dans le client d'IA l'identifiant client obtenu (et le secret, si le client en demande un). Voir [Connexion des clients d'IA](connecting-ai-clients.md).

### Revendications de jeton facultatives

| Revendication | Effet |
|---|---|
| `installation_id` ou `workspace_id` | Sélectionne l'espace de travail. En son absence, l'espace de travail par défaut de l'utilisateur ou `DEFAULT_INSTALLATION_ID` est utilisé |
| `tenants` ou `ngsild_tenants` | Restreint les tenants NGSI-LD ou les services FIWARE que l'appelant peut utiliser (liste ou chaîne séparée par des virgules) |

### Autres fournisseurs OIDC

- **Serveur de ressources MCP :** fonctionne avec tout fournisseur qui émet des jetons d'accès JWT signés en RS256, ES256, ES384 ou ES512 et contenant `iss`, `aud`, `exp`, `sub` et une revendication `scope` (chaîne séparée par des espaces ou liste). Définissez `MCP_OAUTH_ISSUER`, `MCP_RESOURCE_AUDIENCE` et `MCP_JWKS_URL` en conséquence. Les revendications de rôle de Keycloak sont reconnues.
- **Connexion à la console :** le client lit le document de découverte à l'adresse `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`. Cela correspond à Logto. Un autre fournisseur ne peut être utilisé que s'il sert son document de découverte à ce chemin.

## Mise à niveau

Voir [Exploitation → Mises à niveau](operations.md#mises-à-niveau).
