# Fonctionnalités

[English](../en/features.md) | [Deutsch](../de/features.md) | **Français**

Tout ce qui figure sur cette page est inclus dans la Community Edition. Les fonctionnalités réservées à la Business Edition sont listées dans [Éditions](editions.md).

## Brokers et protocoles

- **Brokers NGSI-LD :** FIWARE Orion-LD (`orion-ld`), Scorpio (`scorpio`) et Stellio (`stellio`), chacun avec son propre adaptateur pour gérer les différences entre fournisseurs.
- **NGSI-v2 :** FIWARE Orion (`orion-v2`). Les séries temporelles proviennent de **QuantumLeap** lorsque la connexion dispose d'une *URL de base temporelle*.
- **Sondage des capacités :** **Test** dans la console, ou `get_broker_capabilities` avec `refresh=true`, sonde le broker et enregistre sa version ainsi qu'une matrice de capacités : niveau de spécification, formats concise et keyValues, `pick`/`omit`, requêtes géographiques, `scopeQ`, LanguageProperty, JsonProperty, API temporelle, liste des attributs, en-tête de comptage, identité de la source et taille de page maximale. Une capacité inconnue n'est jamais présumée prise en charge.
- **Les identifiants des brokers** sont stockés uniquement sous forme de [références de secret](security.md#références-de-secret) (`env://` ou `bearer-env://`) et résolus à partir de l'environnement du serveur au moment de l'appel.
- **Locataires :** chaque connexion peut lister les tenants NGSI-LD / services FIWARE autorisés. Les appelants peuvent être restreints davantage via les revendications du jeton.
- **Liste d'autorisation de `@context` JSON-LD** par connexion (par défaut, le contexte de base ETSI NGSI-LD v1.9).
- Community Edition : jusqu'à **3 connexions de broker** par installation.

## Lecture des données de contexte

- Découverte des brokers, des types d'entités et des attributs (`list_brokers`, `list_entity_types`, `list_entity_attributes`).
- Détails des types adossés aux Smart Data Models (`get_entity_type_info`).
- Lecture d'entités individuelles et exécution de requêtes bornées (`get_entity`, `query_entities`) :
  - filtres par type, motif d'identifiant, langage de requête NGSI (`q`) et `scopeQ` ;
  - requêtes géographiques (`georel`, `geometry`, `coordinates` en GeoJSON). La longitude et la latitude sont validées ;
  - projection : `concise` (par défaut), `keyValues`, `normalized` ou `geojson`, plus `pick`/`omit` ;
  - pagination avec `limit` (100 max.) et `offset`. Les réponses indiquent `total_count`, `has_more` et si le résultat a été tronqué (le budget de réponse est de 256 Kio).
- Inspection des abonnements, avec masquage des identifiants de notification (`list_subscriptions`, `get_subscription`).

## Données temporelles

- `query_temporal_entities` exécute des requêtes de l'API temporelle NGSI-LD sur les brokers qui la prennent en charge (Scorpio, Stellio). Pour les connexions Orion v2, il utilise l'instance QuantumLeap configurée.
- Filtres temporels `timerel` (`before`, `after`, `between`), `time_at`, `end_time_at`, `timeproperty` et `last_n`.
- Agrégations `totalCount`, `distinctCount`, `sum`, `avg`, `min`, `max`, `stddev` et `sumsq`, avec `aggr_period_duration` (ISO 8601, par exemple `PT1H`). QuantumLeap en prend en charge un sous-ensemble.
- Contrôlé par l'interrupteur d'installation **Lectures temporelles** et par l'interrupteur par broker **Temporel**. Inclus dans la Community Edition.

## Événements des brokers (notifications push)

- Les brokers transmettent les notifications d'abonnement à
  `POST /webhooks/brokers/{broker_id}` (espace de travail par défaut) ou à
  `POST /webhooks/installations/{installation_id}/brokers/{broker_id}`.
- Chaque requête doit porter le secret partagé dans `X-ContextBridge-Webhook-Secret` (ou `Authorization: Bearer …`). Le secret provient de la *référence de secret du webhook* du broker ou, si elle n'est pas définie, de `BROKER_WEBHOOK_SECRET`. La comparaison s'effectue en temps constant.
- Les charges utiles de plus de 256 Kio sont rejetées. L'en-tête de locataire (`NGSILD-Tenant` ou `Fiware-Service`) doit correspondre à l'un des locataires autorisés du broker.
- Les notifications sont stockées dans PostgreSQL et publiées sur un bus d'événements durable (outbox, points de reprise des consommateurs, file de lettres mortes après 5 tentatives échouées avec back-off exponentiel). Elles invalident les résultats de requêtes en cache pour ce broker.
- Les clients d'IA lisent les événements avec l'outil `get_recent_broker_events`, ou s'abonnent à la ressource MCP `events://brokers/{broker_id}` (`events://brokers/all` pour tous les brokers) et sont notifiés à l'arrivée de nouveaux événements.
- Contrôlé par l'interrupteur d'installation **Événements push des brokers**. Inclus dans la Community Edition.

Pour qu'un broker envoie des notifications au serveur, créez sur ce broker un abonnement dont le point de terminaison de notification est l'URL du webhook et dont les en-têtes de notification incluent le secret. En NGSI-LD, placez l'en-tête dans `notification.endpoint.receiverInfo`. En NGSI-v2, utilisez `notification.httpCustom.headers`.

## Écritures encadrées

Les écritures sont désactivées par défaut. Plusieurs verrous indépendants doivent tous autoriser une écriture :

1. **Interrupteurs d'installation** (console → **Accès & Locataires**, administrateurs uniquement) :

   | Interrupteur | Par défaut | Contrôle |
   |---|---|---|
   | Lectures | activé | Lectures d'entités, de types, d'attributs, d'équipements et de graphes |
   | Lectures temporelles | activé | `query_temporal_entities` |
   | Lectures d'abonnements | activé | `list_subscriptions`, `get_subscription` |
   | Événements push des brokers | activé | Webhooks et `get_recent_broker_events` |
   | Écritures d'entités | **désactivé** | `upsert_entity`, `patch_entity` |
   | Suppressions d'entités | **désactivé** | `delete_entity` |
   | Écritures d'abonnements | **désactivé** | `create_subscription`, `delete_subscription` |
   | Exiger l'approbation des écritures | **activé** | Approbation humaine pour chaque écriture (voir ci-dessous) |
   | Exiger le scope `ngsi:write` | **activé** | Les outils d'écriture exigent le scope `ngsi:write` (sinon `ngsi:read` suffit) |

2. **Interrupteurs du broker** (console → connexion, administrateurs uniquement) : **Activé**, **Écritures**, **Suppressions**, **Écritures d'abonnements** et **Temporel**. Tous les interrupteurs d'écriture sont désactivés pour une nouvelle connexion.
3. **Rôle :** les appelants disposant d'un rôle d'organisation doivent avoir le rôle `operator` ou supérieur. **Les viewers ne peuvent jamais écrire**, même si leur jeton porte `ngsi:write`.
4. **Scope** `ngsi:write` (voir ci-dessus), autorisation sur le **locataire** et **liste d'autorisation de `@context`** pour `context_urls`.
5. **Approbation humaine** (`Require write approval`, activé par défaut) :
   1. L'agent appelle un outil d'écriture avec `confirm=true`. Avant toute écriture, le serveur crée une approbation en attente et répond `APPROVAL_REQUIRED` avec un `approval_id`, le `payload_sha256` et `expires_at`. Le SHA-256 couvre l'opération, le broker, le locataire, l'identifiant cible, la charge utile et les URL de `@context`.
   2. Une personne ayant le rôle `approver`, `admin` ou `owner` approuve ou rejette la demande dans la console (les demandes en attente apparaissent sur les pages **Vue d'ensemble** et **Accès & Locataires**). L'API REST offre la même possibilité via `POST /api/v1/approvals/{approval_id}/approve` ou `/reject`. Dans la Community Edition, les demandeurs ayant un rôle d'approbateur peuvent approuver leurs propres demandes.
   3. L'agent répète **exactement le même appel** avec `approval_id`. Le serveur recalcule l'empreinte et vérifie qu'elle correspond, que l'appelant est bien le demandeur initial et que la demande est approuvée. Ce n'est qu'alors qu'il exécute l'écriture. Une approbation ne peut servir qu'une fois et expire 10 minutes après sa création. Toute modification de la charge utile exige une nouvelle approbation.

   `confirm=true` exprime l'intention de l'agent, mais n'autorise jamais à lui seul une écriture.
6. **Avant et après l'écriture :** `preview_change_plan` présente une simulation (existence de l'entité, attributs ajoutés et modifiés, empreinte de la charge utile et patch de retour arrière (rollback)), et `verify_change_outcome` compare ensuite l'entité réelle aux valeurs attendues.

Chaque tentative d'écriture est auditée avec sa décision (`ALLOW`, `DENY`, `ERROR` ou `PENDING_APPROVAL`). En cas de succès, l'approbateur est enregistré.

## IoT Agents

- Enregistrez des FIWARE IoT Agents (protocoles `json`, `ul`, `lwm2m`, `lorawan`, `opcua`) dans la console, éventuellement liés à une connexion de broker. Community Edition : **1 IoT Agent**.
- Outils en lecture seule : profil de l'agent, état de santé en direct (`/iot/about`), capacités mesurées, équipements enregistrés (clés d'API et secrets masqués), détails des équipements et données de provisionnement, attributs configurés comparés aux attributs observés, et lien entre l'équipement et l'entité du broker.
- `diagnose_device` exécute des diagnostics d'ingestion non destructifs. Il distingue les éléments directement observés (par exemple un `observedAt` périmé) des pistes de cause racine déduites.
- **Les correspondances d'équipements** relient les équipements aux actifs et aux entités jumelles (gérées par les administrateurs via la console ou l'API, lues avec `list_device_mappings`).

## Graphe sémantique et Smart Data Models

- `traverse_relationship_graph` : parcours borné des relations des jumeaux numériques (profondeur jusqu'à 4, jusqu'à 50 nœuds) avec détection des cycles, recherches inverses facultatives et provenance.
- `get_asset_hierarchy` : hiérarchies Site → Building → Line → Machine → Asset → Device, combinant relations et correspondances d'équipements.
- `normalize_entity_provenance` : origine d'une valeur (broker, fournisseur, locataire, `observedAt`/`modifiedAt`, équipements liés), sans valeur inventée.
- **Catalogue Smart Data Models hors ligne** (sans accès réseau) : WeatherObserved, AirQualityObserved, WaterQualityObserved, Device, Building, Site, ProductionLine et Machine. Il est exposé via les ressources MCP `sdm://models` et `sdm://models/{model_name}`.
- `validate_sdm_entity` valide une entité et son `@context` au regard des schémas fournis (exige `sdm:read`).
- `assist_semantic_query` transforme des filtres structurés (`eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `match`) en syntaxe `q` NGSI-LD ou NGSI-v2 valide et vérifie les noms d'attributs au regard du modèle.
- Le traitement JSON-LD n'utilise que des contextes fournis ou présents dans la liste d'autorisation. Les contextes distants ne sont jamais récupérés.

## Planification des requêtes et cache

- `plan_query` construit un plan d'exécution déterministe, vérifié au regard des capacités, pour une requête d'entités ou une requête temporelle portant sur jusqu'à 10 brokers (y compris QuantumLeap et les IoT Agents liés), sans l'exécuter.
- Les résultats de requêtes sont mis en cache par installation, broker et locataire (cache borné, 256 entrées, TTL de 15 secondes). Le cache est invalidé après les écritures et à l'arrivée de notifications des brokers. `get_query_cache_stats` affiche les succès, les échecs, les évictions et les invalidations.

## Console web

Une application monopage React servie par le même processus (lorsque `WEB_DIST_DIR` est défini), avec connexion via OIDC. Sections :

| Section | Rôle |
|---|---|
| Vue d'ensemble | État et approbations d'écriture en attente |
| Connexions / Ajouter un broker | Enregistrer des brokers, tester la connectivité, consulter les capacités, régler les interrupteurs par broker |
| Outils MCP | Chaque outil avec son mode, le scope requis et son état d'activation actuel |
| Accès & Locataires | Interrupteurs d'autorisation de l'installation, approbations d'écriture |
| Équipe & Orgs | Membres, rôles, invitations, groupes, changement d'espace de travail |
| Abonnement & Usage | Édition, limites et utilisation |
| Journal d'audit | Appels et décisions récents |
| Langue & Paramètres | Langue de l'interface |
| Fonctionnement / Documentation | Guides intégrés et extraits de configuration des clients |

L'interface est entièrement traduite en anglais, en allemand et en français.

## Organisations, espaces de travail et rôles

- Une **organisation** possède un ou plusieurs **espaces de travail** (appelés *installations* en interne). Chaque espace de travail a ses propres connexions de broker, IoT Agents, autorisations, approbations et journal d'audit. Community Edition : 1 organisation, 1 espace de travail, **5 sièges** (membres et invitations en attente).
- **Rôles**, du plus faible au plus élevé :

  | Rôle | Droits |
  |---|---|
  | `viewer` | Utiliser les outils de lecture et consulter la console. Ne peut jamais écrire. |
  | `operator` | En plus, appeler les outils d'écriture (toujours soumis aux interrupteurs et à l'approbation) |
  | `approver` | En plus, approuver ou rejeter les demandes d'écriture |
  | `admin` | En plus, gérer les connexions, les IoT Agents, les correspondances d'équipements, les autorisations, les membres et les invitations |
  | `owner` | Tout, y compris l'organisation elle-même |

- Les rôles proviennent de l'appartenance enregistrée dans la base de données, relue à chaque requête. Un membre retiré ou rétrogradé perd immédiatement ses accès. Les noms de rôles figurant dans un jeton d'accès MCP ne sont pas considérés comme fiables à eux seuls.
- **Les invitations** sont à usage unique et liées à l'adresse e-mail invitée (qui doit être vérifiée auprès du fournisseur).
- **Les groupes** peuvent restreindre les membres à certains brokers et locataires.

## Observabilité

- **Journal d'audit** de chaque appel d'outil et de chaque action d'administration : horodatage, sujet, client, action, broker, locataire, décision, code d'erreur, latence et identifiant de trace. Stocké dans PostgreSQL et écrit sous forme de journaux JSON. Consultable sur la page **Journal d'audit**.
- **Métriques Prometheus** sur `/metrics` et traces et métriques **OpenTelemetry** via OTLP/HTTP. Voir [Exploitation](operations.md).
- **Journaux JSON structurés** sur stderr, avec masquage des secrets et des champs de charge utile.
- `/healthz` (vivacité) et `/readyz` (disponibilité, vérifie la base de données).

## Extension

`src/contextbridge/sdk` et `examples/custom_connector_example.py` montrent comment implémenter un connecteur personnalisé à partir de l'interface `BrokerPort`.
