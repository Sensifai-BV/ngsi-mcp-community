# Outils et ressources MCP

[English](../en/mcp-tools.md) | [Deutsch](../de/mcp-tools.md) | **Français**

La Community Edition expose **36 outils** et **3 ressources** (39 capacités au total). Le serveur s'identifie sous le nom `contextbridge-mcp`, avec le titre « Sensifai NGSI MCP ».

## Conventions

- **Scope.** Chaque requête vers `/mcp` doit porter les scopes définis dans `MCP_REQUIRED_SCOPES` (par défaut `ngsi:read`). La colonne *Scope* indique ce que l'outil vérifie lui-même. En mode STDIO, l'appelant détient `ngsi:read` et `sdm:read`.
- **Interrupteur.** L'autorisation d'installation ou de broker qui doit être activée (voir [Fonctionnalités → Écritures encadrées](features.md#écritures-encadrées)).
- **Annotations.** Les outils de lecture sont annotés `readOnlyHint=true`. `delete_entity` et `delete_subscription` sont annotés `destructiveHint=true`.
- **`broker_id`** est l'identifiant d'une connexion enregistrée dans la console. **`agent_id`** est l'identifiant d'un IoT Agent enregistré.
- **`tenant`** (facultatif) sélectionne le tenant NGSI-LD / service FIWARE. Il doit être autorisé à la fois pour la connexion et pour l'appelant.
- **Les résultats** sont au format JSON (également renvoyés sous forme de contenu structuré). Les erreurs sont renvoyées sous la forme `{"error": {"code", "message", "details"}}` avec `isError=true`. Voir [FAQ](faq.md#codes-derreur).
- **Limites :** `limit` est plafonné (généralement à 100), et les paramètres de type liste comme `pick` et `attrs` acceptent au plus 50 éléments.

## Vue d'ensemble

| Outil | Groupe | L/É | Scope | Interrupteur |
|---|---|---|---|---|
| `list_brokers` | Découverte | L | `ngsi:read` | – |
| `get_broker_capabilities` | Découverte | L | `ngsi:read` | – |
| `list_entity_types` | Lecture | L | `ngsi:read` | Lectures |
| `get_entity_type_info` | Lecture | L | `ngsi:read` | Lectures |
| `list_entity_attributes` | Lecture | L | `ngsi:read` | Lectures |
| `get_entity` | Lecture | L | `ngsi:read` | Lectures |
| `query_entities` | Lecture | L | `ngsi:read` | Lectures |
| `query_temporal_entities` | Temporel | L | `ngsi:read` | Lectures temporelles + Temporel (broker) |
| `list_subscriptions` | Abonnements | L | `ngsi:read` | Lectures d'abonnements |
| `get_subscription` | Abonnements | L | `ngsi:read` | Lectures d'abonnements |
| `get_recent_broker_events` | Événements | L | `ngsi:read` | Événements push des brokers |
| `upsert_entity` | Écritures | **É** | `ngsi:write`¹ | Écritures d'entités + Écritures (broker) |
| `patch_entity` | Écritures | **É** | `ngsi:write`¹ | Écritures d'entités + Écritures (broker) |
| `delete_entity` | Écritures | **É** (destructif) | `ngsi:write`¹ | Suppressions d'entités + Suppressions (broker) |
| `create_subscription` | Écritures | **É** | `ngsi:write`¹ | Écritures d'abonnements (installation + broker) |
| `delete_subscription` | Écritures | **É** (destructif) | `ngsi:write`¹ | Écritures d'abonnements (installation + broker) |
| `list_iot_agents` | IoT Agents | L | `ngsi:read` | – |
| `get_iot_agent` | IoT Agents | L | `ngsi:read` | – |
| `get_iot_agent_health` | IoT Agents | L | `ngsi:read` | – |
| `get_iot_agent_capabilities` | IoT Agents | L | `ngsi:read` | – |
| `list_registered_devices` | IoT Agents | L | `ngsi:read` | Lectures |
| `get_device_details` | IoT Agents | L | `ngsi:read` | Lectures |
| `get_device_registration` | IoT Agents | L | `ngsi:read` | Lectures |
| `get_device_entity_mapping` | IoT Agents | L | `ngsi:read` | Lectures |
| `list_device_attributes` | IoT Agents | L | `ngsi:read` | Lectures |
| `diagnose_device` | IoT Agents | L | `ngsi:read` | Lectures |
| `list_device_mappings` | IoT Agents | L | `ngsi:read` | – |
| `plan_query` | Planification | L | `ngsi:read` | – |
| `get_query_cache_stats` | Planification | L | `ngsi:read` | – |
| `traverse_relationship_graph` | Graphe sémantique | L | `ngsi:read` | Lectures |
| `get_asset_hierarchy` | Graphe sémantique | L | `ngsi:read` | Lectures |
| `normalize_entity_provenance` | Graphe sémantique | L | `ngsi:read` | Lectures |
| `validate_sdm_entity` | Smart Data Models | L | `sdm:read` | – |
| `assist_semantic_query` | Smart Data Models | L | `ngsi:read` | – |
| `preview_change_plan` | Contrôle des modifications | L | `ngsi:read` | Lectures |
| `verify_change_outcome` | Contrôle des modifications | L | `ngsi:read` | Lectures |

¹ `ngsi:write` tant que l'interrupteur d'installation *Exiger le scope `ngsi:write`* est activé (par défaut). Sinon `ngsi:read`. Tous les outils d'écriture exigent en outre le rôle `operator` ou supérieur (lorsque l'appelant a un rôle d'organisation) et, par défaut, une approbation humaine.

| Ressource | URI | Contenu |
|---|---|---|
| `smart_data_models_catalog` | `sdm://models` | Le catalogue Smart Data Models hors ligne fourni |
| `smart_data_model_detail` | `sdm://models/{model_name}` | Métadonnées de référence d'un modèle (par exemple `sdm://models/WeatherObserved`) |
| `broker_notification_events` | `events://brokers/{broker_id}` | Les 20 notifications push les plus récentes d'un broker (`all` pour tous les brokers). Les clients peuvent s'y abonner pour être notifiés des mises à jour |

---

## Découverte

### `list_brokers`
Liste les connexions de broker de l'espace de travail de l'appelant : identifiant, nom d'affichage, fournisseur, état d'activation, version, locataires autorisés et résultat du dernier sondage.
*Paramètres :* aucun.
*Exemple de prompt :* « À quels brokers FIWARE as-tu accès ? »

### `get_broker_capabilities`
Renvoie la matrice de capacités vérifiée d'un broker.
*Paramètres :* `broker_id` ; `refresh` (booléen, par défaut `false`) sonde le broker en direct.
*Exemple de prompt :* « Le broker scorpio-prod prend-il en charge l'agrégation temporelle et scopeQ ? Sonde-le à nouveau. »

## Lecture

### `list_entity_types`
Liste les types d'entités d'un broker.
*Paramètres :* `broker_id`, `tenant`, `keyword` (filtre), `limit` (1–100, par défaut 50).
*Exemple de prompt :* « Liste tous les types d'entités sur orion-ld qui contiennent "Parking". »

### `get_entity_type_info`
Renvoie le détail des attributs d'un type et son ancrage dans les Smart Data Models.
*Paramètres :* `broker_id`, `type_name`, `tenant`.
*Exemple de prompt :* « Explique les attributs du type WeatherObserved sur stellio. »

### `list_entity_attributes`
Liste les attributs présents dans un broker.
*Paramètres :* `broker_id`, `tenant`, `keyword`, `limit` (1–100, par défaut 50).
*Exemple de prompt :* « Quels attributs sur orion-ld concernent la température ? »

### `get_entity`
Récupère une entité par son identifiant.
*Paramètres :* `broker_id`, `entity_id`, `tenant`, `pick` / `omit` (listes d'attributs), `projection` (`concise` par défaut, `keyValues`, `normalized`, `geojson`).
*Exemple de prompt :* « Affiche urn:ngsi-ld:WeatherObserved:Berlin-01 en keyValues, uniquement la température et la localisation. »

### `query_entities`
Interroge les entités avec filtres et pagination.
*Paramètres :* `broker_id`, `tenant`, `entity_type`, `id_pattern`, `q`, `scope_q`, `georel` + `geometry` + `coordinates` (les trois ensemble ; coordonnées sous forme de tableau GeoJSON ou de chaîne JSON), `pick`, `omit`, `projection`, `limit` (1–100, par défaut 20), `offset`.
*Renvoie :* `entities`, `returned_count`, `total_count`, `has_more`, `truncated`, `truncation_reason`.
*Exemple de prompt :* « Trouve les entités WeatherObserved dans un rayon de 2 km autour de la longitude 13.405, latitude 52.52, où la température dépasse 25. »

## Temporel

### `query_temporal_entities`
Interroge l'historique des entités via l'API temporelle NGSI-LD (Scorpio, Stellio) ou QuantumLeap (connexions Orion v2 dotées d'une URL de base temporelle).
*Paramètres :* `broker_id`, `tenant`, `entity_id`, `entity_type`, `id_pattern`, `attrs`, `q`, `scope_q`, paramètres géographiques, `timerel` (`before`/`after`/`between`), `time_at`, `end_time_at`, `timeproperty`, `last_n` (1–1000), `aggr_methods` (`totalCount`, `distinctCount`, `sum`, `avg`, `min`, `max`, `stddev`, `sumsq`), `aggr_period_duration` (par exemple `PT1H`), `limit`, `offset`.
*Exemple de prompt :* « Donne-moi la température moyenne horaire du capteur urn:ngsi-ld:WeatherObserved:Berlin-01 depuis hier 08:00 UTC. »

## Abonnements

### `list_subscriptions`
Liste les abonnements du broker, avec masquage des identifiants de notification.
*Paramètres :* `broker_id`, `tenant`, `limit` (1–100, par défaut 20), `offset`.
*Exemple de prompt :* « Quels abonnements existent sur orion-ld et vers où notifient-ils ? »

### `get_subscription`
Récupère un abonnement, avec masquage des jetons des points de terminaison.
*Paramètres :* `broker_id`, `subscription_id`, `tenant`.
*Exemple de prompt :* « Affiche le détail de l'abonnement urn:ngsi-ld:Subscription:42. »

## Événements

### `get_recent_broker_events`
Renvoie les notifications push que le serveur a reçues des brokers. La réponse inclut `delivery_mode` et l'URI de ressource correspondante à laquelle s'abonner.
*Paramètres (tous facultatifs) :* `broker_id`, `subscription_id`, `tenant`, `entity_id`, `entity_type`, `since` (ISO 8601), `limit` (1–100, par défaut 20).
*Exemple de prompt :* « Qu'est-ce qui a changé sur orion-ld au cours des 15 dernières minutes ? »

## Écritures

Tous les outils d'écriture acceptent `confirm` (booléen) et `approval_id` (chaîne). Définissez `confirm=true`. Lorsque les approbations sont exigées (par défaut), le premier appel renvoie `APPROVAL_REQUIRED` avec un `approval_id`. Une fois la demande approuvée par une personne, répétez l'appel à l'identique avec cet `approval_id`. Voir [Écritures encadrées](features.md#écritures-encadrées).

### `upsert_entity`
Crée ou met à jour une entité.
*Paramètres :* `broker_id`, `entity` (JSON avec `id` et `type`), `tenant`, `context_urls` (20 max., doivent figurer dans la liste d'autorisation), `confirm`, `approval_id`.
*Exemple de prompt :* « Crée sur orion-ld une entité WeatherObserved urn:ngsi-ld:WeatherObserved:Test-01 avec une température de 21.5. Montre-moi d'abord un aperçu. »

### `patch_entity`
Met à jour certains attributs d'une entité existante.
*Paramètres :* `broker_id`, `entity_id`, `attributes` (JSON), `tenant`, `context_urls`, `confirm`, `approval_id`.
*Exemple de prompt :* « Passe le statut de urn:ngsi-ld:ParkingSpot:12 à "occupied". »

### `delete_entity`
Supprime une entité. **Destructif.**
*Paramètres :* `broker_id`, `entity_id`, `tenant`, `confirm`, `approval_id`.
*Exemple de prompt :* « Supprime de orion-ld l'entité de test urn:ngsi-ld:WeatherObserved:Test-01. »

### `create_subscription`
Crée un abonnement NGSI.
*Paramètres :* `broker_id`, `subscription` (charge utile), `tenant`, `context_urls`, `confirm`, `approval_id`.
*Exemple de prompt :* « Abonne-toi aux changements de température sur toutes les entités WeatherObserved et notifie https://mcp.example.eu/webhooks/brokers/orion-ld. »

### `delete_subscription`
Supprime un abonnement. **Destructif.**
*Paramètres :* `broker_id`, `subscription_id`, `tenant`, `confirm`, `approval_id`.
*Exemple de prompt :* « Supprime l'abonnement urn:ngsi-ld:Subscription:42. »

## IoT Agents

### `list_iot_agents`
Liste les IoT Agents enregistrés (identifiant, protocole, broker lié, locataires, état).
*Paramètres :* aucun.
*Exemple de prompt :* « Quels IoT Agents sont configurés ? »

### `get_iot_agent`
Renvoie le profil d'un agent, ses métadonnées de configuration et ses capacités enregistrées.
*Paramètres :* `agent_id`.

### `get_iot_agent_health`
Sonde en direct le point de terminaison northbound `/iot/about` de l'agent.
*Paramètres :* `agent_id`.
*Exemple de prompt :* « L'IoT Agent JSON est-il en bonne santé, et quelle version exécute-t-il ? »

### `get_iot_agent_capabilities`
Sonde et renvoie les capacités mesurées de l'API northbound de l'agent.
*Paramètres :* `agent_id`.

### `list_registered_devices`
Liste les équipements enregistrés dans un agent, avec masquage des clés d'API et des secrets.
*Paramètres :* `agent_id`, `tenant`, `limit` (1–100, par défaut 50), `offset`.
*Exemple de prompt :* « Liste les 20 premiers équipements enregistrés dans iota-json. »

### `get_device_details`
Renvoie l'enregistrement normalisé complet d'un équipement.
*Paramètres :* `agent_id`, `device_id`, `tenant`.

### `get_device_registration`
Renvoie les métadonnées de provisionnement : nom et type de l'entité, protocole, transport, fuseau horaire, attributs explicites et version NGSI.
*Paramètres :* `agent_id`, `device_id`, `tenant`.

### `get_device_entity_mapping`
Résout le lien entre un équipement, les correspondances d'actifs enregistrées et son entité jumelle réelle dans le broker.
*Paramètres :* `agent_id`, `device_id`, `tenant`.

### `list_device_attributes`
Compare les attributs configurés sur un équipement (active, lazy, command et static) avec ceux observés dans le broker.
*Paramètres :* `agent_id`, `device_id`, `tenant`.

### `diagnose_device`
Exécute des diagnostics d'ingestion non destructifs. Les éléments directement observés sont séparés des pistes déduites.
*Paramètres :* `agent_id`, `device_id`, `tenant`, `stale_threshold_seconds` (60–604800, par défaut 3600).
*Exemple de prompt :* « L'équipement sensor-17 ne remonte plus de données. Diagnostique pourquoi. »

### `list_device_mappings`
Liste les correspondances explicites entre équipements et actifs/jumeaux.
*Paramètres (facultatifs) :* `agent_id`, `asset_id`, `entity_id`, `limit` (1–200, par défaut 100).

## Planification et cache

### `plan_query`
Construit un plan d'exécution déterministe, vérifié au regard des capacités, sans l'exécuter.
*Paramètres :* `operation` (`entity` par défaut, ou `temporal`), `broker_ids` (10 max.), `entity_type`, `entity_id`, `id_pattern`, `q`, paramètres géographiques, `scope_q`, `pick`, `omit`, `projection` (par défaut `keyValues`), `tenant`, `timerel` (par défaut `after`), `time_at`, `end_time_at`, `aggr_methods`, `aggr_period_duration`.
*Exemple de prompt :* « Planifie comment tu obtiendrais les températures maximales journalières de toutes les entités WeatherObserved sur mes brokers. Ne l'exécute pas encore. »

### `get_query_cache_stats`
Affiche les compteurs de succès/échecs, d'évictions et d'invalidations du cache de requêtes de l'espace de travail.
*Paramètres :* aucun.

## Graphe sémantique

### `traverse_relationship_graph`
Parcourt les relations des jumeaux numériques à partir d'une entité, avec détection des cycles, classification hiérarchique et provenance.
*Paramètres :* `broker_id`, `root_entity_id`, `tenant`, `max_depth` (1–4, par défaut 2), `max_nodes` (1–50, par défaut 25), `relationship_filter`, `include_reverse` (par défaut `false`), `reverse_relationships`.
*Exemple de prompt :* « En partant de urn:ngsi-ld:Building:HQ, montre tout ce qui est relié à deux sauts au plus. »

### `get_asset_hierarchy`
Résout une hiérarchie Site → Building → Line → Machine → Asset → Device à partir des relations et des correspondances d'équipements.
*Paramètres :* `broker_id`, `root_entity_id`, `tenant`, `max_depth` (1–4, par défaut 3), `max_nodes` (1–50, par défaut 40).

### `normalize_entity_provenance`
Renvoie la provenance normalisée d'une entité (broker, fournisseur, locataire, `observedAt`/`modifiedAt`, équipements IoT liés). Rien n'est inventé.
*Paramètres :* `broker_id`, `entity_id`, `tenant`.
*Exemple de prompt :* « D'où vient la valeur de température de urn:ngsi-ld:WeatherObserved:Berlin-01, et de quand date-t-elle ? »

## Smart Data Models

### `validate_sdm_entity`
Valide la charge utile d'une entité et les IRI de son `@context` au regard des Smart Data Models hors ligne fournis.
*Paramètres :* `entity` (JSON), `model_name` (facultatif).
*Scope :* `sdm:read`.
*Exemple de prompt :* « Vérifie si ce JSON est une entité AirQualityObserved valide. »

### `assist_semantic_query`
Compile des filtres structurés en syntaxe `q` valide et vérifie les noms d'attributs au regard du modèle.
*Paramètres :* `clauses` (1 à 10 objets `{"attribute": …, "operator": …, "value": …}` ; opérateur `eq` (par défaut), `ne`, `gt`, `gte`, `lt`, `lte` ou `match`), `model_name`, `vendor` (par défaut `orion-ld` ; également `scorpio`, `stellio`, `orion-v2`).
*Exemple de prompt :* « Construis une requête pour PM2.5 supérieur à 25 et PM10 supérieur à 50 pour Orion v2. »

## Contrôle des modifications

### `preview_change_plan`
Simulation avant une écriture. L'outil lit l'entité réelle et indique si elle existe, les attributs ajoutés et modifiés, le SHA-256 de la charge utile (l'empreinte à laquelle l'approbation sera liée, pour les écritures sans `context_urls`), si une approbation est requise, ainsi qu'un plan de compensation (un patch de retour arrière (rollback) ou « supprimer l'entité créée »).
*Paramètres :* `broker_id`, `operation_type` (`upsert_entity` ou `patch_entity`), `target_id`, `proposed_payload`, `tenant`.
*Exemple de prompt :* « Avant de modifier quoi que ce soit, montre-moi un aperçu du passage de la température à 30 sur urn:ngsi-ld:WeatherObserved:Test-01. »

### `verify_change_outcome`
Après une écriture, compare l'entité réelle (keyValues) aux valeurs d'attributs attendues et signale les écarts.
*Paramètres :* `broker_id`, `entity_id`, `expected_attributes` (JSON), `tenant`.
*Exemple de prompt :* « Vérifie que le patch a bien été appliqué. »
