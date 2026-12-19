# Sécurité

[English](../en/security.md) | [Deutsch](../de/security.md) | **Français**

Sensifai NGSI MCP s'interpose entre les assistants d'IA et les données de contexte opérationnelles. Son principe de conception est le **refus par défaut** (fail closed) : tout ce qui n'est pas explicitement autorisé est refusé, et chaque décision est auditée.

## Vue d'ensemble des couches

| Couche | Mécanisme |
|---|---|
| Point de terminaison MCP `/mcp` | Jetons bearer OAuth 2.1 (JWT) : signature via JWKS, `iss`, `aud`, `exp` et scopes. Protection contre le DNS rebinding (hôtes et origines autorisés) |
| Console web | Flux OIDC authorization code avec PKCE (S256), nonce et cookie d'état lié au navigateur. Sessions côté serveur. Contrôles same-origin |
| Autorisation | Rôles d'organisation, interrupteurs d'autorisation de l'installation et des brokers, scopes, groupes, isolation des locataires (tenants NGSI-LD) |
| Écritures | `confirm` explicite, approbation humaine à usage unique liée à l'empreinte de la charge utile, outils d'aperçu et de vérification |
| Appels sortants | Protection SSRF avec contrôle des adresses IP à la connexion. Identifiants uniquement via des références de secret. Les jetons des appelants ne sont jamais transmis |
| Événements entrants | Secret de webhook par broker, comparaison en temps constant, contrôles de taille et de locataire |
| Données | Contextes JSON-LD hors ligne avec liste d'autorisation. Masquage des secrets dans les journaux, les abonnements et les données des équipements |
| Traçabilité | Journal d'audit de chaque appel et de chaque décision, métriques et traces |

## Authentification MCP (OAuth 2.1)

- Avec `MCP_AUTH_MODE=oauth2` (valeur par défaut), `/mcp` fait office de serveur de ressources OAuth 2.1. Chaque requête doit comporter `Authorization: Bearer <JWT>`.
- Le jeton est vérifié à l'aide du JWKS publié à `MCP_JWKS_URL` (algorithmes RS256, ES256, ES384, ES512). `iss` doit être égal à `MCP_OAUTH_ISSUER`, et `aud` à `MCP_RESOURCE_AUDIENCE` (liaison d'audience RFC 8707). `exp`, `iss`, `aud` et `sub` sont obligatoires.
- Scopes : `MCP_REQUIRED_SCOPES` (par défaut `ngsi:read`) sur chaque requête. `ngsi:write` pour les outils d'écriture (tant que *Exiger le scope `ngsi:write`* est activé). `sdm:read` pour `validate_sdm_entity`.
- Le serveur publie les métadonnées de ressource protégée RFC 9728 à l'adresse `/.well-known/oauth-protected-resource/mcp`, ce qui permet aux clients de trouver le serveur d'autorisation.
- **Aucun relais de jeton :** le jeton d'accès de l'appelant n'est jamais envoyé à un broker. Les appels aux brokers utilisent les identifiants propres à la connexion.
- `MCP_AUTH_MODE=stdio_local` désactive la vérification des jetons pour un usage local mono-utilisateur. Ce mode est refusé lorsque `APP_ENV=production`. L'appelant local ne détient que des scopes de lecture.
- Les requêtes vers `/mcp` doivent porter un en-tête `Host` figurant dans `MCP_ALLOWED_HOSTS`. Les requêtes des navigateurs doivent porter une `Origin` figurant dans `MCP_ALLOWED_ORIGINS`.

## Connexion à la console (OIDC)

- Le serveur est un client OIDC confidentiel. La connexion utilise le flux authorization code avec **PKCE S256**, un **nonce** aléatoire et un **state** aléatoire. Le state est également stocké dans un cookie `HttpOnly` (`cb_oidc_state`, 10 minutes, chemin `/api/v1/auth`), de sorte qu'un callback initié dans un autre navigateur est refusé (protection contre le CSRF à la connexion). Les tentatives en attente sont à usage unique.
- La signature du jeton d'identité est vérifiée via le JWKS du fournisseur, de même que `iss`, `aud` (= identifiant client), `exp`, `iat` et le nonce. Seules les adresses e-mail vérifiées sont considérées comme fiables.
- Les jetons du fournisseur restent sur le serveur. Le navigateur ne reçoit que le cookie de session signé `cb_session`, `HttpOnly` et `SameSite=Lax` (marqué `Secure` lorsque `PUBLIC_APP_URL` est en `https://`). Il est valable une heure, et la session est stockée dans PostgreSQL.
- Les requêtes de la console qui modifient l'état doivent provenir d'une origine figurant dans `MCP_ALLOWED_ORIGINS`.
- L'appartenance à l'organisation est revérifiée à chaque requête. Les membres retirés ou rétrogradés perdent immédiatement leurs accès.
- **Première connexion :** un utilisateur qui n'est pas encore membre rejoint l'organisation par défaut avec le rôle le plus élevé trouvé dans les revendications de rôle du jeton d'identité. En l'absence de revendication, le premier utilisateur est enregistré comme propriétaire et reçoit `admin`, et **les nouveaux utilisateurs ultérieurs sans revendication de rôle reçoivent également `admin`**. N'autorisez que des utilisateurs de confiance à se connecter à l'application de la console auprès de votre fournisseur d'identité (désactivez l'inscription libre ou restreignez l'application), ou transmettez des revendications de rôle.

## Rôles et autorisations

- Rôles : `viewer` < `operator` < `approver` < `admin` < `owner`. Voir [Fonctionnalités](features.md#organisations-espaces-de-travail-et-rôles).
- **Les viewers ne peuvent jamais écrire.** Un appelant dont le rôle d'organisation est `viewer` est refusé par tous les outils d'écriture, même si le jeton contient `ngsi:write`.
- Les noms de rôles d'organisation figurant dans un jeton d'accès MCP sont ignorés. Seule l'appartenance enregistrée compte.
- Les interrupteurs d'installation (lectures, lectures temporelles, lectures d'abonnements, événements push des brokers, écritures d'entités, suppressions d'entités, écritures d'abonnements, exigence d'approbation des écritures, exigence du scope `ngsi:write`) et les interrupteurs de broker (activé, écritures, suppressions, écritures d'abonnements, temporel) sont gérés par les rôles `admin`/`owner` dans la console. Tous les interrupteurs liés à l'écriture sont **désactivés** par défaut. Chaque modification est auditée.
- **Les groupes** peuvent limiter les membres à certains brokers et locataires.

## Écritures encadrées et approbation humaine

- Chaque outil d'écriture accepte `confirm`. Définissez-le à `true` pour déclarer votre intention. Il n'autorise jamais à lui seul une écriture.
- Lorsque **Exiger l'approbation des écritures** est activé (par défaut), le premier appel crée une approbation en attente liée au SHA-256 de l'opération, du broker, du locataire, de la cible, de la charge utile et des URL de `@context`, et renvoie `APPROVAL_REQUIRED`. Un `approver`, un `admin` ou un `owner` l'approuve ou la rejette dans la console. Le demandeur initial répète ensuite l'appel à l'identique avec l'`approval_id`.
- Les approbations sont **à usage unique**, **expirent au bout de 10 minutes** et ne peuvent être consommées que par le demandeur initial, et uniquement pour la charge utile exactement approuvée. Toute modification exige une nouvelle approbation.
- `preview_change_plan` (simulation avec diff et patch de retour arrière (rollback)) et `verify_change_outcome` (vérification après écriture) permettent un processus « revue puis vérification ».
- Dans la Community Edition, le demandeur peut approuver sa propre demande. Exiger une personne *différente* (principe des quatre yeux) est une fonctionnalité de la Business Edition (voir [Éditions](editions.md)).

## Isolation des locataires

- Chaque espace de travail (installation) est isolé : brokers, IoT Agents, approbations, événements et enregistrements d'audit appartiennent à un seul espace de travail. Un profil de broker issu d'un autre espace de travail est refusé.
- Chaque connexion peut restreindre les tenants NGSI-LD / services FIWARE qu'elle autorise. Les appelants peuvent être restreints via les revendications de jeton `tenants` ou `ngsild_tenants`. Un locataire demandé doit être autorisé des deux côtés. En l'absence de demande, l'intersection est utilisée. Dans le cas contraire, le serveur répond `TENANT_ACCESS_DENIED`.
- Le cache de requêtes est partitionné par espace de travail, broker et locataire.
- Les notifications push dont l'en-tête de locataire n'est pas autorisé par le broker sont rejetées.

## Protection SSRF

Chaque URL sortante (broker, QuantumLeap, IoT Agent, contexte JSON-LD) est contrôlée lors de son enregistrement, puis à chaque requête :

- Seul `https://` est autorisé. Avec `ALLOW_LOCAL_HTTP_BROKERS=true`, `http://` et les hôtes `localhost`, `127.0.0.1` et `::1` sont également autorisés pour les brokers et les IoT Agents (développement uniquement). Les URL de `@context` doivent toujours utiliser HTTPS.
- Les URL contenant des identifiants intégrés sont refusées.
- Les noms d'hôte `localhost`, `localhost.localdomain` et `*.internal` sont bloqués.
- Les adresses IP littérales et **toutes les adresses résolues** sont rejetées si elles sont privées, de bouclage (loopback), link-local (y compris les adresses de métadonnées cloud telles que `169.254.169.254`), multicast, réservées ou non spécifiées. Les adresses IPv6 mappées IPv4 sont d'abord converties.
- **Protection contre le DNS rebinding :** le transport HTTP résout lui-même le nom d'hôte au moment de la connexion, refuse la connexion si l'une des adresses est interne et se connecte à l'adresse IP exacte qu'il a vérifiée. TLS vérifie toujours le certificat pour le nom d'hôte d'origine.

Conséquence : les brokers situés sur des réseaux privés (RFC 1918, réseaux de cluster Docker ou Kubernetes) ne sont pas joignables directement. Exposez-les via un point de terminaison HTTPS public, par exemple un ingress avec authentification.

## Références de secret

Les identifiants des brokers et des IoT Agents ne sont jamais stockés dans la base de données. Une connexion ne stocke qu'une **référence** à une variable d'environnement du processus serveur :

| Schéma | Contenu de la variable | Envoyé au broker sous la forme |
|---|---|---|
| `bearer-env://VAR_NAME` | Un jeton | `Authorization: Bearer <token>` |
| `env://VAR_NAME` | Un objet JSON d'en-têtes de type chaîne, par exemple `{"X-Api-Key": "…", "Fiware-ServicePath": "/"}` | Ces en-têtes |

Règles :

- Le nom de la variable doit respecter `[A-Z_][A-Z0-9_]{1,127}`. Les jetons bruts, mots de passe ou toute autre valeur sont refusés.
- Les références **ne peuvent pas désigner les secrets propres au serveur**. Les préfixes tels que `LOGTO_`, `MCP_`, `DATABASE_`, `SESSION_`, `OTEL_`, `PG`, `AWS_`, `AZURE_`, `GOOGLE_`, `GCP_`, `KUBERNETES_`, `GITHUB_`, `DOCKER_`, `SSH_`, `CONTEXTBRIDGE_` et les noms tels que `BROKER_WEBHOOK_SECRET`, `PATH`, `HOME` et `PUBLIC_APP_URL` sont réservés.
- Avec `SECRET_REF_REQUIRED_PREFIX` (par exemple `CB_BROKER_`), chaque référence doit commencer par ce préfixe. C'est recommandé en production.
- Le mode d'authentification `none` exige une référence vide. Tous les autres modes d'authentification en exigent une.
- La console indique uniquement si une référence est définie, jamais sa valeur.

Les secrets de webhook utilisent les mêmes schémas (`webhook_secret_ref`).

## Webhooks push des brokers

- Points de terminaison : `/webhooks/brokers/{broker_id}` et `/webhooks/installations/{installation_id}/brokers/{broker_id}`.
- Le broker doit envoyer le secret partagé dans `X-ContextBridge-Webhook-Secret` ou sous la forme `Authorization: Bearer …`. Le secret provient du `webhook_secret_ref` de la connexion, avec `BROKER_WEBHOOK_SECRET` comme valeur de repli. Si aucun des deux n'est défini, les notifications sont refusées (`503`). La comparaison s'effectue en temps constant.
- Limites : corps constitués uniquement d'objets JSON, 256 Kio au plus, locataire obligatoirement autorisé. Les webhooks peuvent être désactivés avec l'interrupteur d'installation **Événements push des brokers**.
- Utilisez un secret distinct par broker et gardez le chemin du webhook derrière HTTPS.

## JSON-LD et Smart Data Models

- Le traitement JSON-LD utilise un chargeur de documents qui ne sert que des **contextes fournis** (contextes de base ETSI NGSI-LD v1.6 à v1.9 et un contexte Smart Data Models) ou des contextes figurant dans la liste d'autorisation de la connexion. Les contextes distants ne sont jamais récupérés pendant le traitement, ce qui exclut l'injection de contexte et la SSRF via `@context`.
- Les `context_urls` transmises aux outils d'écriture doivent figurer dans la liste d'autorisation et utiliser HTTPS.
- Le catalogue Smart Data Models est fourni avec le serveur et fonctionne hors ligne.

## Protection des données dans les réponses et les journaux

- Les journaux sont au format JSON sur stderr. Les valeurs des clés sensibles (jetons, secrets, mots de passe, en-têtes d'autorisation, etc.) sont remplacées par `[REDACTED]`.
- Les listes d'abonnements masquent les identifiants de notification. Les listes d'équipements IoT masquent les clés d'API et les secrets.
- Les réponses sont bornées (tailles de page, budget de 256 Kio) et signalées lorsqu'elles sont tronquées.

## Journal d'audit

Chaque appel d'outil et chaque action d'administration est enregistré avec l'horodatage, le sujet, l'identifiant client, l'action, le broker, le locataire, la décision (`ALLOW`, `DENY`, `ERROR`, `PENDING_APPROVAL`), le code d'erreur, la latence, l'identifiant de trace et l'identifiant de requête. Les écritures approuvées enregistrent aussi l'approbateur. Les enregistrements sont stockés dans PostgreSQL (table `audit_events`), émis sous forme de journaux structurés et affichés sur la page **Journal d'audit**. Voir [Exploitation → Conservation des enregistrements d'audit](operations.md#conservation-des-enregistrements-daudit).

## Liste de contrôle de durcissement

- [ ] `APP_ENV=production`, `MCP_AUTH_MODE=oauth2`.
- [ ] HTTPS partout. `PUBLIC_APP_URL` et `MCP_PUBLIC_URL` utilisent `https://`. HSTS défini au niveau du proxy.
- [ ] `MCP_ALLOWED_HOSTS` et `MCP_ALLOWED_ORIGINS` ne listent que votre hôte et votre origine publics.
- [ ] `MCP_RESOURCE_AUDIENCE` est égal à votre URL MCP, et le fournisseur d'identité émet des jetons pour exactement cette audience.
- [ ] `MCP_JWKS_URL` défini explicitement.
- [ ] `SESSION_SECRET` défini (32 caractères aléatoires ou plus), identique sur tous les réplicas, stocké comme secret.
- [ ] Connexion à la console restreinte aux utilisateurs de confiance au niveau du fournisseur d'identité, ou revendications de rôle configurées. Appartenances et rôles revus dans **Équipe & Orgs**.
- [ ] Moindre privilège : la plupart des utilisateurs n'ont que `ngsi:read`. `ngsi:write` uniquement pour ceux qui en ont besoin. Rôle viewer pour le personnel en lecture seule.
- [ ] Interrupteurs d'écriture désactivés sauf besoin. **Exiger l'approbation des écritures** et **Exiger le scope `ngsi:write`** laissés activés. Suppressions désactivées.
- [ ] `ALLOW_LOCAL_HTTP_BROKERS=false`.
- [ ] `SECRET_REF_REQUIRED_PREFIX` défini. Identifiants des brokers injectés depuis un gestionnaire de secrets.
- [ ] Un secret de webhook distinct par broker (`webhook_secret_ref`). `BROKER_WEBHOOK_SECRET` uniquement comme valeur de repli.
- [ ] Locataires autorisés définis sur chaque connexion qui dessert plusieurs locataires.
- [ ] `/metrics` accessible uniquement depuis la supervision. PostgreSQL non exposé publiquement.
- [ ] Base de données chiffrée au repos et sauvegardée. Enregistrements d'audit conservés ou purgés conformément à votre politique.
- [ ] Conteneur exécuté sans privilèges root avec un système de fichiers racine en lecture seule (valeur par défaut du chart Helm). Trafic sortant de la NetworkPolicy limité aux ports nécessaires.
- [ ] Dépendances et image analysées régulièrement (`pip-audit`, `npm audit`).

## Signaler une vulnérabilité

N'ouvrez pas de tickets GitHub publics pour les problèmes de sécurité. Signalez-les en privé à **security@sensifai.com**, comme décrit dans [SECURITY.md](../../SECURITY.md).
