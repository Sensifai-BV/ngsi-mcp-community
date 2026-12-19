# Editions

**English** | [Deutsch](../de/editions.md) | [Français](../fr/editions.md)

Sensifai NGSI MCP comes in two editions.

- **Community Edition** (this repository): source-available under the Business Source License 1.1. Free for evaluation, development, testing and non-commercial use; commercial use requires a license from Sensifai (see [Licensing](#licensing)). It is the complete read, temporal and governed-write MCP bridge for one team.
- **Business Edition**: a commercial edition from Sensifai for larger organizations and regulated environments. It is **not** part of this repository. Sensifai can host it for you, or you can run it yourself under a commercial license.

## Comparison

| | Community | Business |
|---|---|---|
| License | BSL 1.1: free for non-commercial use, commercial use needs a Sensifai license | Commercial |
| Hosting | Self-hosted | Hosted by Sensifai, or self-hosted under license |
| Organizations | 1 | Unlimited |
| Workspaces | 1 | Unlimited |
| Seats (members + pending invitations) | 5 | Unlimited |
| Broker connections | 3 | Unlimited |
| IoT Agents | 1 | Unlimited |
| MCP calls | Unlimited | Unlimited |
| NGSI-LD (Orion-LD, Scorpio, Stellio), NGSI-v2 + QuantumLeap | ✓ | ✓ |
| Reads, geo queries, projections, Smart Data Models, semantic graph | ✓ | ✓ |
| Temporal queries | ✓ | ✓ |
| Broker push webhooks and live event resources | ✓ | ✓ |
| IoT Agent inspection and device diagnostics | ✓ | ✓ |
| Governed writes with human approval (`approval_id`) | ✓ | ✓ |
| Query planning, change preview and verification | ✓ | ✓ |
| Roles, groups, tenant isolation, SSRF protection, secret references | ✓ | ✓ |
| Audit log | ✓ (30-day retention period) | ✓ (longer retention) |
| **Four-eyes approvals:** the approver must be a different person than the requester | – | ✓ |
| **Federated queries** across many brokers in one call, with per-entity provenance | – | ✓ |
| **IoT device actuation** (commands to devices, separately gated and approved) | – | ✓ |
| **ABAC attribute redaction** (per-workspace attribute-based rules) | – | ✓ |
| **External policy engines:** Open Policy Agent (OPA) and W3C ODRL policies | – | ✓ |
| **Audit export** | – | ✓ |
| Support from Sensifai | Community (GitHub issues) | ✓ |

When a Community installation reaches a limit, the server answers with a `FORBIDDEN` error that names the limit and links to the Business Edition, for example when you add a fourth broker or invite a sixth member.

## Licensing

The Community Edition is **source-available** under the [Business Source License 1.1](../../LICENSE) (BSL). It is not an OSI open-source license.

| You may, free of charge | You need a commercial license from Sensifai |
|---|---|
| Read, copy, modify and redistribute the code | Any production use by a company, public authority, municipality, utility or other organisation in its business, operations or public tasks |
| Evaluate, develop and test with it, including inside companies | Any use for which you or someone else is paid or gains a commercial advantage |
| Run it in production for personal, unpaid projects | Offering it, or a service built on it, to third parties (hosted, managed or embedded) |
| Use it for teaching and non-commissioned academic research | |

The full terms, including the definition of *Commercial Use*, are in [LICENSE](../../LICENSE). For a commercial license, contact Sensifai at <https://sensifai.com/en/contact>. A commercial license for the Community Edition is part of every Business Edition agreement.

Each version converts to the Apache License 2.0 four years after its release. For the current version that date is 2030-12-19.

Contributions are accepted under the terms in [CONTRIBUTING.md](../../CONTRIBUTING.md#license).

## Moving to Business

Contact Sensifai at **<https://sensifai.com/en/contact>** for a hosted plan or a self-hosted license. Tell us how many brokers, workspaces and users you plan to run, and whether you need hosting in the EU. Sensifai will help you move your existing connections and configuration.

## Why two editions?

The Community Edition is a complete, production-grade product for one team, and its core (broker adapters, security model and MCP tools) is developed in public. The Business Edition pays for continued development and adds the governance and scale features larger organizations need.
