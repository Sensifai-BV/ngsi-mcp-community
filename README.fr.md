# Sensifai NGSI MCP – Community Edition

[English](README.md) | [Deutsch](README.de.md) | **Français**

[![License: BSL 1.1](https://img.shields.io/badge/License-BSL_1.1-orange.svg)](LICENSE)
[![CI](https://github.com/Sensifai-BV/ngsi-mcp-community/actions/workflows/ci.yml/badge.svg)](https://github.com/Sensifai-BV/ngsi-mcp-community/actions/workflows/ci.yml)
![Python 3.13 | 3.14](https://img.shields.io/badge/python-3.13%20%7C%203.14-blue)
![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP%20%7C%20STDIO-purple)

Sensifai NGSI MCP est un serveur à code source disponible [Model Context Protocol](https://modelcontextprotocol.io) qui relie les assistants d'IA aux données de contexte FIWARE. Avec lui, Claude, ChatGPT, Gemini, VS Code, Cursor et les agents basés sur Ollama peuvent découvrir les brokers NGSI-LD et NGSI-v2, interroger les entités et leur historique, inspecter les IoT Agents et leurs équipements, et parcourir les relations des jumeaux numériques. Chaque appel passe par OAuth 2.1, des contrôles de rôle et de locataire, et le journal d'audit. Les écritures sont possibles, mais seulement après activation par un administrateur. Chaque écriture exige en outre une confirmation explicite et une approbation humaine dans la console web.

## Fonctionnalités

- **Brokers :** Orion-LD, Scorpio et Stellio (NGSI-LD), Orion (NGSI-v2) avec séries temporelles QuantumLeap, ainsi que les IoT Agents FIWARE. Les capacités de chaque broker sont sondées, jamais supposées.
- **36 outils MCP et 3 ressources :** découverte, requêtes d'entités et géographiques, requêtes temporelles et agrégations, souscriptions, événements des brokers en temps réel, écritures encadrées, diagnostic des équipements IoT, graphes de relations et hiérarchies d'actifs, Smart Data Models hors ligne, planification de requêtes, prévisualisation et vérification des modifications.
- **Écritures encadrées :** lecture seule par défaut, avec des interrupteurs d'autorisation par installation et par broker. Les `viewer` ne peuvent jamais écrire, et chaque écriture exige une approbation humaine à usage unique, liée au SHA-256 de la charge utile.
- **Sécurité :** serveur de ressources OAuth 2.1 pour `/mcp` (liaison d'audience, JWKS, scopes `ngsi:read`/`ngsi:write`), connexion OIDC à la console avec PKCE, isolation des locataires, protection SSRF avec vérification des adresses IP à la connexion, références de secret plutôt que des identifiants stockés, et liste d'autorisation hors ligne pour les contextes JSON-LD.
- **Console web** en français, anglais et allemand pour les connexions, autorisations, approbations, équipe, audit et paramètres.
- **Exploitation :** Docker, Docker Compose et Helm, PostgreSQL avec migrations Alembic, métriques Prometheus, OpenTelemetry et journaux JSON structurés.
- **Architecture :** Python 3.13/3.14, FastAPI, le SDK MCP officiel et une conception hexagonale (`domain`, `ports`, `application`, `adapters`).

## Démarrage rapide

```bash
git clone https://github.com/Sensifai-BV/ngsi-mcp-community.git
cd ngsi-mcp-community
docker compose -f deploy/compose/docker-compose.yml up -d postgres
uv sync && uv run alembic upgrade head
(cd web && npm ci && npm run build)
# définir les variables d'environnement décrites dans docs/fr/quickstart.md, puis :
uv run contextbridge --transport http
```

Ouvrez <http://127.0.0.1:8000>, connectez-vous via votre fournisseur OIDC, ajoutez un broker dans **Connexions**, puis configurez votre client d'IA sur `http://127.0.0.1:8000/mcp`. Un développeur seul, sans fournisseur d'identité, peut laisser Claude Desktop ou un IDE lancer le serveur en local via STDIO (`contextbridge --transport stdio` avec `MCP_AUTH_MODE=stdio_local`).

Le **[démarrage rapide](docs/fr/quickstart.md)** décrit la procédure complète, y compris Docker Compose et Claude Desktop.

## Documentation

| | |
|---|---|
| [Présentation et architecture](docs/fr/index.md) | [Fonctionnalités](docs/fr/features.md) |
| [Démarrage rapide](docs/fr/quickstart.md) | [Référence des outils MCP](docs/fr/mcp-tools.md) |
| [Installation (Compose, Helm, OIDC)](docs/fr/installation.md) | [Connecter les clients d'IA](docs/fr/connecting-ai-clients.md) |
| [Configuration](docs/fr/configuration.md) | [Sécurité](docs/fr/security.md) |
| [Exploitation](docs/fr/operations.md) | [Éditions](docs/fr/editions.md) |
| [FAQ et dépannage](docs/fr/faq.md) | |

## Éditions

- **Community Edition** (ce dépôt) : code source disponible sous Business Source License 1.1. Gratuite pour l'évaluation, le développement, les tests et l'usage non commercial ; **tout usage commercial nécessite une licence Sensifai**. C'est la passerelle complète de lecture, de requêtes temporelles et d'écritures encadrées pour une équipe : 1 organisation, 1 espace de travail, 5 sièges, 3 brokers et 1 IoT Agent, avec des appels MCP illimités et une durée de conservation d'audit de 30 jours.
- **Business Edition** : commerciale, hébergée par Sensifai ou auto-hébergée sous licence. Elle ajoute les approbations selon le principe des quatre yeux (une autre personne doit approuver), les requêtes fédérées sur de nombreux brokers, l'actionnement des équipements IoT, le masquage d'attributs ABAC, les politiques externes OPA et ODRL, l'export d'audit, des organisations, brokers et sièges illimités, ainsi que le support de Sensifai.

Consultez la page [Éditions](docs/fr/editions.md) ou contactez-nous : <https://sensifai.com/en/contact>.

## Contribuer

Les contributions sont les bienvenues. [CONTRIBUTING.md](CONTRIBUTING.md) (en anglais) décrit l'environnement de développement, les règles de codage et le processus de pull request. Ce projet applique un [code de conduite](CODE_OF_CONDUCT.md).

## Sécurité

Merci de ne pas signaler les vulnérabilités dans des issues publiques, mais par e-mail à **info@sensifai.com**, comme indiqué dans [SECURITY.md](SECURITY.md).

## Licence

Distribué sous [Business Source License 1.1](LICENSE) (BSL), une licence à code source disponible. Vous pouvez copier, modifier et redistribuer le code, l'utiliser pour l'évaluation, le développement et les tests, et l'exploiter en production à des fins non commerciales. **Tout usage commercial, y compris l'exploitation en production par des entreprises, administrations et collectivités et l'offre sous forme de service hébergé, nécessite une licence commerciale Sensifai :** <https://sensifai.com/en/contact>. Détails dans [Éditions › Licence](docs/fr/editions.md#licence).

Chaque version passe sous licence Apache 2.0 quatre ans après sa publication (version actuelle : 19/12/2030).
