# Sicherheit

[English](../en/security.md) | **Deutsch** | [Français](../fr/security.md)

Sensifai NGSI MCP steht zwischen KI-Assistenten und operativen Kontextdaten. Die Entwurfsregel lautet **Fail Closed**: Alles, was nicht ausdrücklich erlaubt ist, wird abgelehnt, und jede Entscheidung wird protokolliert.

## Schutzebenen im Überblick

| Ebene | Mechanismus |
|---|---|
| MCP-Endpunkt `/mcp` | OAuth-2.1-Bearer-Tokens (JWT): Signatur über JWKS, `iss`, `aud`, `exp` und Scopes. Schutz gegen DNS-Rebinding (erlaubte Hosts und Origins) |
| Webkonsole | OIDC Authorization Code Flow mit PKCE (S256), Nonce und browsergebundenem State-Cookie. Serverseitige Sitzungen. Same-Origin-Prüfungen |
| Autorisierung | Organisationsrollen, Berechtigungsschalter für Installation und Broker, Scopes, Gruppen, Mandantentrennung |
| Schreibzugriffe | Explizites `confirm`, einmalig gültige menschliche Freigabe, gebunden an den Hash der Nutzdaten, Werkzeuge für Vorschau und Prüfung |
| Ausgehende Aufrufe | SSRF-Schutz mit IP-Prüfung beim Verbindungsaufbau. Zugangsdaten nur über Secret-Referenzen. Tokens des Aufrufers werden nie weitergereicht |
| Eingehende Ereignisse | Webhook-Secret je Broker, Vergleich in konstanter Zeit, Prüfung von Größe und Mandant |
| Daten | Offline-JSON-LD-Contexts mit Allowlist. Schwärzung von Secrets in Logs, Subscriptions und Gerätedaten |
| Nachvollziehbarkeit | Audit-Log aller Aufrufe und Entscheidungen, Metriken und Traces |

## MCP-Authentifizierung (OAuth 2.1)

- Mit `MCP_AUTH_MODE=oauth2` (Standard) arbeitet `/mcp` als OAuth-2.1-Resource-Server. Jede Anfrage benötigt `Authorization: Bearer <JWT>`.
- Das Token wird gegen das JWKS unter `MCP_JWKS_URL` geprüft (Algorithmen RS256, ES256, ES384, ES512). `iss` muss `MCP_OAUTH_ISSUER` entsprechen und `aud` muss `MCP_RESOURCE_AUDIENCE` entsprechen (Audience-Bindung nach RFC 8707). `exp`, `iss`, `aud` und `sub` sind Pflicht.
- Scopes: `MCP_REQUIRED_SCOPES` (Standard `ngsi:read`) bei jeder Anfrage. `ngsi:write` für Schreibwerkzeuge (solange *Scope `ngsi:write` erforderlich* aktiviert ist). `sdm:read` für `validate_sdm_entity`.
- Der Server veröffentlicht Protected-Resource-Metadaten nach RFC 9728 unter `/.well-known/oauth-protected-resource/mcp`, damit Clients den Autorisierungsserver finden.
- **Kein Token-Passthrough:** Das Access-Token des Aufrufers wird nie an einen Broker gesendet. Broker-Aufrufe verwenden die eigenen Zugangsdaten der Verbindung.
- `MCP_AUTH_MODE=stdio_local` deaktiviert die Token-Prüfung für die lokale Einzelplatznutzung. Bei `APP_ENV=production` wird dieser Modus abgelehnt. Der lokale Aufrufer besitzt nur Lese-Scopes.
- Anfragen an `/mcp` müssen einen `Host`-Header mitführen, der in `MCP_ALLOWED_HOSTS` aufgeführt ist. Browser-Anfragen müssen einen `Origin` mitführen, der in `MCP_ALLOWED_ORIGINS` aufgeführt ist.

## Anmeldung an der Konsole (OIDC)

- Der Server ist ein vertraulicher OIDC-Client. Die Anmeldung nutzt den Authorization Code Flow mit **PKCE S256**, einer zufälligen **Nonce** und einem zufälligen **State**. Der State wird zusätzlich in einem `HttpOnly`-Cookie gespeichert (`cb_oidc_state`, 10 Minuten, Pfad `/api/v1/auth`), sodass ein in einem anderen Browser gestarteter Callback abgelehnt wird (Schutz gegen Login-CSRF). Ausstehende Anmeldeversuche gelten nur einmal.
- Die Signatur des ID-Tokens wird über das JWKS des Providers geprüft, zusammen mit `iss`, `aud` (= Client-ID), `exp`, `iat` und der Nonce. Nur verifizierte E-Mail-Adressen gelten als vertrauenswürdig.
- Tokens des Providers verbleiben auf dem Server. Der Browser erhält nur das signierte Sitzungscookie `cb_session` mit `HttpOnly` und `SameSite=Lax` (als `Secure` markiert bei einer `PUBLIC_APP_URL` mit `https://`). Es ist eine Stunde gültig, und die Sitzung wird in PostgreSQL gespeichert.
- Zustandsändernde Konsolenanfragen müssen von einem Origin stammen, der in `MCP_ALLOWED_ORIGINS` aufgeführt ist.
- Die Organisationsmitgliedschaft wird bei jeder Anfrage erneut geprüft. Entfernte oder herabgestufte Mitglieder verlieren den Zugriff sofort.
- **Erste Anmeldung:** Ein Benutzer, der noch kein Mitglied ist, tritt der Standardorganisation mit der höchsten Rolle bei, die in den Rollen-Claims des ID-Tokens gefunden wird. Gibt es keine, wird der erste Benutzer als Owner eingetragen und erhält `admin`, und **auch spätere neue Benutzer ohne Rollen-Claim erhalten `admin`**. Lassen Sie bei Ihrem Identity Provider nur vertrauenswürdige Benutzer zur Anmeldung an der Konsolenanwendung zu (deaktivieren Sie die offene Selbstregistrierung oder schränken Sie die Anwendung ein), oder senden Sie Rollen-Claims mit.

## Rollen und Berechtigungen

- Rollen: `viewer` < `operator` < `approver` < `admin` < `owner`. Siehe [Funktionen](features.md#organisationen-workspaces-und-rollen).
- **Viewer können niemals schreiben.** Ein Aufrufer mit der Organisationsrolle `viewer` wird von jedem Schreibwerkzeug abgewiesen, selbst wenn das Token `ngsi:write` enthält.
- Organisationsrollennamen in einem MCP-Access-Token werden ignoriert. Maßgeblich ist die gespeicherte Mitgliedschaft.
- Installationsschalter (Lesen, zeitbezogenes Lesen, Subscriptions lesen, Broker-Push-Ereignisse, Entitäten schreiben, Entitäten löschen, Subscriptions schreiben, Freigabe für Schreibzugriffe erforderlich, Scope `ngsi:write` erforderlich) und Broker-Schalter (aktiviert, Schreiben, Löschen, Subscriptions schreiben, zeitbezogen) werden von `admin`/`owner` in der Konsole verwaltet. Alle schreibbezogenen Schalter sind standardmäßig **deaktiviert**. Jede Änderung wird protokolliert.
- **Gruppen** können Mitglieder auf ausgewählte Broker und Mandanten beschränken.

## Kontrollierte Schreibzugriffe und menschliche Freigabe

- Jedes Schreibwerkzeug akzeptiert `confirm`. Setzen Sie es auf `true`, um die Absicht zu erklären. Für sich allein autorisiert es niemals eine Schreiboperation.
- Ist **Freigabe für Schreibzugriffe erforderlich** aktiviert (Standard), legt der erste Aufruf eine ausstehende Freigabe an, die an den SHA-256-Hash aus Operation, Broker, Mandant, Ziel, Nutzdaten und `@context`-URLs gebunden ist, und liefert `APPROVAL_REQUIRED`. Ein `approver`, `admin` oder `owner` gibt sie in der Konsole frei oder lehnt sie ab. Der ursprüngliche Antragsteller wiederholt anschließend den identischen Aufruf mit der `approval_id`.
- Freigaben gelten **nur einmal**, **verfallen nach 10 Minuten** und können nur vom ursprünglichen Antragsteller und nur für exakt die freigegebenen Nutzdaten eingelöst werden. Jede Änderung erfordert eine neue Freigabe.
- `preview_change_plan` (Probelauf mit Diff und Rollback-Patch) und `verify_change_outcome` (Prüfung nach dem Schreiben) unterstützen einen Ablauf aus Prüfen vorab und Verifizieren danach.
- In der Community Edition darf der Antragsteller seine eigene Anfrage freigeben. Die Freigabe durch eine *andere* Person zu verlangen (Vier-Augen-Prinzip), ist eine Funktion der Business Edition (siehe [Editionen](editions.md)).

## Mandantentrennung

- Jeder Workspace (Installation) ist isoliert: Broker, IoT Agents, Freigaben, Ereignisse und Audit-Einträge gehören zu genau einem Workspace. Ein Broker-Profil aus einem anderen Workspace wird abgelehnt.
- Jede Verbindung kann die NGSI-LD-Tenants bzw. FIWARE-Services einschränken, die sie zulässt. Aufrufer können über die Token-Claims `tenants` oder `ngsild_tenants` eingeschränkt werden. Ein angefragter Mandant muss auf beiden Seiten erlaubt sein. Ohne Angabe wird die Schnittmenge verwendet. Andernfalls antwortet der Server mit `TENANT_ACCESS_DENIED`.
- Der Abfrage-Cache ist nach Workspace, Broker und Mandant partitioniert.
- Push-Benachrichtigungen mit einem Tenant-Header, den der Broker nicht zulässt, werden abgelehnt.

## SSRF-Schutz

Jede ausgehende URL (Broker, QuantumLeap, IoT Agent, JSON-LD-Context) wird bei der Registrierung und erneut bei jeder Anfrage geprüft:

- Nur `https://` ist erlaubt. Mit `ALLOW_LOCAL_HTTP_BROKERS=true` sind für Broker und IoT Agents zusätzlich `http://` und die Hosts `localhost`, `127.0.0.1` und `::1` erlaubt (nur für die Entwicklung). `@context`-URLs müssen immer HTTPS verwenden.
- URLs mit eingebetteten Zugangsdaten werden abgelehnt.
- Die Hostnamen `localhost`, `localhost.localdomain` und `*.internal` sind gesperrt.
- Literale IP-Adressen und **alle aufgelösten Adressen** werden abgelehnt, wenn sie privat, Loopback, Link-Local (einschließlich Cloud-Metadatenadressen wie `169.254.169.254`), Multicast, reserviert oder unspezifiziert sind. IPv4-gemappte IPv6-Adressen werden zuvor entpackt.
- **Schutz gegen DNS-Rebinding:** Der HTTP-Transport löst den Hostnamen beim Verbindungsaufbau selbst auf, verweigert die Verbindung, sobald eine Adresse intern ist, und verbindet sich mit genau der geprüften IP-Adresse. TLS prüft das Zertifikat weiterhin für den ursprünglichen Hostnamen.

Folge: Broker in privaten Netzen (RFC 1918, Docker- oder Kubernetes-Clusternetze) sind nicht direkt erreichbar. Stellen Sie sie über einen öffentlichen HTTPS-Endpunkt bereit, zum Beispiel einen Ingress mit Authentifizierung.

## Secret-Referenzen

Zugangsdaten für Broker und IoT Agents werden nie in der Datenbank gespeichert. Eine Verbindung speichert nur eine **Referenz** auf eine Umgebungsvariable des Serverprozesses:

| Schema | Inhalt der Variable | An den Broker gesendet als |
|---|---|---|
| `bearer-env://VAR_NAME` | Ein Token | `Authorization: Bearer <token>` |
| `env://VAR_NAME` | Ein JSON-Objekt mit Headern als Zeichenketten, z. B. `{"X-Api-Key": "…", "Fiware-ServicePath": "/"}` | Diese Header |

Regeln:

- Der Variablenname muss `[A-Z_][A-Z0-9_]{1,127}` entsprechen. Rohe Tokens, Passwörter oder sonstige Werte werden abgelehnt.
- Referenzen **dürfen nicht auf die eigenen Secrets des Servers verweisen**. Präfixe wie `LOGTO_`, `MCP_`, `DATABASE_`, `SESSION_`, `OTEL_`, `PG`, `AWS_`, `AZURE_`, `GOOGLE_`, `GCP_`, `KUBERNETES_`, `GITHUB_`, `DOCKER_`, `SSH_`, `CONTEXTBRIDGE_` und Namen wie `BROKER_WEBHOOK_SECRET`, `PATH`, `HOME` und `PUBLIC_APP_URL` sind reserviert.
- Mit `SECRET_REF_REQUIRED_PREFIX` (zum Beispiel `CB_BROKER_`) muss jede Referenz mit diesem Präfix beginnen. Für die Produktion empfohlen.
- Der Authentifizierungsmodus `none` verlangt eine leere Referenz. Jeder andere Authentifizierungsmodus verlangt eine Referenz.
- Die Konsole zeigt nur an, ob eine Referenz gesetzt ist, niemals deren Wert.

Webhook-Secrets verwenden dieselben Schemata (`webhook_secret_ref`).

## Push-Webhooks von Brokern

- Endpunkte: `/webhooks/brokers/{broker_id}` und `/webhooks/installations/{installation_id}/brokers/{broker_id}`.
- Der Broker muss das gemeinsame Secret in `X-ContextBridge-Webhook-Secret` oder als `Authorization: Bearer …` senden. Das Secret stammt aus der `webhook_secret_ref` der Verbindung, mit `BROKER_WEBHOOK_SECRET` als Fallback. Ist keines von beiden gesetzt, werden Benachrichtigungen abgelehnt (`503`). Der Vergleich erfolgt in konstanter Zeit.
- Grenzen: nur JSON-Objekte als Body, höchstens 256 KiB, der Mandant muss erlaubt sein. Webhooks lassen sich mit dem Installationsschalter **Broker-Push-Ereignisse** deaktivieren.
- Verwenden Sie für jeden Broker ein eigenes Secret und betreiben Sie den Webhook-Pfad ausschließlich über HTTPS.

## JSON-LD und Smart Data Models

- Die JSON-LD-Verarbeitung nutzt einen Document Loader, der ausschließlich **mitgelieferte Contexts** (ETSI-NGSI-LD-Core-Contexts v1.6–v1.9 und einen Smart-Data-Models-Context) oder Contexts aus der Allowlist der Verbindung bereitstellt. Entfernte Contexts werden während der Verarbeitung nie abgerufen; Context-Injection und SSRF über `@context` sind damit ausgeschlossen.
- An Schreibwerkzeuge übergebene `context_urls` müssen in der Allowlist stehen und HTTPS verwenden.
- Der Katalog der Smart Data Models ist mitgeliefert und funktioniert offline.

## Datenschutz in Antworten und Logs

- Logs werden als JSON nach stderr geschrieben. Werte sensibler Schlüssel (Tokens, Secrets, Passwörter, Authorization-Header und Ähnliches) werden durch `[REDACTED]` ersetzt.
- Subscription-Auflistungen schwärzen Zugangsdaten für Benachrichtigungen. Auflistungen von IoT-Geräten schwärzen API-Schlüssel und Secrets.
- Antworten sind begrenzt (Seitengrößen, Budget von 256 KiB) und werden bei Kürzung gekennzeichnet.

## Audit-Log

Jeder Werkzeugaufruf und jede administrative Aktion wird mit Zeitpunkt, Subject, Client-ID, Aktion, Broker, Mandant, Entscheidung (`ALLOW`, `DENY`, `ERROR`, `PENDING_APPROVAL`), Fehlercode, Latenz, Trace-ID und Request-ID protokolliert. Bei freigegebenen Schreiboperationen wird zusätzlich die freigebende Person erfasst. Die Einträge werden in PostgreSQL gespeichert (Tabelle `audit_events`), als strukturierte Logs ausgegeben und auf der Seite **Prüfprotokoll** angezeigt. Siehe [Betrieb → Aufbewahrung des Audit-Logs](operations.md#aufbewahrung-des-audit-logs).

## Härtungs-Checkliste

- [ ] `APP_ENV=production`, `MCP_AUTH_MODE=oauth2`.
- [ ] Durchgängig HTTPS. `PUBLIC_APP_URL` und `MCP_PUBLIC_URL` verwenden `https://`. HSTS ist am Proxy gesetzt.
- [ ] `MCP_ALLOWED_HOSTS` und `MCP_ALLOWED_ORIGINS` enthalten nur Ihren öffentlichen Host und Origin.
- [ ] `MCP_RESOURCE_AUDIENCE` entspricht Ihrer MCP-URL, und der Identity Provider stellt Tokens für genau diese Audience aus.
- [ ] `MCP_JWKS_URL` ist explizit gesetzt.
- [ ] `SESSION_SECRET` ist gesetzt (mindestens 32 zufällige Zeichen), auf allen Replikaten identisch und als Secret abgelegt.
- [ ] Die Anmeldung an der Konsole ist beim Identity Provider auf vertrauenswürdige Benutzer beschränkt, oder Rollen-Claims sind konfiguriert. Mitgliedschaften und Rollen sind unter **Team & Organisation** überprüft.
- [ ] Minimale Rechte: Die meisten Benutzer erhalten nur `ngsi:read`, `ngsi:write` nur diejenigen, die es benötigen. Viewer für Mitarbeitende mit reinem Lesebedarf.
- [ ] Schreib-Schalter sind deaktiviert, sofern nicht benötigt. **Freigabe für Schreibzugriffe erforderlich** und **Scope `ngsi:write` erforderlich** bleiben aktiviert. Löschen ist deaktiviert.
- [ ] `ALLOW_LOCAL_HTTP_BROKERS=false`.
- [ ] `SECRET_REF_REQUIRED_PREFIX` ist gesetzt. Broker-Zugangsdaten werden aus einem Secret Manager bereitgestellt.
- [ ] Ein eigenes Webhook-Secret je Broker (`webhook_secret_ref`). `BROKER_WEBHOOK_SECRET` nur als Fallback.
- [ ] Erlaubte Mandanten sind für jede Verbindung gesetzt, die mehrere Mandanten bedient.
- [ ] `/metrics` ist nur aus dem Monitoring erreichbar. PostgreSQL ist nicht öffentlich erreichbar.
- [ ] Die Datenbank ist im Ruhezustand verschlüsselt und gesichert. Audit-Einträge werden gemäß Ihren Richtlinien aufbewahrt oder gelöscht.
- [ ] Der Container läuft ohne Root-Rechte mit schreibgeschütztem Root-Dateisystem (Standard des Helm-Charts). Ausgehender Verkehr ist per NetworkPolicy auf die benötigten Ports beschränkt.
- [ ] Abhängigkeiten und Image werden regelmäßig gescannt (`pip-audit`, `npm audit`).

## Sicherheitslücken melden

Eröffnen Sie für Sicherheitsprobleme keine öffentlichen GitHub-Issues. Melden Sie sie vertraulich an **security@sensifai.com**, wie in [SECURITY.md](../../SECURITY.md) beschrieben.
