"""Phase 4 Governance tests: ABAC, Live OPA, ODRL, Keycloak/Keyrock, Change Mgmt & Actuation."""

from __future__ import annotations

import os

from mcp.server.auth.provider import AccessToken

from contextbridge.adapters.inbound.mcp.auth import principal_from_access_token

LIVE_ENABLED = os.getenv("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION", "0") == "1"
OPA_URL = os.getenv("CONTEXTBRIDGE_TEST_OPA_URL", "http://127.0.0.1:18181")


def test_keycloak_and_keyrock_claim_extraction() -> None:
    kc_tok = AccessToken(
        token="kc",
        client_id="mcp-client",
        scopes=["ngsi:read"],
        subject="kc-user-1",
        claims={
            "iss": "https://keycloak.customer.eu/realms/fiware",
            "sub": "kc-user-1",
            "azp": "mcp-client",
            "organization": "sensifai-ghent",
            "realm_access": {"roles": ["twin-reader", "maintenance"]},
            "resource_access": {"mcp-client": {"roles": ["site-admin"]}},
            "tenants": ["ghent", "antwerp"],
        },
    )
    kc_principal = principal_from_access_token(kc_tok)
    assert kc_principal is not None
    assert {"twin-reader", "maintenance", "site-admin"} <= kc_principal.roles
    assert kc_principal.organization == "sensifai-ghent"
    assert kc_principal.allowed_tenants == ("ghent", "antwerp")

    kr_tok = AccessToken(
        token="kr",
        client_id="keyrock-app",
        scopes=["ngsi:read"],
        subject="kr-user-1",
        claims={
            "iss": "https://keyrock.legacy.eu",
            "roles": [{"name": "Provider"}, {"name": "Analyst"}],
            "organizations": [{"name": "LegacyPlant"}],
        },
    )
    kr_principal = principal_from_access_token(kr_tok)
    assert kr_principal is not None
    assert kr_principal.roles == frozenset({"Provider", "Analyst"})
    assert kr_principal.organization == "LegacyPlant"
