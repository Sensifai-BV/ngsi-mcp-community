#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

echo "=== [1] Python 3.14 & 3.13 Compatibility ==="
.venv/bin/python -c '
import sys, mcp, fastapi, pydantic, pydantic_settings, pyld, httpx, sqlalchemy, asyncpg, jwt, structlog, opentelemetry.sdk
print("py314:", sys.version.split()[0], "mcp:", mcp.__file__)
'
uv run --python 3.13 --isolated --no-project --with-requirements <(uv export --no-dev --no-hashes) python -c '
import sys, mcp, fastapi, pydantic, pydantic_settings, pyld, httpx, sqlalchemy, asyncpg, jwt, structlog, opentelemetry.sdk
print("py313:", sys.version.split()[0], "OK")
'

echo "=== [2] uv Lockfile & httpx vs httpx2 ==="
uv lock --check
uv tree --depth 2 | grep -E "mcp|httpx|pyld|sqlalchemy|asyncpg|fastapi"

echo "=== [3] Vulnerability & License / CycloneDX SBOM ==="
.venv/bin/pip-audit
mkdir -p docs/verification/artifacts
.venv/bin/cyclonedx-py environment .venv --of JSON -o docs/verification/artifacts/sbom-cyclonedx.json
echo "SBOM generated at docs/verification/artifacts/sbom-cyclonedx.json"
.venv/bin/python -c '
import importlib.metadata as md
lgpl = []
for dist in sorted(md.distributions(), key=lambda d: d.metadata["Name"].lower()):
    name = dist.metadata["Name"]
    ver = dist.version
    lic = (dist.metadata.get("License-Expression") or dist.metadata.get("License") or "UNKNOWN").replace("\n", " ")[:60]
    if "gpl" in lic.lower():
        lgpl.append((name, ver, lic))
print("Copyleft/weak-copyleft or GPL-family packages:", lgpl)
'
