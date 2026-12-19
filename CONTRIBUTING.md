# Contributing to Sensifai NGSI MCP

Thank you for helping improve the Community Edition of Sensifai NGSI MCP. This guide explains how to set up a development environment, the standards we expect and how pull requests are reviewed.

By participating, you agree to follow our [Code of Conduct](CODE_OF_CONDUCT.md). **Do not report security vulnerabilities in public issues.** Follow [SECURITY.md](SECURITY.md) instead.

## Ways to contribute

- Report bugs and propose features through GitHub issues. Include the version or commit, the broker vendor and version, the steps to reproduce and the relevant log lines (redacted).
- Improve the documentation in `docs/en`, `docs/de` and `docs/fr`. Keep the three languages in sync, or open an issue so someone else can update the other languages.
- Fix bugs, add tests or improve broker compatibility.

For larger changes (a new tool, a new broker adapter, schema changes), please open an issue first to agree on the approach.

## Development setup

Requirements: Python 3.13 or 3.14, [uv](https://docs.astral.sh/uv/), Node.js 22+ and npm, and Docker (for PostgreSQL and the optional local brokers).

### Backend

```bash
uv sync --group dev                 # install runtime and development dependencies

uv run ruff check src tests scripts          # lint
uv run ruff format --check src tests scripts # formatting (run without --check to fix)
uv run mypy src                              # strict type checking
uv run pytest                                # unit, contract, security and conformance tests
```

Integration tests in `tests/integration` run against PostgreSQL and real FIWARE brokers. They are skipped unless you opt in:

```bash
docker compose -f deploy/compose/docker-compose.yml up -d postgres
docker compose -f scripts/preflight/compose.brokers.yml up -d
uv run alembic upgrade head
CONTEXTBRIDGE_RUN_LIVE_INTEGRATION=1 uv run pytest tests/integration
```

To run the server locally, see the [Quickstart](docs/en/quickstart.md).

### Web console

```bash
cd web
npm ci
npm run check:i18n   # every translation key exists in all locale files
npm run typecheck    # TypeScript, strict mode
npm run build        # production build into web/dist
npm run dev          # Vite dev server
```

End-to-end tests use Playwright (Chrome) against a server on `http://127.0.0.1:18000` (override with `E2E_BASE_URL`). `scripts/run_e2e_server.py` starts a suitable server with a stub OIDC provider:

```bash
(cd web && npm run build)
uv run python scripts/run_e2e_server.py &   # serves web/dist on 127.0.0.1:18000
cd web && npm run test:e2e
```

### Database migrations

Schema changes need an Alembic migration in `migrations/versions/`. Use the next sequential prefix, for example `0009_short_description.py`. Migrations must upgrade an existing database without data loss. Test them with `uv run alembic upgrade head` against a database created by the previous version.

## Coding standards

**Architecture.** The code follows a hexagonal layout under `src/contextbridge/`:

- `domain/` holds pure rules and data types. No I/O, no framework imports.
- `ports/` holds the interfaces the application depends on.
- `application/` (`ContextBridgeService`) orchestrates use cases and enforces authorization, tenant isolation and audit.
- `adapters/` contains inbound adapters (MCP, HTTP) and outbound adapters (brokers, IoT Agents, PostgreSQL, OIDC, secrets, Smart Data Models).
- `infrastructure/` contains configuration, logging and telemetry.

Keep business rules out of adapters, and keep adapters out of the domain.

**Python.**

- Type everything. `mypy --strict` must pass.
- Ruff with line length 100 and the rule sets configured in `pyproject.toml` (including `S` for security and `ASYNC`).
- Use async I/O end to end. Do not block the event loop.
- Raise `DomainError` with a specific `ErrorCode` for expected failures. Never leak secrets or raw upstream payloads in error messages.

**Security rules for every change:**

- Fail closed. New operations must go through the existing permission, scope, role, tenant and audit paths in `ContextBridgeService`.
- Every new write path must respect the installation and broker switches and the approval flow.
- Outbound HTTP must use the SSRF-guarded transport and `assert_safe_public_url`.
- Never store or log credentials. Use secret references.
- Bound every response (pagination, size limits).

**MCP tools.** Give each tool a precise `name` and `description`, bounded and validated parameters (`Annotated[..., Field(...)]`), and the right annotations (`READ_ONLY_ANNOTATIONS`, `WRITE_ANNOTATIONS` or `DESTRUCTIVE_WRITE_ANNOTATIONS`). Register it in `TOOL_POLICY_CATALOG`, and update `docs/*/mcp-tools.md`.

**Web console.** Use TypeScript in strict mode and React function components. All user-facing text goes through i18n, with keys in `web/src/i18n/locales/en.json`, `de.json` and `fr.json`. `npm run check:i18n` must pass. Keep the console accessible (the end-to-end tests include axe-core checks).

**Tests.** Every bug fix comes with a regression test, and every feature with unit tests. Security-relevant behaviour belongs in `tests/security`.

**Documentation.** If you change behaviour, configuration or tools, update the documentation in all three languages, or say in the pull request which translations are still missing.

## Pull request process

1. Fork the repository and create a branch from `main` (for example `fix/temporal-paging` or `feat/stellio-attrs`).
2. Keep pull requests focused. Write clear commit messages in the imperative mood ("Add …", "Fix …").
3. Run the checks locally: ruff (lint and format), mypy and pytest. If you touched `web/`, also run `npm run check:i18n`, `npm run typecheck` and `npm run build`.
4. Open the pull request against `main`. Describe what changed and why, how you tested it, and any impact on configuration, migrations or security.
5. CI must pass. It runs lint, formatting, mypy and pytest for the backend, `npm audit`, the i18n check, typecheck and build for the web console, and Helm and Compose validation.
6. A maintainer reviews the change. Please respond to review comments. A maintainer merges the pull request once it is approved.

### Developer Certificate of Origin (optional)

You may sign off your commits to certify the [Developer Certificate of Origin](https://developercertificate.org/):

```bash
git commit -s -m "Fix tenant resolution for empty headers"
```

Sign-off is welcome but not required.

## License

This project is licensed under the [Business Source License 1.1](LICENSE), and Sensifai B.V. also licenses it commercially. So that Sensifai can continue to do both, by submitting a contribution you confirm that you have the right to submit it, and you grant Sensifai B.V. a perpetual, worldwide, non-exclusive, royalty-free, irrevocable license to use, reproduce, modify, sublicense and distribute your contribution under the Business Source License 1.1, its Change License and any other license terms, including commercial terms. You keep the copyright in your contribution. Sensifai may ask you to sign a Contributor License Agreement before your first pull request is merged.
