# Sensifai NGSI MCP – Community Edition

[English](../en/index.md) | [Deutsch](../de/index.md) | **Français**

Sensifai NGSI MCP est un serveur à code source disponible [Model Context Protocol](https://modelcontextprotocol.io) (MCP) qui donne aux assistants d'IA un accès encadré aux données de contexte FIWARE. Claude, ChatGPT, Gemini, VS Code, Cursor, les agents basés sur Ollama et tout autre client MCP peuvent découvrir les brokers, interroger les entités et leur historique, inspecter les équipements IoT et parcourir les relations des jumeaux numériques. Ils peuvent aussi écrire des données, mais uniquement via des interrupteurs qu'un administrateur active, et avec une approbation humaine pour chaque modification.

La Community Edition est distribuée sous Business Source License 1.1. Elle est gratuite pour l'évaluation, le développement, les tests et l'usage non commercial ; tout usage commercial nécessite une licence Sensifai (voir [Licence](editions.md#licence)).

## Documentation

| Page | Contenu |
|---|---|
| [Démarrage rapide](quickstart.md) | Exécution en local, connexion d'un premier broker, connexion de Claude Desktop |
| [Installation](installation.md) | Installation en production : Docker Compose, Helm, PostgreSQL, TLS, fournisseur OIDC |
| [Configuration](configuration.md) | Toutes les variables d'environnement, avec leur valeur par défaut |
| [Fonctionnalités](features.md) | Tout ce que fait la Community Edition |
| [Outils MCP](mcp-tools.md) | Référence des 36 outils et des 3 ressources |
| [Connexion des clients d'IA](connecting-ai-clients.md) | Claude, ChatGPT, Gemini CLI, VS Code, Cursor, Ollama |
| [Sécurité](security.md) | Modèle de sécurité et liste de contrôle de durcissement |
| [Exploitation](operations.md) | Contrôles de santé, métriques, traces, journaux, sauvegardes, mises à niveau |
| [Éditions](editions.md) | Comparaison entre Community et Business |
| [FAQ et dépannage](faq.md) | Questions fréquentes et codes d'erreur |

## Systèmes pris en charge

| Back end | Protocole | Clé fournisseur | Remarques |
|---|---|---|---|
| FIWARE Orion-LD | NGSI-LD | `orion-ld` | Pas d'API temporelle NGSI-LD |
| Scorpio | NGSI-LD | `scorpio` | API temporelle prise en charge |
| Stellio | NGSI-LD | `stellio` | API temporelle prise en charge |
| FIWARE Orion (v2) | NGSI-v2 | `orion-v2` | Séries temporelles via une URL QuantumLeap facultative |
| FIWARE IoT Agents | API northbound de l'IoT Agent | – | Protocoles `json`, `ul`, `lwm2m`, `lorawan`, `opcua` |

Le serveur ne présume jamais qu'un broker prend en charge une fonctionnalité. Il sonde chaque broker et enregistre une matrice de capacités (requêtes géographiques, `scopeQ`, API temporelle, `pick`/`omit`, format concis, etc.). Si un outil a besoin d'une capacité dont le broker est dépourvu, il renvoie `CAPABILITY_UNSUPPORTED` au lieu de procéder par supposition.

## Fonctionnement

1. **Le client d'IA s'authentifie.** Un client distant obtient un jeton d'accès OAuth 2.1 auprès de votre fournisseur d'identité et appelle `https://<host>/mcp` avec `Authorization: Bearer …`. Le serveur vérifie la signature du jeton à l'aide du JWKS du fournisseur, ainsi que l'émetteur, l'audience, l'expiration et les scopes. Les installations locales mono-utilisateur peuvent utiliser STDIO à la place, sans jeton (voir [Démarrage rapide](quickstart.md)).
2. **L'appelant est identifié.** Le sujet du jeton est rapproché d'une appartenance à une organisation, qui fournit le rôle (`owner`, `admin`, `approver`, `operator` ou `viewer`). L'espace de travail provient de la revendication `installation_id` ou de l'en-tête `X-ContextBridge-Workspace`, à défaut de l'espace par défaut.
3. **Les contrôles de politique et d'autorisation s'exécutent.** Chaque appel d'outil passe, dans l'ordre, par : les interrupteurs d'autorisation de l'installation gérés dans la console, les interrupteurs propres au broker, le scope requis (`ngsi:read`, `ngsi:write` ou `sdm:read`), le rôle dans l'organisation, l'isolation des locataires (tenants NGSI-LD), les capacités du broker et, pour les écritures, l'approbation humaine.
4. **Un adaptateur de broker effectue l'appel.** Un adaptateur propre au fournisseur (Orion-LD, Scorpio, Stellio, Orion v2 ou IoT Agent) construit la requête. Les identifiants sont résolus à partir de références à des variables d'environnement, et le transport HTTP revérifie chaque adresse IP résolue au regard de la politique SSRF au moment de la connexion. Le jeton de l'appelant n'est jamais transmis au broker.
5. **Les résultats reviennent bornés.** Les réponses sont paginées, limitées en taille et signalées lorsqu'elles sont tronquées. Chaque appel est inscrit au journal d'audit et comptabilisé dans les métriques.
6. **Les événements remontent.** Les brokers peuvent envoyer des notifications d'abonnement à `/webhooks/brokers/{broker_id}`. Le serveur les authentifie au moyen d'un secret partagé, les stocke, invalide les résultats de requêtes en cache et notifie les clients MCP abonnés via la ressource `events://brokers/{broker_id}`.

## Architecture

Le code suit une architecture hexagonale (ports et adaptateurs) sous `src/contextbridge/` :

- `domain/` : règles métier pures (autorisation, locataires, approbations, plans, planificateur de requêtes, graphe sémantique). Aucune entrée/sortie.
- `ports/` : interfaces dont dépend l'application.
- `application/` : `ContextBridgeService`, qui orchestre chaque cas d'usage et applique la politique et l'audit.
- `adapters/inbound/` : le serveur MCP (`mcp/`) et l'API REST FastAPI, la connexion OIDC et les webhooks (`http/`).
- `adapters/outbound/` : adaptateurs de broker (`ngsi_ld/`), adaptateur IoT Agent, dépôt PostgreSQL et bus d'événements durable, magasin de secrets, client OIDC et catalogue Smart Data Models hors ligne.
- `infrastructure/` : configuration, journalisation, OpenTelemetry et métriques.

```mermaid
flowchart LR
    subgraph Clients["AI clients"]
        C1["Claude / ChatGPT / Gemini<br/>(remote, HTTPS + OAuth 2.1)"]
        C2["Claude Desktop / IDE<br/>(local, STDIO)"]
    end
    IdP["OIDC / OAuth 2.1 provider<br/>(e.g. Logto)"]
    subgraph Server["Sensifai NGSI MCP"]
        MCP["MCP server<br/>/mcp (Streamable HTTP) or STDIO"]
        API["REST API + web console<br/>/api/v1, /"]
        WH["Broker webhooks<br/>/webhooks/brokers/{id}"]
        SVC["ContextBridgeService<br/>permissions · roles · scopes · tenants<br/>approvals · audit · cache"]
        ADP["Adapters<br/>Orion-LD · Scorpio · Stellio<br/>Orion v2 + QuantumLeap · IoT Agents"]
        SSRF["SSRF-guarded HTTP transport"]
    end
    DB[("PostgreSQL<br/>config · audit · approvals<br/>events · sessions")]
    subgraph FIWARE["FIWARE"]
        B1["NGSI-LD brokers"]
        B2["Orion v2 / QuantumLeap"]
        B3["IoT Agents"]
    end
    C1 -- "Bearer token" --> MCP
    C2 --> MCP
    C1 -. "sign-in" .-> IdP
    API -. "OIDC login (PKCE)" .-> IdP
    MCP --> SVC
    API --> SVC
    SVC --> ADP --> SSRF
    SSRF --> B1 & B2 & B3
    SVC <--> DB
    B1 & B2 -- "subscription notifications" --> WH
    WH --> DB
    WH -- "resource updated" --> MCP
```

## Synthèse des fonctionnalités

- **36 outils MCP et 3 ressources MCP** pour la découverte, la lecture d'entités, les requêtes temporelles, les abonnements, les événements des brokers, les écritures encadrées, les IoT Agents, les graphes de jumeaux numériques, les Smart Data Models, la planification de requêtes et la vérification des modifications. Voir [Outils MCP](mcp-tools.md).
- **Lecture seule par défaut.** Les écritures d'entités, les suppressions et les écritures d'abonnements restent désactivées tant qu'un administrateur ne les a pas activées, pour l'ensemble de l'installation puis broker par broker.
- **Approbation humaine pour chaque écriture.** Chaque écriture renvoie un `approval_id` lié au SHA-256 de la charge utile exacte. Un approbateur la confirme dans la console, puis l'agent relance l'appel avec cet identifiant. Les approbations sont à usage unique et expirent au bout de 10 minutes.
- **Serveur de ressources OAuth 2.1** pour `/mcp` (audience RFC 8707, métadonnées de ressource protégée RFC 9728, JWKS) et **connexion OIDC avec PKCE** pour la console web.
- **Organisations, espaces de travail et rôles** : owner, admin, approver, operator et viewer. Les viewers ne peuvent jamais écrire.
- **Isolation des locataires** pour les tenants NGSI-LD et les services FIWARE.
- **Protection SSRF**, **références de secret** au lieu d'identifiants stockés, et **liste d'autorisation de `@context` JSON-LD** hors ligne.
- **Journal d'audit** de chaque appel et de chaque décision, **métriques Prometheus**, traces et métriques **OpenTelemetry**, et journaux JSON structurés avec masquage des données sensibles.
- **Console web** (React) pour les connexions, les autorisations, les approbations, l'équipe, l'audit et les paramètres, disponible en anglais, en allemand et en français.
- **Déploiement** avec Docker, Docker Compose ou Helm, sur PostgreSQL avec migrations Alembic.

Limites de la Community Edition : 1 organisation, 1 espace de travail, 5 sièges, 3 brokers et 1 IoT Agent, avec des appels MCP illimités. Voir [Éditions](editions.md).
