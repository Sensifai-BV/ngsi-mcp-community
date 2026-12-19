# FAQ et dépannage

[English](../en/faq.md) | [Deutsch](../de/faq.md) | **Français**

## Questions générales

**La Community Edition est-elle gratuite pour un usage commercial ?**
Non. Elle est distribuée sous Business Source License 1.1. L'évaluation, le développement, les tests et l'exploitation en production non commerciale sont gratuits. Tout usage commercial, y compris l'exploitation en production par des entreprises, administrations et collectivités et l'offre sous forme de service hébergé, nécessite une licence commerciale Sensifai. Voir [Licence](editions.md#licence).

**Le modèle d'IA voit-il les identifiants de mes brokers ?**
Non. Les identifiants sont résolus à partir de variables d'environnement sur le serveur et envoyés uniquement au broker. Ils n'apparaissent jamais dans les résultats des outils, dans les journaux ni dans la console.

**L'IA peut-elle modifier des données à mon insu ?**
Pas par défaut. Les écritures sont désactivées tant qu'un administrateur ne les a pas activées pour l'installation et pour le broker. Même dans ce cas, lorsque *Exiger l'approbation des écritures* est activé (par défaut), chaque écriture attend qu'une personne approuve la charge utile exacte dans la console. Toutes les tentatives sont auditées.

**Quelles fonctionnalités NGSI-LD fonctionnent sur quel broker ?**
Cela dépend du broker. Exécutez `get_broker_capabilities` (ou **Test** dans la console). Par exemple, Orion-LD ne propose ni API temporelle ni `scopeQ`, contrairement à Scorpio et Stellio. Les fonctionnalités non prises en charge renvoient `CAPABILITY_UNSUPPORTED`.

**Le serveur récupère-t-il des contextes JSON-LD ou des Smart Data Models sur Internet ?**
Non. Les contextes et les modèles sont fournis avec le serveur. Les URL de contexte qui ne figurent ni dans la liste fournie ni dans la liste d'autorisation de la connexion sont refusées.

**Puis-je utiliser un autre fournisseur d'identité que Logto ?**
Pour les jetons MCP, oui : tout fournisseur qui émet des jetons d'accès JWT avec l'audience et les scopes appropriés convient. La connexion à la console lit le document de découverte à l'adresse `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`, ce qui correspond à Logto. Voir [Installation → Autres fournisseurs OIDC](installation.md#autres-fournisseurs-oidc).

## Dépannage

**Le serveur s'arrête immédiatement avec `Configuration error`.**
Lisez le message. Causes fréquentes : `MCP_OAUTH_ISSUER` ou `MCP_RESOURCE_AUDIENCE` absent alors que `MCP_AUTH_MODE=oauth2`, seule une partie des variables `LOGTO_*` définie, `SESSION_SECRET` de moins de 32 caractères, ou `MCP_AUTH_MODE=stdio_local` avec `APP_ENV=production` (valeur par défaut).

**`STDIO mode requires MCP_AUTH_MODE=stdio_local`.**
`--transport stdio` exige `MCP_AUTH_MODE=stdio_local` et un `APP_ENV` autre que production.

**STDIO fonctionne, mais `list_brokers` est vide.**
Sans `DATABASE_URL`, le serveur utilise un stockage en mémoire vide. Faites pointer `DATABASE_URL` vers la base de données dans laquelle vos brokers sont enregistrés.

**Le client MCP reçoit `401 Unauthorized`.**
Vérifiez le jeton : `iss` doit être exactement égal à `MCP_OAUTH_ISSUER`, `aud` doit être égal à `MCP_RESOURCE_AUDIENCE`, et le jeton ne doit pas être expiré. Sa clé de signature doit figurer dans `MCP_JWKS_URL`. Avec Logto, définissez `MCP_JWKS_URL=https://<logto>/oidc/jwks` et demandez le jeton pour la ressource API (paramètre `resource`).

**Le client MCP reçoit `403` avec une erreur de scope insuffisant.**
Le jeton ne contient pas l'un des scopes de `MCP_REQUIRED_SCOPES`. Attribuez, auprès du fournisseur d'identité, un rôle qui accorde `ngsi:read`.

**Les requêtes vers `/mcp` sont rejetées avec « Invalid Host header » ou « Invalid Origin header ».**
Ajoutez la valeur `Host` reçue par le serveur (par exemple `mcp.example.eu`, ou `127.0.0.1:18000` avec Compose) à `MCP_ALLOWED_HOSTS`, et l'origine du navigateur à `MCP_ALLOWED_ORIGINS`.

**La connexion à la console échoue ou tourne en boucle.**
- `503 OIDC_NOT_CONFIGURED` : définissez `LOGTO_ENDPOINT`, `LOGTO_CLIENT_ID` et `LOGTO_CLIENT_SECRET`.
- URI de redirection non concordante chez le fournisseur : enregistrez exactement `PUBLIC_APP_URL` + `/api/v1/auth/callback`.
- « OIDC state does not belong to this browser » : la connexion a été initiée sur un autre nom d'hôte ou dans un autre navigateur. Ouvrez la console exactement à l'adresse `PUBLIC_APP_URL`.
- Déconnexion après chaque redémarrage ou sur un autre réplica : définissez le même `SESSION_SECRET` partout.

**L'ajout d'un broker échoue avec `SSRF_BLOCKED`.**
L'URL utilise `http://`, contient des identifiants, ou se résout en une adresse privée, de bouclage ou link-local. Utilisez un point de terminaison HTTPS public. Pour le développement local, définissez `ALLOW_LOCAL_HTTP_BROKERS=true` et utilisez `localhost`/`127.0.0.1`. Les noms internes à Docker restent bloqués.

**`secret_ref must start with 'bearer-env://' or 'env://'` ou `names a reserved server variable`.**
Saisissez une référence, et non le secret lui-même, et utilisez un nom de variable dédié (par exemple `bearer-env://CB_BROKER_ORION_TOKEN`). Voir [Sécurité → Références de secret](security.md#références-de-secret).

**`BROKER_UNAVAILABLE: Missing secret environment reference`.**
La variable désignée par la référence n'est pas définie dans l'environnement du serveur. Définissez-la et redémarrez.

**`Plan quota reached for 'brokers'`.**
La Community Edition autorise 3 connexions de broker, 1 IoT Agent, 1 espace de travail, 1 organisation et 5 sièges. Supprimez une connexion inutilisée ou consultez [Éditions](editions.md).

**Les outils d'écriture renvoient `READ_ONLY_ENFORCED`.**
Activez l'interrupteur correspondant pour l'installation (**Accès & Locataires**) et pour le broker (paramètres de la connexion).

**Les outils d'écriture renvoient `APPROVAL_REQUIRED`.**
C'est le comportement attendu. Approuvez la demande (l'`approval_id` figure dans les détails de l'erreur) sur la page **Vue d'ensemble** ou **Accès & Locataires**, puis laissez l'agent répéter l'appel à l'identique avec `approval_id`. Si l'agent a modifié la charge utile, l'empreinte ne correspond plus et une nouvelle approbation est nécessaire. Les approbations expirent au bout de 10 minutes.

**Les requêtes temporelles renvoient `FORBIDDEN` ou `CAPABILITY_UNSUPPORTED`.**
`FORBIDDEN` : l'interrupteur d'installation *Lectures temporelles* ou l'interrupteur de broker *Temporel* est désactivé. `CAPABILITY_UNSUPPORTED` : le broker ne dispose pas d'API temporelle (Orion-LD), ou une connexion Orion v2 n'a pas d'URL QuantumLeap.

**Les notifications push des brokers sont rejetées.**
`401` : l'en-tête de secret ne correspond pas. `503 WEBHOOK_NOT_CONFIGURED` : aucun `webhook_secret_ref` sur la connexion et aucun `BROKER_WEBHOOK_SECRET`. `403` : *Événements push des brokers* est désactivé, ou l'en-tête de locataire n'est pas autorisé pour le broker. `413` : la charge utile dépasse 256 Kio.

**Le client d'IA ne parvient pas à joindre `localhost`.**
Les clients hébergés dans le cloud (claude.ai, ChatGPT, Gemini web) se connectent depuis le cloud du fournisseur et ont besoin d'une URL HTTPS publique. Pour les réseaux privés, utilisez STDIO ou un client local.

## Codes d'erreur

| Code | HTTP | Signification |
|---|---|---|
| `UNAUTHENTICATED` | 401 | Identité absente ou invalide |
| `INSUFFICIENT_SCOPE` | 403 | Le jeton ne contient pas le scope requis |
| `FORBIDDEN` | 403 | Un rôle, un interrupteur, un groupe ou une limite d'édition refuse l'action |
| `READ_ONLY_ENFORCED` | 403 | Un interrupteur d'écriture est désactivé |
| `APPROVAL_REQUIRED` | 403 | Approbation humaine en attente, ou approbation non concordante |
| `TENANT_ACCESS_DENIED` | 403 | Locataire non autorisé pour l'appelant ou le broker |
| `SSRF_BLOCKED` | 400/403 | URL refusée par la politique SSRF |
| `CONTEXT_NOT_ALLOWED` | 403 | URL de `@context` ni fournie ni présente dans la liste d'autorisation |
| `VALIDATION_FAILED` | 400 | Paramètres invalides |
| `BROKER_NOT_FOUND` | 404 | Connexion inexistante dans cet espace de travail |
| `ENTITY_NOT_FOUND` / `NOT_FOUND` | 404 | Entité ou ressource introuvable |
| `CAPABILITY_UNSUPPORTED` | 501 | Le broker ne prend pas en charge la fonctionnalité demandée |
| `BROKER_UNAVAILABLE` | 503 | Broker désactivé, injoignable ou identifiants manquants |
| `UPSTREAM_ERROR` | 502/503 | Le broker ou le fournisseur d'identité a renvoyé une erreur |
