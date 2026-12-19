# FAQ und Fehlerbehebung

[English](../en/faq.md) | **Deutsch** | [Français](../fr/faq.md)

## Allgemeines

**Ist die Community Edition für die kommerzielle Nutzung kostenlos?**
Nein. Sie steht unter der Business Source License 1.1. Evaluierung, Entwicklung, Tests und der nicht-kommerzielle Produktivbetrieb sind kostenlos. Jede kommerzielle Nutzung, auch der Produktivbetrieb durch Unternehmen, Behörden und Kommunen sowie das Angebot als gehosteter Dienst, erfordert eine kommerzielle Lizenz von Sensifai. Siehe [Lizenz](editions.md#lizenz).

**Sieht das KI-Modell meine Broker-Zugangsdaten?**
Nein. Zugangsdaten werden auf dem Server aus Umgebungsvariablen aufgelöst und ausschließlich an den Broker gesendet. Sie erscheinen nie in Werkzeugergebnissen, Logs oder der Konsole.

**Kann die KI Daten ändern, ohne dass ich davon erfahre?**
Standardmäßig nicht. Schreibzugriffe sind deaktiviert, bis ein Administrator sie für die Installation und den Broker aktiviert. Selbst dann wartet bei aktivierter Option *Freigabe für Schreibzugriffe erforderlich* (Standard) jede Schreiboperation, bis eine Person die exakten Nutzdaten in der Konsole freigibt. Alle Versuche werden protokolliert.

**Welche NGSI-LD-Funktionen funktionieren auf welchem Broker?**
Das hängt vom Broker ab. Führen Sie `get_broker_capabilities` aus (oder **Verbindung testen** in der Konsole). Orion-LD bietet beispielsweise weder eine Temporal API noch `scopeQ`, Scorpio und Stellio hingegen schon. Nicht unterstützte Funktionen liefern `CAPABILITY_UNSUPPORTED`.

**Ruft der Server JSON-LD-Contexts oder Smart Data Models aus dem Internet ab?**
Nein. Contexts und Modelle sind mitgeliefert. Context-URLs, die weder in der mitgelieferten Liste noch in der Allowlist der Verbindung stehen, werden abgelehnt.

**Kann ich einen anderen Identity Provider als Logto verwenden?**
Für MCP-Tokens ja: Jeder Provider, der JWT-Access-Tokens mit der richtigen Audience und den richtigen Scopes ausstellt, funktioniert. Die Anmeldung an der Konsole liest das Discovery-Dokument von `{LOGTO_ENDPOINT}/oidc/.well-known/openid-configuration`, was Logto entspricht. Siehe [Installation → Andere OIDC-Provider](installation.md#andere-oidc-provider).

## Fehlerbehebung

**Der Server beendet sich sofort mit `Configuration error`.**
Lesen Sie die Meldung. Häufige Ursachen: `MCP_OAUTH_ISSUER` oder `MCP_RESOURCE_AUDIENCE` fehlt bei `MCP_AUTH_MODE=oauth2`, nur ein Teil der `LOGTO_*`-Variablen ist gesetzt, `SESSION_SECRET` ist kürzer als 32 Zeichen, oder `MCP_AUTH_MODE=stdio_local` wird mit `APP_ENV=production` (Standard) kombiniert.

**`STDIO mode requires MCP_AUTH_MODE=stdio_local`.**
`--transport stdio` erfordert `MCP_AUTH_MODE=stdio_local` und ein `APP_ENV`, das nicht `production` ist.

**STDIO funktioniert, aber `list_brokers` ist leer.**
Ohne `DATABASE_URL` verwendet der Server einen leeren In-Memory-Speicher. Lassen Sie `DATABASE_URL` auf die Datenbank verweisen, in der Ihre Broker registriert sind.

**Der MCP-Client erhält `401 Unauthorized`.**
Prüfen Sie das Token: `iss` muss exakt `MCP_OAUTH_ISSUER` entsprechen, `aud` muss `MCP_RESOURCE_AUDIENCE` entsprechen, und das Token darf nicht abgelaufen sein. Sein Signaturschlüssel muss in `MCP_JWKS_URL` enthalten sein. Setzen Sie bei Logto `MCP_JWKS_URL=https://<logto>/oidc/jwks` und fordern Sie das Token für die API-Ressource an (Parameter `resource`).

**Der MCP-Client erhält `403` mit einem Fehler wegen unzureichenden Scopes.**
Dem Token fehlt ein Scope aus `MCP_REQUIRED_SCOPES`. Weisen Sie beim Identity Provider eine Rolle zu, die `ngsi:read` gewährt.

**Anfragen an `/mcp` werden mit „Invalid Host header“ oder „Invalid Origin header“ abgelehnt.**
Ergänzen Sie den `Host`-Wert, den der Server empfängt (zum Beispiel `mcp.example.eu` oder `127.0.0.1:18000` mit Compose), in `MCP_ALLOWED_HOSTS` und den Browser-Origin in `MCP_ALLOWED_ORIGINS`.

**Die Anmeldung an der Konsole schlägt fehl oder läuft in einer Schleife.**
- `503 OIDC_NOT_CONFIGURED`: Setzen Sie `LOGTO_ENDPOINT`, `LOGTO_CLIENT_ID` und `LOGTO_CLIENT_SECRET`.
- Abweichende Redirect-URI beim Provider: Registrieren Sie exakt `PUBLIC_APP_URL` + `/api/v1/auth/callback`.
- „OIDC state does not belong to this browser“: Die Anmeldung wurde unter einem anderen Hostnamen oder in einem anderen Browser gestartet. Öffnen Sie die Konsole exakt unter `PUBLIC_APP_URL`.
- Abgemeldet nach jedem Neustart oder auf einem anderen Replikat: Setzen Sie überall dasselbe `SESSION_SECRET`.

**Das Hinzufügen eines Brokers schlägt mit `SSRF_BLOCKED` fehl.**
Die URL verwendet `http://`, enthält Zugangsdaten oder wird zu einer privaten, Loopback- oder Link-Local-Adresse aufgelöst. Verwenden Sie einen öffentlichen HTTPS-Endpunkt. Für die lokale Entwicklung setzen Sie `ALLOW_LOCAL_HTTP_BROKERS=true` und verwenden `localhost`/`127.0.0.1`. Docker-interne Namen bleiben gesperrt.

**`secret_ref must start with 'bearer-env://' or 'env://'` oder `names a reserved server variable`.**
Geben Sie eine Referenz ein, nicht das Secret selbst, und verwenden Sie einen eigens dafür vorgesehenen Variablennamen (zum Beispiel `bearer-env://CB_BROKER_ORION_TOKEN`). Siehe [Sicherheit → Secret-Referenzen](security.md#secret-referenzen).

**`BROKER_UNAVAILABLE: Missing secret environment reference`.**
Die in der Referenz genannte Variable ist in der Umgebung des Servers nicht gesetzt. Setzen Sie sie und starten Sie den Server neu.

**`Plan quota reached for 'brokers'`.**
Die Community Edition erlaubt 3 Broker-Verbindungen, 1 IoT Agent, 1 Workspace, 1 Organisation und 5 Benutzerplätze. Entfernen Sie eine nicht genutzte Verbindung oder siehe [Editionen](editions.md).

**Schreibwerkzeuge liefern `READ_ONLY_ENFORCED`.**
Aktivieren Sie den passenden Schalter für die Installation (**Zugriff & Mandanten**) und für den Broker (Verbindungseinstellungen).

**Schreibwerkzeuge liefern `APPROVAL_REQUIRED`.**
Das ist beabsichtigt. Geben Sie die Anfrage (die `approval_id` in den Fehlerdetails) auf der Seite **Übersicht** oder **Zugriff & Mandanten** frei und lassen Sie den Agenten anschließend den identischen Aufruf mit `approval_id` wiederholen. Hat der Agent die Nutzdaten geändert, stimmt der Hash nicht mehr überein, und eine neue Freigabe ist erforderlich. Freigaben verfallen nach 10 Minuten.

**Zeitbezogene Abfragen liefern `FORBIDDEN` oder `CAPABILITY_UNSUPPORTED`.**
`FORBIDDEN`: Der Installationsschalter *Zeitbezogenes Lesen* oder der Broker-Schalter *Zeitbezogen* ist deaktiviert. `CAPABILITY_UNSUPPORTED`: Der Broker hat keine Temporal API (Orion-LD), oder für eine Orion-v2-Verbindung ist keine QuantumLeap-URL hinterlegt.

**Push-Benachrichtigungen von Brokern werden abgelehnt.**
`401`: Der Secret-Header stimmt nicht überein. `503 WEBHOOK_NOT_CONFIGURED`: Weder ist eine `webhook_secret_ref` an der Verbindung noch `BROKER_WEBHOOK_SECRET` gesetzt. `403`: *Broker-Push-Ereignisse* ist deaktiviert, oder der Tenant-Header ist für den Broker nicht erlaubt. `413`: Die Nutzdaten sind größer als 256 KiB.

**Der KI-Client erreicht `localhost` nicht.**
Cloud-gehostete Clients (claude.ai, ChatGPT, Gemini im Web) verbinden sich aus der Cloud des Anbieters und benötigen eine öffentliche HTTPS-URL. Verwenden Sie für private Netze STDIO oder einen lokalen Client.

## Fehlercodes

| Code | HTTP | Bedeutung |
|---|---|---|
| `UNAUTHENTICATED` | 401 | Keine oder ungültige Identität |
| `INSUFFICIENT_SCOPE` | 403 | Dem Token fehlt der erforderliche Scope |
| `FORBIDDEN` | 403 | Rolle, Schalter, Gruppe oder Grenze der Edition verweigert die Aktion |
| `READ_ONLY_ENFORCED` | 403 | Ein Schreib-Schalter ist deaktiviert |
| `APPROVAL_REQUIRED` | 403 | Menschliche Freigabe ausstehend, oder die Freigabe passt nicht |
| `TENANT_ACCESS_DENIED` | 403 | Mandant für Aufrufer oder Broker nicht erlaubt |
| `SSRF_BLOCKED` | 400/403 | URL durch die SSRF-Richtlinie abgelehnt |
| `CONTEXT_NOT_ALLOWED` | 403 | `@context`-URL weder mitgeliefert noch in der Allowlist |
| `VALIDATION_FAILED` | 400 | Ungültige Parameter |
| `BROKER_NOT_FOUND` | 404 | Keine solche Verbindung in diesem Workspace |
| `ENTITY_NOT_FOUND` / `NOT_FOUND` | 404 | Entität oder Ressource nicht gefunden |
| `CAPABILITY_UNSUPPORTED` | 501 | Der Broker unterstützt die angeforderte Funktion nicht |
| `BROKER_UNAVAILABLE` | 503 | Broker deaktiviert, nicht erreichbar oder ohne Zugangsdaten |
| `UPSTREAM_ERROR` | 502/503 | Broker oder Identity Provider hat einen Fehler zurückgegeben |
