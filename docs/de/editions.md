# Editionen

[English](../en/editions.md) | **Deutsch** | [Français](../fr/editions.md)

Sensifai NGSI MCP ist in zwei Editionen erhältlich.

- **Community Edition** (dieses Repository): Source-available unter der Business Source License 1.1. Kostenlos für Evaluierung, Entwicklung, Tests und nicht-kommerzielle Nutzung; die kommerzielle Nutzung erfordert eine Lizenz von Sensifai (siehe [Lizenz](#lizenz)). Sie ist die vollständige MCP-Brücke für Lesen, zeitbezogene Abfragen und kontrollierte Schreibzugriffe für ein Team.
- **Business Edition**: eine kommerzielle Edition von Sensifai für größere Organisationen und regulierte Umgebungen. Sie ist **nicht** Teil dieses Repositorys. Sensifai kann sie für Sie hosten, oder Sie betreiben sie selbst unter einer kommerziellen Lizenz.

## Vergleich

| | Community | Business |
|---|---|---|
| Lizenz | BSL 1.1: kostenlos für nicht-kommerzielle Nutzung, kommerzielle Nutzung erfordert eine Sensifai-Lizenz | Kommerziell |
| Hosting | Selbst betrieben | Von Sensifai gehostet oder unter Lizenz selbst betrieben |
| Organisationen | 1 | Unbegrenzt |
| Workspaces | 1 | Unbegrenzt |
| Benutzerplätze (Mitglieder + ausstehende Einladungen) | 5 | Unbegrenzt |
| Broker-Verbindungen | 3 | Unbegrenzt |
| IoT Agents | 1 | Unbegrenzt |
| MCP-Aufrufe | Unbegrenzt | Unbegrenzt |
| NGSI-LD (Orion-LD, Scorpio, Stellio), NGSI-v2 + QuantumLeap | ✓ | ✓ |
| Lesen, Geo-Abfragen, Projektionen, Smart Data Models, semantischer Graph | ✓ | ✓ |
| Zeitbezogene Abfragen | ✓ | ✓ |
| Push-Webhooks von Brokern und Live-Ereignisressourcen | ✓ | ✓ |
| Untersuchung von IoT Agents und Gerätediagnose | ✓ | ✓ |
| Kontrollierte Schreibzugriffe mit menschlicher Freigabe (`approval_id`) | ✓ | ✓ |
| Abfrageplanung, Änderungsvorschau und -prüfung | ✓ | ✓ |
| Rollen, Gruppen, Mandantentrennung, SSRF-Schutz, Secret-Referenzen | ✓ | ✓ |
| Audit-Log | ✓ (Aufbewahrungsfrist 30 Tage) | ✓ (längere Aufbewahrung) |
| **Freigaben nach dem Vier-Augen-Prinzip:** Die freigebende Person muss eine andere sein als der Antragsteller | – | ✓ |
| **Föderierte Abfragen** über viele Broker in einem Aufruf, mit Herkunftsangaben je Entität | – | ✓ |
| **Ansteuerung von IoT-Geräten** (Befehle an Geräte, gesondert abgesichert und freigegeben) | – | ✓ |
| **ABAC-Schwärzung von Attributen** (attributbasierte Regeln je Workspace) | – | ✓ |
| **Externe Policy Engines:** Open Policy Agent (OPA) und W3C-ODRL-Richtlinien | – | ✓ |
| **Audit-Export** | – | ✓ |
| Support durch Sensifai | Community (GitHub-Issues) | ✓ |

Erreicht eine Community-Installation eine Grenze, antwortet der Server mit einem Fehler `FORBIDDEN`, der die Grenze benennt und auf die Business Edition verweist – zum Beispiel, wenn Sie einen vierten Broker hinzufügen oder ein sechstes Mitglied einladen.

## Lizenz

Die Community Edition ist **Source-available** unter der [Business Source License 1.1](../../LICENSE) (BSL). Sie ist keine von der OSI anerkannte Open-Source-Lizenz.

| Kostenlos erlaubt | Kommerzielle Lizenz von Sensifai erforderlich |
|---|---|
| Den Code lesen, kopieren, verändern und weitergeben | Jeder Produktivbetrieb durch ein Unternehmen, eine Behörde, eine Kommune, einen Versorger oder eine andere Organisation im Rahmen ihres Geschäfts, ihres Betriebs oder ihrer öffentlichen Aufgaben |
| Evaluierung, Entwicklung und Tests, auch in Unternehmen | Jede Nutzung, für die Sie oder Dritte bezahlt werden oder einen kommerziellen Vorteil erhalten |
| Produktivbetrieb für private, unbezahlte Projekte | Das Angebot der Software oder eines darauf aufbauenden Dienstes an Dritte (gehostet, verwaltet oder eingebettet) |
| Lehre und nicht beauftragte akademische Forschung | |

Die vollständigen Bedingungen, einschließlich der Definition von *Commercial Use*, stehen in [LICENSE](../../LICENSE) (maßgeblich ist der englische Text). Eine kommerzielle Lizenz erhalten Sie über <https://sensifai.com/en/contact>. Jeder Vertrag über die Business Edition enthält eine kommerzielle Lizenz für die Community Edition.

Jede Version geht vier Jahre nach ihrer Veröffentlichung in die Apache License 2.0 über. Für die aktuelle Version ist das der 19.12.2030.

Beiträge werden zu den Bedingungen in [CONTRIBUTING.md](../../CONTRIBUTING.md#license) angenommen.

## Wechsel zur Business Edition

Wenden Sie sich unter **<https://sensifai.com/en/contact>** an Sensifai, um einen gehosteten Tarif oder eine Lizenz für den Eigenbetrieb zu erhalten. Teilen Sie uns mit, wie viele Broker, Workspaces und Benutzer Sie betreiben möchten und ob Sie Hosting in der EU benötigen. Sensifai unterstützt Sie bei der Übernahme Ihrer bestehenden Verbindungen und Konfiguration.

## Warum zwei Editionen?

Die Community Edition ist ein vollständiges, produktionsreifes Produkt für ein Team, und ihr Kern (Broker-Adapter, Sicherheitsmodell und MCP-Werkzeuge) wird offen entwickelt. Die Business Edition finanziert die Weiterentwicklung und ergänzt die Governance- und Skalierungsfunktionen, die größere Organisationen benötigen.
