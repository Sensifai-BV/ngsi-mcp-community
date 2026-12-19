# Security Policy (`Sensifai-BV/ngsi-mcp-community`)

## Reporting a Vulnerability
Do **NOT** open public GitHub issues for suspected security vulnerabilities.
Report privately to **info@sensifai.com** with:
- Affected version / commit SHA
- Reproduction steps or proof-of-concept
- Potential impact on installation isolation, tenant boundaries, OAuth2/OIDC validation, or write approvals

## Security Architecture Highlights
- Read-only safe defaults (`allow_entity_writes=false`, `allow_entity_deletes=false`, `allow_subscription_writes=false`).
- Single-use SHA-256 payload-hashed human write approvals persisted in PostgreSQL (`write_approval_requests`).
- OAuth 2.1 Resource Server JWT verification (`iss`, RFC 8707 `aud`, `exp`, `scope`) with strict non-passthrough of caller tokens to downstream brokers.
- Fail-closed SSRF guard (`assert_safe_public_url`) plus connect-time IP checks (`safe_transport`) against DNS rebinding.

## Supported Versions
Security fixes are made on the latest release of the `main` branch.
