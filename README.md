# Sensifai NGSI MCP – Community Edition

**English** | [Deutsch](README.de.md) | [Français](README.fr.md)

[![License: BSL 1.1](https://img.shields.io/badge/License-BSL_1.1-orange.svg)](LICENSE)
[![CI](https://github.com/Sensifai-BV/ngsi-mcp-community/actions/workflows/ci.yml/badge.svg)](https://github.com/Sensifai-BV/ngsi-mcp-community/actions/workflows/ci.yml)
![Python 3.13 | 3.14](https://img.shields.io/badge/python-3.13%20%7C%203.14-blue)
![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP%20%7C%20STDIO-purple)

Sensifai NGSI MCP is a source-available [Model Context Protocol](https://modelcontextprotocol.io) server that connects AI assistants to FIWARE context data. Claude, ChatGPT, Gemini, VS Code, Cursor and Ollama-based agents can use it to discover NGSI-LD and NGSI-v2 brokers, query entities and their history, inspect IoT Agents and devices, and walk digital-twin relationships. Every call goes through OAuth 2.1, role and tenant checks and an audit log. Writes are possible, but only after an administrator turns them on, and each write needs explicit confirmation and a human approval in the web console.

## Features

- **Brokers:** Orion-LD, Scorpio and Stellio (NGSI-LD), Orion (NGSI-v2) with QuantumLeap time series, and FIWARE IoT Agents. Each broker's capabilities are probed, never assumed.
- **36 MCP tools and 3 resources:** discovery, entity and geo queries, temporal queries and aggregations, subscriptions, live broker events, governed writes, IoT device diagnostics, relationship graphs and asset hierarchies, offline Smart Data Models, query planning, change preview and verification.
- **Governed writes:** read-only by default, with permission switches per installation and per broker. Viewers can never write, and every write needs a single-use human approval bound to the SHA-256 of the payload.
- **Security:** OAuth 2.1 resource server for `/mcp` (audience binding, JWKS, scopes `ngsi:read`/`ngsi:write`), OIDC console sign-in with PKCE, tenant isolation, SSRF protection with connect-time IP checks, secret references instead of stored credentials, and an offline JSON-LD context allowlist.
- **Web console** in English, German and French for connections, permissions, approvals, team, audit and settings.
- **Operations:** Docker, Docker Compose and Helm, PostgreSQL with Alembic migrations, Prometheus metrics, OpenTelemetry and structured JSON logs.
- **Architecture:** Python 3.13/3.14, FastAPI, the official MCP SDK and a hexagonal design (`domain`, `ports`, `application`, `adapters`).

## Quickstart

```bash
git clone https://github.com/Sensifai-BV/ngsi-mcp-community.git
cd ngsi-mcp-community
docker compose -f deploy/compose/docker-compose.yml up -d postgres
uv sync && uv run alembic upgrade head
(cd web && npm ci && npm run build)
# set the environment variables from docs/en/quickstart.md, then:
uv run contextbridge --transport http
```

Open <http://127.0.0.1:8000>, sign in through your OIDC provider, add a broker under **Connections**, and point your AI client at `http://127.0.0.1:8000/mcp`. A single developer without an identity provider can let Claude Desktop or an IDE run the server locally over STDIO (`contextbridge --transport stdio` with `MCP_AUTH_MODE=stdio_local`).

The **[Quickstart](docs/en/quickstart.md)** has the full walkthrough, including Docker Compose and Claude Desktop.

## Documentation

| | |
|---|---|
| [Overview and architecture](docs/en/index.md) | [Features](docs/en/features.md) |
| [Quickstart](docs/en/quickstart.md) | [MCP tools reference](docs/en/mcp-tools.md) |
| [Installation (Compose, Helm, OIDC)](docs/en/installation.md) | [Connecting AI clients](docs/en/connecting-ai-clients.md) |
| [Configuration](docs/en/configuration.md) | [Security](docs/en/security.md) |
| [Operations](docs/en/operations.md) | [Editions](docs/en/editions.md) |
| [FAQ and troubleshooting](docs/en/faq.md) | |

## Editions

- **Community Edition** (this repository): source-available under the Business Source License 1.1. Free for evaluation, development, testing and non-commercial use; **commercial use requires a license from Sensifai**. It is the complete read, temporal and governed-write bridge for one team: 1 organization, 1 workspace, 5 seats, 3 brokers and 1 IoT Agent, with unlimited MCP calls and a 30-day audit retention period.
- **Business Edition**: commercial, hosted by Sensifai or self-hosted under license. It adds four-eyes approvals (the approver must be a different person), federated queries across many brokers, IoT device actuation, ABAC attribute redaction, external OPA and ODRL policies, audit export, unlimited organizations, brokers and seats, and support from Sensifai.

See [Editions](docs/en/editions.md), or contact us at <https://sensifai.com/en/contact>.

## Contributing

Contributions are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers the development setup, coding standards and pull-request process. This project follows a [Code of Conduct](CODE_OF_CONDUCT.md).

## Security

Please do not report vulnerabilities in public issues. Email **info@sensifai.com** instead, as described in [SECURITY.md](SECURITY.md).

## License

Licensed under the [Business Source License 1.1](LICENSE) (BSL), a source-available license. You may copy, modify and redistribute the code, use it for evaluation, development and testing, and run it in production for non-commercial purposes. **Commercial use, including production use by companies, public authorities and municipalities and offering it as a hosted service, requires a commercial license from Sensifai:** <https://sensifai.com/en/contact>. Details are in [Editions › Licensing](docs/en/editions.md#licensing).

Each version converts to the Apache License 2.0 four years after its release (current version: 2030-12-19).
[![M8ven Score](https://m8ven.ai/badge/mcp/sensifai-bv-ngsi-mcp-community-yjumnt?v=7666104217b5133f2d05bf647fa8310a)](https://m8ven.ai/mcp/sensifai-bv-ngsi-mcp-community-yjumnt?s=readme)

