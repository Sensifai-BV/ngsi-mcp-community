# Exploitation

[English](../en/operations.md) | [Deutsch](../de/operations.md) | **Français**

## Santé et disponibilité

| Point de terminaison | Rôle | Réponse |
|---|---|---|
| `GET /healthz` | Vivacité (liveness) : le processus répond | `200 {"status": "ok"}` |
| `GET /readyz` | Disponibilité (readiness) : les dépendances sont utilisables | `200` avec `{"status": "ok", "checks": [...]}`, ou `503` avec `"status": "unavailable"` lorsqu'un contrôle critique échoue |

`/readyz` exécute `SELECT 1` sur PostgreSQL. Ce contrôle est critique : si la base de données est injoignable, le point de terminaison répond `503` avec le détail `database_unreachable`. Sans `DATABASE_URL`, le contrôle de la base indique `in-memory mode` et n'est pas critique. La réponse peut aussi lister des contrôles informatifs non critiques.

Le `HEALTHCHECK` de l'image de conteneur appelle `/healthz`. Le chart Helm utilise `/healthz` pour la vivacité et `/readyz` pour la disponibilité, et le fichier Compose contrôle `/readyz`.

## Métriques (Prometheus)

`GET /metrics` renvoie le format texte Prometheus. **Ce point de terminaison n'a pas d'authentification.** Restreignez-le au niveau du proxy ou avec la NetworkPolicy.

| Métrique | Type | Labels | Signification |
|---|---|---|---|
| `contextbridge_mcp_requests_total` | counter | `action`, `decision`, `error_code` | Appels d'outils et actions d'administration par résultat (`ALLOW`, `DENY`, `ERROR`, `PENDING_APPROVAL`) |
| `contextbridge_mcp_request_duration_ms_sum` / `_count` | counter | `action` | Latence totale et nombre d'appels, pour calculer des moyennes |
| `contextbridge_broker_requests_total` | counter | `vendor`, `status_code` | Appels sortants vers les brokers et les IoT Agents (`status_code="0"` signifie aucune réponse) |
| `contextbridge_event_bus_published_total` | counter | `kind` | Événements publiés sur le bus d'événements durable |
| `contextbridge_auth_checks_total` | counter | `surface`, `outcome` | Contrôles d'authentification (par exemple `surface="mcp_oauth2"` ou `"webhook"`, `outcome="allow"`/`"deny"`) |

Les labels sont bornés afin de limiter la cardinalité. `deploy/observability/` contient des règles d'alerte Prometheus prêtes à l'emploi (`prometheus-alerts.yaml`), un tableau de bord Grafana (`grafana-dashboard.json`) et une configuration d'OpenTelemetry Collector (`otel-collector-config.yaml`).

## OpenTelemetry

Définissez `OTEL_EXPORTER_OTLP_ENDPOINT` sur l'URL de base d'un récepteur OTLP/HTTP (par exemple `http://otel-collector:4318`). Le serveur exporte alors :

- **les traces** vers `<endpoint>/v1/traces` : spans pour les requêtes HTTP (avec des noms de routes bornés tels que `/mcp` ou `/api/v1/connections`), les appels de service, la vérification des jetons et les appels sortants aux brokers (instrumentation httpx) ;
- **les métriques** vers `<endpoint>/v1/metrics`.

L'export utilise OTLP sur HTTP avec des corps JSON, s'exécute en arrière-plan et ne bloque ni ne fait échouer aucune requête. `OTEL_SERVICE_NAME` (par défaut `sensifai-ngsi-mcp`) définit `service.name`. Les enregistrements d'audit portent l'identifiant de trace, ce qui vous permet de passer d'une entrée d'audit à la trace correspondante.

## Journaux

- **Lignes JSON** structurées **sur stderr** (stdout reste libre pour le protocole MCP STDIO). Collectez-les avec le pilote de journalisation de vos conteneurs.
- Niveau défini par `LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING`, `ERROR`).
- Les clés sensibles (`authorization`, `token`, `access_token`, `id_token`, `refresh_token`, `client_secret`, `secret`, `password`, `cookie`, `api_key`, `x-api-key` et d'autres) sont remplacées par `[REDACTED]`.
- Chaque enregistrement d'audit est également écrit sous forme d'événement de journal : votre chaîne de journalisation détient ainsi une seconde copie de la piste d'audit.

## Sauvegardes

Tout l'état réside dans PostgreSQL : organisations, membres, espaces de travail, connexions de broker et d'IoT Agent (sans les identifiants), autorisations, approbations, enregistrements d'audit, événements des brokers, bus d'événements, correspondances d'équipements et sessions de la console. Les identifiants des brokers résident dans votre environnement ou votre gestionnaire de secrets : sauvegardez-les séparément.

```bash
# Sauvegarde logique
pg_dump --format=custom --file=ngsi-mcp-$(date +%F).dump "$PG_CONN"

# Restauration dans une base vide, puis démarrage de la même version ou d'une version plus récente
pg_restore --clean --if-exists --dbname="$PG_CONN" ngsi-mcp-2026-12-06.dump
```

`$PG_CONN` est une chaîne de connexion libpq (`postgresql://user:pass@host:5432/contextbridge`, sans `+asyncpg`). Avec Docker Compose, vous pouvez exécuter `pg_dump` dans le service `postgres`, ou sauvegarder le volume `pg_data` pendant que la base de données est arrêtée.

## Mises à niveau

1. Lisez les notes de version.
2. Sauvegardez la base de données.
3. Construisez ou récupérez la nouvelle image.
4. Exécutez les migrations avec la **nouvelle** image : `alembic upgrade head` (voir [Installation → Base de données et migrations](installation.md#base-de-données-et-migrations)). Avec Compose, le service `migrate` s'en charge automatiquement avant le démarrage de `app` : `docker compose up -d --build`.
5. Redémarrez ou déployez l'application (`helm upgrade …`).
6. Vérifiez `/readyz`, le journal d'audit et les métriques.

Les migrations sont conçues pour s'exécuter dans le sens ascendant uniquement. Pour un retour arrière (rollback), restaurez la sauvegarde de l'étape 2 et déployez l'image précédente.

## Conservation des enregistrements d'audit

- Chaque organisation enregistre une durée de conservation de l'audit. Dans la Community Edition, elle est de **30 jours**.
- La version actuelle ne supprime **pas** automatiquement les anciens enregistrements d'audit, et le paramètre `AUDIT_RETENTION_DAYS` n'est pas encore appliqué. Purgez les anciens enregistrements conformément à votre politique, par exemple avec une tâche planifiée :

  ```sql
  DELETE FROM audit_events WHERE occurred_at < now() - interval '30 days';
  ```

  Les notifications des brokers (`broker_notification_events`, colonne `received_at`) et les sessions de console expirées (`dashboard_sessions`, colonne `expires_at`) peuvent être nettoyées de la même manière.
- La page **Journal d'audit** affiche les enregistrements les plus récents de l'espace de travail courant. L'export du journal d'audit (CSV/JSON) est une fonctionnalité de la Business Edition. Dans la Community Edition, vous pouvez interroger directement la table `audit_events` ou utiliser les journaux JSON.

## Bus d'événements et lettres mortes

Les notifications des brokers sont acheminées via un bus d'événements durable dans PostgreSQL. Une livraison qui échoue 5 fois (avec un back-off exponentiel pouvant aller jusqu'à 5 minutes) est déplacée dans une file de lettres mortes. Les administrateurs peuvent lister les lettres mortes (`GET /api/v1/events/dead-letter`) et les rejouer (`POST /api/v1/events/dead-letter/{event_id}/replay`).

## Remarques sur le dimensionnement

- `DATABASE_POOL_SIZE` (par défaut 5) s'entend par processus. Dimensionnez `max_connections` de PostgreSQL en tenant compte de chaque réplica et de la tâche de migration.
- Le cache de requêtes est en mémoire, par processus (256 entrées, TTL de 15 secondes).
- Les sessions MCP Streamable HTTP sont conservées dans la mémoire d'un processus. Utilisez des sessions persistantes (sticky sessions) lorsque vous exécutez plusieurs réplicas (voir [Installation](installation.md#kubernetes-avec-helm)).
