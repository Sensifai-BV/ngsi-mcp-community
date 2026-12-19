# Éditions

[English](../en/editions.md) | [Deutsch](../de/editions.md) | **Français**

Sensifai NGSI MCP est proposé en deux éditions.

- **Community Edition** (ce dépôt) : à code source disponible sous Business Source License 1.1. Gratuite pour l'évaluation, le développement, les tests et l'usage non commercial ; tout usage commercial nécessite une licence Sensifai (voir [Licence](#licence)). C'est la passerelle MCP complète pour une équipe : lecture, données temporelles et écritures encadrées.
- **Business Edition** : une édition commerciale de Sensifai destinée aux grandes organisations et aux environnements réglementés. Elle ne fait **pas** partie de ce dépôt. Sensifai peut l'héberger pour vous, ou vous pouvez l'exploiter vous-même sous licence commerciale.

## Comparaison

| | Community | Business |
|---|---|---|
| Licence | BSL 1.1 : gratuite pour l'usage non commercial, licence Sensifai requise pour l'usage commercial | Commerciale |
| Hébergement | Auto-hébergé | Hébergé par Sensifai, ou auto-hébergé sous licence |
| Organisations | 1 | Illimitées |
| Espaces de travail | 1 | Illimités |
| Sièges (membres + invitations en attente) | 5 | Illimités |
| Connexions de broker | 3 | Illimitées |
| IoT Agents | 1 | Illimités |
| Appels MCP | Illimités | Illimités |
| NGSI-LD (Orion-LD, Scorpio, Stellio), NGSI-v2 + QuantumLeap | ✓ | ✓ |
| Lectures, requêtes géographiques, projections, Smart Data Models, graphe sémantique | ✓ | ✓ |
| Requêtes temporelles | ✓ | ✓ |
| Webhooks push des brokers et ressources d'événements en direct | ✓ | ✓ |
| Inspection des IoT Agents et diagnostic des équipements | ✓ | ✓ |
| Écritures encadrées avec approbation humaine (`approval_id`) | ✓ | ✓ |
| Planification des requêtes, aperçu et vérification des modifications | ✓ | ✓ |
| Rôles, groupes, isolation des locataires, protection SSRF, références de secret | ✓ | ✓ |
| Journal d'audit | ✓ (durée de conservation de 30 jours) | ✓ (conservation plus longue) |
| **Approbations selon le principe des quatre yeux :** l'approbateur doit être une personne différente du demandeur | – | ✓ |
| **Requêtes fédérées** sur de nombreux brokers en un seul appel, avec provenance par entité | – | ✓ |
| **Pilotage des équipements IoT** (commandes envoyées aux équipements, soumises à des verrous et à une approbation distincts) | – | ✓ |
| **Masquage d'attributs ABAC** (règles basées sur les attributs, par espace de travail) | – | ✓ |
| **Moteurs de politiques externes :** politiques Open Policy Agent (OPA) et W3C ODRL | – | ✓ |
| **Export de l'audit** | – | ✓ |
| Support de Sensifai | Communautaire (tickets GitHub) | ✓ |

Lorsqu'une installation Community atteint une limite, le serveur répond par une erreur `FORBIDDEN` qui nomme la limite atteinte et renvoie vers la Business Edition, par exemple lorsque vous ajoutez un quatrième broker ou invitez un sixième membre.

## Licence

La Community Edition est **à code source disponible** (source-available) sous la [Business Source License 1.1](../../LICENSE) (BSL). Ce n'est pas une licence open source reconnue par l'OSI.

| Autorisé gratuitement | Licence commerciale Sensifai requise |
|---|---|
| Lire, copier, modifier et redistribuer le code | Toute utilisation en production par une entreprise, une administration, une collectivité, un opérateur de services publics ou toute autre organisation dans le cadre de son activité, de son fonctionnement ou de ses missions publiques |
| Évaluer, développer et tester, y compris en entreprise | Toute utilisation pour laquelle vous ou un tiers êtes rémunéré ou obtenez un avantage commercial |
| Utiliser en production pour des projets personnels non rémunérés | Proposer le logiciel, ou un service qui en dépend, à des tiers (hébergé, géré ou intégré) |
| Enseignement et recherche académique non commandée | |

Les conditions complètes, y compris la définition de *Commercial Use*, figurent dans [LICENSE](../../LICENSE) (seul le texte anglais fait foi). Pour obtenir une licence commerciale, contactez Sensifai sur <https://sensifai.com/en/contact>. Tout contrat Business Edition inclut une licence commerciale de la Community Edition.

Chaque version passe sous licence Apache 2.0 quatre ans après sa publication. Pour la version actuelle, cette date est le 19/12/2030.

Les contributions sont acceptées aux conditions de [CONTRIBUTING.md](../../CONTRIBUTING.md#license).

## Passer à la Business Edition

Contactez Sensifai à l'adresse **<https://sensifai.com/en/contact>** pour une offre hébergée ou une licence auto-hébergée. Indiquez-nous combien de brokers, d'espaces de travail et d'utilisateurs vous prévoyez d'exploiter, et si vous avez besoin d'un hébergement dans l'UE. Sensifai vous aidera à migrer vos connexions et votre configuration existantes.

## Pourquoi deux éditions ?

La Community Edition est un produit complet, de qualité production, pour une équipe, et son cœur (adaptateurs de broker, modèle de sécurité et outils MCP) est développé de manière ouverte. La Business Edition finance la poursuite du développement et ajoute les fonctionnalités de gouvernance et de passage à l'échelle dont les grandes organisations ont besoin.
