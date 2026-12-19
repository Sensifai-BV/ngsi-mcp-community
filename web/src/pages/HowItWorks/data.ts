export interface OperationalStep {
  readonly number: string;
  readonly id: string;
  readonly title: string;
  readonly summary: string;
  readonly technical: string;
  readonly whyItMatters: string;
  readonly nextStep: string;
}

export interface AiGuideSpec {
  readonly id: "ollama" | "chatgpt" | "claude" | "gemini";
  readonly name: string;
  readonly architectureBadge: string;
  readonly compatibility: string;
  readonly transport: string;
  readonly authModel: string;
  readonly prerequisites: readonly string[];
  readonly steps: readonly string[];
  readonly configLabel: string;
  readonly configCode: string;
  readonly examplePrompt: string;
  readonly expectedBehavior: string;
  readonly toolDiscoveryNote: string;
  readonly securityNote: string;
  readonly limitations: readonly string[];
  readonly troubleshooting: readonly string[];
}

export const OPERATIONAL_STEPS: readonly OperationalStep[] = [
  {
    number: "01",
    id: "step-infrastructure",
    title: "Device Registration & Infrastructure Layer",
    summary:
      "Hardware sensors and PLC gateways connect to FIWARE IoT Agents (JSON, UltraLight 2.0, LwM2M, or OPC UA), not directly to AI models.",
    technical:
      "Sensifai registers IoT Agent endpoints (/iot/about, /iot/services, /iot/devices) with strict SSRF validation and scrubs provisioning secrets such as apikey before returning normalized device metadata.",
    whyItMatters:
      "Separates OT/firmware management from semantic consumption and prevents IoT provisioning secrets from leaking into prompt context.",
    nextStep: "Stage 02 — Contextualize telemetry into NGSI-LD",
  },
  {
    number: "02",
    id: "step-context",
    title: "NGSI-LD Context Normalization & Smart Data Models",
    summary:
      "Southbound telemetry updates NGSI-LD or NGSI-v2 entities validated offline against bundled ETSI Smart Data Models.",
    technical:
      "Sensifai bundles PyLD 3.3.0 and Smart Data Model schemas locally so runtime entity validation and semantic compaction never perform unallowlisted external @context network fetches.",
    whyItMatters:
      "Eliminates SSRF vectors and protects air-gapped industrial deployments while ensuring clean typed attributes for LLM reasoning.",
    nextStep: "Stage 03 — Govern multiple brokers in Sensifai",
  },
  {
    number: "03",
    id: "step-sensifai",
    title: "Sensifai Organization, Workspaces & Broker Probing",
    summary:
      "Administrators group Orion-LD, Scorpio, Stellio, and legacy Orion NGSI-v2 + QuantumLeap behind isolated Organizations and Workspaces.",
    technical:
      "Each broker connection stores only env:// or bearer-env:// credential references. Clicking Test Connection probes vendor behavior for concise options, pick/omit, geo queries, temporal APIs, and subscriptions.",
    whyItMatters:
      "Prevents cross-broker protocol mismatches (e.g., Orion-v2 lat,lon vs NGSI-LD GeoJSON [lon,lat]) and isolates teams per organization.",
    nextStep: "Stage 04 — Connect AI clients over /mcp",
  },
  {
    number: "04",
    id: "step-mcp",
    title: "AI Agent Integration via Model Context Protocol",
    summary:
      "External AI apps discover scoped tools via Streamable HTTP (/mcp) or local STDIO according to their supported host architecture.",
    technical:
      "Inbound Bearer JWTs are validated per RFC 8707 audience (MCP_RESOURCE_AUDIENCE) and scopes (ngsi:read, sdm:read, ngsi:write) via async JWKS—never passed through to downstream brokers.",
    whyItMatters:
      "AI assistants use structured JSON schemas instead of guessing raw REST paths or holding downstream infrastructure credentials.",
    nextStep: "Stage 05 — Enforce RBAC & Human Approval",
  },
  {
    number: "05",
    id: "step-approval",
    title: "Governance, Permissions & Human Approval",
    summary:
      "Reads execute under tenant intersection and panel permissions; governed writes pause until a human approves them in the console.",
    technical:
      "When an agent calls upsert_entity, patch_entity or delete_entity with require_write_confirmation=true, Sensifai computes a SHA-256 digest over the target and payload and returns APPROVAL_REQUIRED with an approval_id. An approver confirms it under Access & Tenants; the approval is single-use and bound to that exact payload.",
    whyItMatters:
      "Combines autonomous AI investigation with deterministic human accountability over stateful infrastructure mutations.",
    nextStep: "Stage 06 — Authorized Execution & Audit Trail",
  },
  {
    number: "06",
    id: "step-audit",
    title: "Authorized Dispatch & Compliance Audit Trail",
    summary:
      "Approving the pending transaction executes the hashed payload downstream and writes a traceable audit record.",
    technical:
      "PostgreSQL persists the caller subject, approver subject, client_id, decision, latency, and OpenTelemetry trace context. The Community edition keeps 30 days of history, browsable in the console Audit Log.",
    whyItMatters:
      "Every automated recommendation and approved operation stays verifiable for security, operations, and European regulatory compliance reviews.",
    nextStep: "Configure your first AI integration below",
  },
];

export const AI_INTEGRATION_GUIDES: readonly AiGuideSpec[] = [
  {
    id: "ollama",
    name: "Ollama (Local Runtime + MCP Bridge)",
    architectureBadge: "Local LLM Runtime + Client Bridge",
    compatibility: "Ollama >= 0.6+ (tested live on 0.31.1) with tool-capable weights (e.g., qwen2.5, llama3.1).",
    transport: "Streamable HTTP (/mcp) or local STDIO spawned by an MCP host process.",
    authModel: "Bearer JWT supplied cleanly by the local MCP client bridge / CLI wrapper.",
    prerequisites: [
      "Ollama running locally (default http://127.0.0.1:11434) with a tool-calling model pulled (ollama pull qwen2.5:0.5b or llama3.2).",
      "An MCP client host or Python bridge (e.g., mcphost, ollmcp, or Python mcp SDK) — Ollama itself is a model runtime, not a native MCP client.",
      "Recommended num_ctx >= 32000 for multi-tool schemas.",
    ],
    steps: [
      "Start Sensifai NGSI MCP locally or point your bridge to your deployment's /mcp endpoint.",
      "List/fetch the MCP tool JSON schemas via MCP ClientSession.initialize() & list_tools().",
      "Pass selected OpenAI-compatible function schemas into Ollama POST /api/chat (tools parameter).",
      "Execute returned function tool calls through MCP call_tool(...) with scoped OAuth Bearer token and feed results back to Ollama.",
    ],
    configLabel: "python-ollama-mcp-bridge.py (tested live with qwen2.5:0.5b)",
    configCode: `from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
import httpx

headers = {"Authorization": f"Bearer {ACCESS_TOKEN}"}
async with httpx.AsyncClient(headers=headers) as hc:
    async with streamable_http_client("http://127.0.0.1:8000/mcp", http_client=hc) as (r, w):
        async with ClientSession(r, w) as mcp:
            await mcp.initialize()
            tools = await mcp.list_tools()  # -> Sensifai NGSI MCP tools
            res = await mcp.call_tool("list_brokers", {})`,
    examplePrompt: "List configured FIWARE context brokers, read Substation status from Orion-LD, and propose a patch to its cooling setpoint attribute.",
    expectedBehavior:
      "Ollama calls list_brokers & query_entities cleanly (`ALLOW`), then patch_entity returns APPROVAL_REQUIRED with a SHA-256 digest and approval_id for a human to approve.",
    toolDiscoveryNote: "ClientSession.list_tools() retrieves live schemas; filter down to domain-relevant tools if using compact 0.5B–3B local weights.",
    securityNote: "Bearer token stays strictly between your local bridge and Sensifai /mcp; downstream FIWARE brokers only accept credentials resolved server-side from env://.",
    limitations: [
      "Ollama does NOT include built-in MCP client transport natively; you must pair it with an MCP bridge such as mcphost, ollmcp, or custom MCP SDK code.",
      "Small local models (<3B parameters) occasionally hallucinate argument keys unless JSON schema descriptions are concise.",
    ],
    troubleshooting: [
      "Empty tool_calls in Ollama response: verify the selected model template supports {{#if .Tools}} and increase context length (num_ctx).",
      "Loopback proxy errors on localhost: ensure NO_PROXY=127.0.0.1,localhost is exported when calling local Ollama or local brokers.",
    ],
  },
  {
    id: "chatgpt",
    name: "ChatGPT (Web Plugins / Custom MCP Server)",
    architectureBadge: "Remote Cloud Connector",
    compatibility: "ChatGPT Web Plugins (Business / Enterprise / Edu, or workspace-enabled Plugins UI with Add custom MCP server).",
    transport: "Remote Streamable HTTP or SSE over HTTPS (or OpenAI Secure MCP Tunnel for firewalled servers).",
    authModel: "OAuth 2.1 (with OAuth Client ID via Advanced OAuth settings / CIMD / DCR), or Tunnel/No Auth for read-only public testing.",
    prerequisites: [
      "A publicly reachable HTTPS endpoint (e.g., https://ngsi-mcp.sensifai.com/mcp) returning valid RFC 9728 /.well-known/oauth-protected-resource/mcp.",
      "HTTPS reverse proxy preserving Host, Origin, Mcp-Session-Id headers and disabling SSE response buffering.",
      "Registered OAuth Client ID / secret on your IdP (e.g., Logto) if your tenant does not enable public Dynamic Client Registration.",
    ],
    steps: [
      "Open https://chatgpt.com/plugins -> click Add -> Add custom MCP server.",
      "Enter Name ('Sensifai NGSI MCP'), Server URL ('https://<your-host>/mcp'), and choose Authentication = OAuth.",
      "Open 'Advanced OAuth settings' to confirm discovered authorization server metadata and enter your registered OAuth Client ID & default scopes (e.g., ngsi:read).",
      "Acknowledge the custom MCP server risk notice and click 'Create as a plugin', then authorize via your IdP sign-in.",
    ],
    configLabel: "Verified RFC 9728 Metadata Response (ngsi-mcp.sensifai.com)",
    configCode: `GET /.well-known/oauth-protected-resource/mcp -> 200 OK
{
  "resource": "https://ngsi-mcp.sensifai.com/mcp",
  "authorization_servers": ["https://auth.sensifai.com/oidc"],
  "scopes_supported": ["ngsi:read"],
  "bearer_methods_supported": ["header"]
}`,
    examplePrompt: "List registered FIWARE context brokers in my workspace and check if Orion-LD supports temporal aggregation.",
    expectedBehavior: "ChatGPT invokes list_brokers and get_broker_capabilities, returning live normalized broker capabilities.",
    toolDiscoveryNote: "ChatGPT discovers tool names and input schemas immediately upon completing OAuth plugin creation.",
    securityNote: "Do not expose unauthenticated write tools on public URLs; keep allow_entity_writes=false until scoped per-user OAuth RBAC roles are verified.",
    limitations: [
      "Custom MCP plugin creation and third-party directory apps vary by OpenAI plan (some connectors show 'Not available on your plan' on Free accounts; full OAuth creation requires an OAuth client ID in Advanced OAuth settings if DCR is disabled).",
      "Cloud connectors cannot directly reach private 127.0.0.1 or RFC1918 networks unless routed through an OpenAI MCP Tunnel or public ingress.",
    ],
    troubleshooting: [
      "'Enter an OAuth client ID in Advanced OAuth settings': Logto requires a registered OAuth client ID when public DCR isn't enabled for ChatGPT's redirect URI.",
      "HTTP 421 Misdirected Request: verify the ingress Host matches MCP_ALLOWED_HOSTS.",
    ],
  },
  {
    id: "claude",
    name: "Claude (Web Custom Connector vs Claude Desktop)",
    architectureBadge: "Cloud Connector & Local STDIO Host",
    compatibility: "claude.ai Web / Mobile Remote Custom Connectors vs macOS/Windows/Linux Claude Desktop & Claude Code CLI.",
    transport: "Remote Connectors: public HTTPS Streamable HTTP/SSE. Claude Desktop: local STDIO (--transport stdio) or HTTP.",
    authModel: "Web: OAuth Auto-Detected via RFC 9728 (+ manual Client ID if DCR unsupported). Desktop: local scoped JWT / env vars.",
    prerequisites: [
      "For Web (claude.ai/plugins/yours): HTTPS /mcp URL + registered OAuth Client ID (when the IdP doesn't allow open Dynamic Client Registration).",
      "For Claude Desktop / Private VPC infrastructure: local Python/uv runtime using claude_desktop_config.json without exposing internal brokers publicly.",
    ],
    steps: [
      "Web Custom Connector: open Plugins -> Connectors -> Add -> Add custom connector, paste Server URL (Claude auto-detects Sign-in method: OAuth).",
      "Expand OAuth client -> select 'Your own OAuth client' and enter your registered OAuth Client ID (+ Client secret if confidential).",
      "Claude Desktop Local: add the JSON block below to claude_desktop_config.json with --transport stdio for zero-public-ingress environments.",
    ],
    configLabel: "claude_desktop_config.json (Local Private Infrastructure via STDIO)",
    configCode: `{
  "mcpServers": {
    "sensifai-ngsi-mcp": {
      "command": "/path/to/contextbridge-mcp/.venv/bin/python",
      "args": ["-m", "contextbridge", "--transport", "stdio"],
      "env": {
        "DATABASE_URL": "postgresql+asyncpg://user:pass@127.0.0.1:5432/contextbridge",
        "ALLOW_LOCAL_HTTP_BROKERS": "true"
      }
    }
  }
}`,
    examplePrompt: "Inspect the capability matrix of orion-ld-nordic and summarize any Smart Data Model validation gaps.",
    expectedBehavior: "Claude invokes get_broker_capabilities and validate_sdm_entity, keeping raw broker secrets invisible.",
    toolDiscoveryNote: "Claude Web shows 'OAuth Detected' right inside the Add custom connector modal before completing the connector registration.",
    securityNote: "When adding third-party HTTPS connectors to Team/Enterprise Claude workspaces, configure least-privilege ngsi:read scopes and keep destructive deletes off.",
    limitations: [
      "Live test on claude.ai confirmed Logto OIDC does not allow automatic Dynamic Client Registration ('Automatic client registration isn't supported by Sensifai NGSI MCP, so it needs an OAuth client ID').",
      "Remote claude.ai connectors require public internet reachability; use Claude Desktop STDIO for air-gapped or private RFC1918 networks.",
    ],
    troubleshooting: [
      "Automatic client registration error toast in Claude Web: remove the connector and re-add using 'Your own OAuth client' with a pre-registered Logto Client ID & Claude callback URL.",
      "SSE disconnects on idle: set reverse proxy read_timeout >= 300s and proxy_buffering off.",
    ],
  },
  {
    id: "gemini",
    name: "Google Gemini (Custom Connectors & Gemini CLI)",
    architectureBadge: "Web Custom App & Terminal Agent CLI",
    compatibility: "gemini.google.com/customize/connectors (+ Custom), Gemini Enterprise Agent Gateway, and @google/gemini-cli.",
    transport: "Gemini Web / Enterprise: Streamable HTTP over HTTPS only (legacy SSE unsupported). Gemini CLI: stdio, SSE, or Streamable HTTP.",
    authModel: "Web / Enterprise: Optional OAuth 2.0 Client ID + Client Secret + explicit user consent checkbox. CLI: settings.json env / headers.",
    prerequisites: [
      "Public HTTPS endpoint with trusted CA TLS certificate speaking Streamable HTTP (/mcp).",
      "For Gemini CLI: install @google/gemini-cli and declare mcpServers in ~/.gemini/settings.json.",
    ],
    steps: [
      "Gemini Web: navigate to gemini.google.com/customize/connectors and click '+ Custom'.",
      "Enter https://<your-host>/mcp, expand 'Additional settings' to enter OAuth Client ID and Client secret, then click Next.",
      "Review the tool-execution & data-sharing disclosure, check 'I understand...', and click Connect.",
      "Gemini CLI alternative: save settings.json and run '/mcp list' or '/mcp reload' inside your terminal session.",
    ],
    configLabel: "~/.gemini/settings.json (Gemini CLI MCP Config)",
    configCode: `{
  "mcpServers": {
    "sensifai-ngsi-mcp": {
      "httpUrl": "https://ngsi-mcp.sensifai.com/mcp",
      "headers": {
        "Authorization": "Bearer \${SENSIFAI_MCP_TOKEN}"
      }
    }
  }
}`,
    examplePrompt: "Traverse the relationship graph starting from urn:ngsi-ld:Substation:Nordic-01 across two hops.",
    expectedBehavior: "Gemini calls traverse_relationship_graph after explicit user consent and returns structured linked twin entities.",
    toolDiscoveryNote: "Gemini CLI refreshes live tool schemas cleanly via '/mcp reload' and validates status with '/mcp list'.",
    securityNote: "Gemini displays an explicit per-connector warning noting external MCP tool calls send scoped prompt parameters to your server—keep write and delete permissions off unless you need them.",
    limitations: [
      "Gemini Enterprise / Web Custom Connectors require Streamable HTTP (legacy HTTP+SSE endpoints are rejected).",
      "Requires public HTTPS reachable from Google infrastructure unless proxied via Gemini Enterprise Agent Gateway.",
    ],
    troubleshooting: [
      "Next button stays disabled: verify URL starts with https:// and matches no whitespace.",
      "Connection fails after Next: confirm /.well-known/oauth-protected-resource/mcp returns 200 OK over TLS.",
    ],
  },
];

export const TOOL_GROUPS: ReadonlyArray<{
  readonly category: string;
  readonly scope: string;
  readonly gate: string;
  readonly tools: readonly string[];
}> = [
  {
    category: "Broker Discovery & Schema Read",
    scope: "ngsi:read",
    gate: "allow_reads (ON by default)",
    tools: [
      "list_brokers",
      "get_broker_capabilities",
      "list_entity_types",
      "get_entity_type_info",
      "list_entity_attributes",
      "get_entity",
      "query_entities",
    ],
  },
  {
    category: "Temporal, Subscriptions & Push",
    scope: "ngsi:read",
    gate: "allow_temporal_reads / allow_subscription_reads / allow_webhook_push",
    tools: [
      "query_temporal_entities",
      "list_subscriptions",
      "get_subscription",
      "get_recent_broker_events",
    ],
  },
  {
    category: "IoT Agent & Device Mappings",
    scope: "ngsi:read",
    gate: "allow_reads + SSRF guard (secrets redacted)",
    tools: [
      "list_iot_agents",
      "get_iot_agent",
      "get_iot_agent_health",
      "get_iot_agent_capabilities",
      "list_registered_devices",
      "get_device_details",
      "get_device_registration",
      "get_device_entity_mapping",
      "list_device_attributes",
      "diagnose_device",
      "list_device_mappings",
    ],
  },
  {
    category: "Query Planning, Semantic Graph & SDM",
    scope: "ngsi:read / sdm:read",
    gate: "allow_reads + offline PyLD 3.3.0",
    tools: [
      "plan_query",
      "get_query_cache_stats",
      "traverse_relationship_graph",
      "get_asset_hierarchy",
      "validate_sdm_entity",
      "assist_semantic_query",
      "normalize_entity_provenance",
    ],
  },
  {
    category: "Change Preview & Governed Writes",
    scope: "ngsi:write",
    gate: "allow_entity_writes / allow_entity_deletes / allow_subscription_writes + human approval",
    tools: [
      "preview_change_plan",
      "verify_change_outcome",
      "upsert_entity",
      "patch_entity",
      "delete_entity",
      "create_subscription",
      "delete_subscription",
    ],
  },
];

export const VERIFIED_ENV_VARS: ReadonlyArray<{
  readonly key: string;
  readonly example: string;
  readonly purpose: string;
}> = [
  { key: "PUBLIC_APP_URL", example: "https://ngsi-mcp.sensifai.com", purpose: "Public URL of web governance console & OIDC callbacks" },
  { key: "MCP_PUBLIC_URL", example: "https://ngsi-mcp.sensifai.com/mcp", purpose: "Advertised RFC 9728 Streamable HTTP endpoint" },
  { key: "MCP_ALLOWED_HOSTS", example: "ngsi-mcp.sensifai.com,127.0.0.1:8000", purpose: "Host-header allowlist guarding against DNS rebinding" },
  { key: "MCP_AUTH_MODE", example: "oauth2", purpose: "Enforces OAuth 2.1 Bearer JWT verification on /mcp" },
  { key: "MCP_RESOURCE_AUDIENCE", example: "https://ngsi-mcp.sensifai.com/mcp", purpose: "Expected RFC 8707 aud claim inside inbound JWTs" },
  { key: "MCP_JWKS_URL", example: "https://auth.sensifai.com/oidc/jwks", purpose: "Async HTTPX JWKS endpoint for token signature verification" },
  { key: "LOGTO_ENDPOINT", example: "https://auth.sensifai.com", purpose: "Logto OIDC authorization server for dashboard PKCE S256 login" },
  { key: "ALLOW_LOCAL_HTTP_BROKERS", example: "false", purpose: "SSRF control: blocks RFC1918/loopback targets unless true in dev" },
  { key: "DATABASE_URL", example: "postgresql+asyncpg://.../contextbridge", purpose: "Durable sessions, permissions, outbox, and audit events" },
];

export const FAQ_ITEMS: readonly { readonly q: string; readonly a: string }[] = [
  {
    q: "Why does Claude or ChatGPT ask for an OAuth Client ID instead of auto-registering?",
    a: "RFC 9728 metadata points clients to https://auth.sensifai.com/oidc. When Dynamic Client Registration (DCR) is disabled for security on Logto, both Claude and ChatGPT explicitly request a pre-registered OAuth Client ID and Client Secret in their custom connector settings.",
  },
  {
    q: "Why does Sensifai return APPROVAL_REQUIRED instead of executing a write?",
    a: "All mutations stay off by default in PostgreSQL. When governed writes are enabled with require_write_confirmation=true, every upsert, patch or delete pauses as a single-use, payload-bound SHA-256 approval that a human confirms in the console before it runs.",
  },
  {
    q: "Does Sensifai modify or flash firmware inside physical IoT devices?",
    a: "No. Firmware flashing and southbound device telemetry belong to your device gateways and FIWARE IoT Agents (e.g., iotagent-json, ul, lwm2m). Sensifai reads northbound /iot/* device inventory, redacts apikeys, and bridges structured NGSI context safely to AI agents.",
  },
  {
    q: "Why did my query fail with Tenant default does not exist or HTTP 421 Misdirected Request?",
    a: "Stellio reserves un-headered root entities separately from explicit NGSILD-Tenant headers, while Orion-LD/Scorpio resolve tenant headers explicitly—check allowed_tenants on your broker profile. HTTP 421 occurs when the incoming Host header is missing from MCP_ALLOWED_HOSTS.",
  },
];
