import { useState } from "react";

interface ArchNode {
  readonly id: string;
  readonly step: string;
  readonly title: string;
  readonly subtitle: string;
  readonly boundary: string;
  readonly details: string;
  readonly protocols: string;
}

const ARCH_NODES: readonly ArchNode[] = [
  {
    id: "firmware",
    step: "01",
    title: "Infrastructure & Devices",
    subtitle: "Sensors, PLC gateways, FIWARE IoT Agents",
    boundary: "External to Sensifai (telemetry ingestion & device registration)",
    details:
      "Industrial hardware and field gateways publish payloads via HTTP, UltraLight 2.0, LwM2M, or OPC UA into FIWARE IoT Agents. Sensifai never flashes device firmware or exposes southbound API keys.",
    protocols: "HTTP / MQTT / UltraLight / PDI-IoTA-JSON",
  },
  {
    id: "context",
    step: "02",
    title: "NGSI-LD Context Layer",
    subtitle: "Orion-LD, Scorpio, Stellio, Orion-v2 + QuantumLeap",
    boundary: "Operational twin state & temporal storage",
    details:
      "Context Brokers store normalized entities, spatial GeoProperties, LanguageProperties, relationships, and time-series archives validated against offline ETSI Smart Data Models.",
    protocols: "ETSI NGSI-LD 1.8 / NGSI-v2 / Timescale",
  },
  {
    id: "sensifai",
    step: "03",
    title: "Sensifai Control Plane",
    subtitle: "Orgs, Workspaces, Capability Probing, PG Governance",
    boundary: "Sovereign deployment perimeter (Docker / Kubernetes / Coolify)",
    details:
      "Multi-organization workspaces isolate tenants and probe each broker for concise/pick/geo/temporal/subscription quirks so downstream differences stay invisible to agents.",
    protocols: "FastAPI / PostgreSQL 17 / Logto OIDC PKCE",
  },
  {
    id: "mcp",
    step: "04",
    title: "MCP Protocol Bridge",
    subtitle: "Scoped Tools + 3 Subscribable Resources",
    boundary: "OAuth 2.1 RFC 8707 Resource Server (/mcp)",
    details:
      "Validates RS256/ES* JWTs via async JWKS, advertises RFC 9728 Protected Resource Metadata, bounds response byte payloads (256 KiB default), and never forwards caller tokens downstream.",
    protocols: "Streamable HTTP (/mcp) / Local STDIO",
  },
  {
    id: "ai",
    step: "05",
    title: "AI Applications",
    subtitle: "Ollama, ChatGPT, Claude, Google Gemini",
    boundary: "Client runtime / Model host",
    details:
      "Models discover typed JSON schemas and call read, temporal, or graph tools using their supported transport: remote HTTPS OAuth (Claude/ChatGPT/Gemini Web) or STDIO / Python MCP bridges (Ollama, Claude Desktop, Gemini CLI).",
    protocols: "Tool Calling / JSON-RPC over HTTP or STDIO",
  },
  {
    id: "governance",
    step: "06",
    title: "Governance & Policies",
    subtitle: "5 RBAC Roles, Scopes, Panel Permissions",
    boundary: "Default-deny mutation boundary",
    details:
      "Installation permissions default to read-only in PostgreSQL. Mutations verify ngsi:write scope, organization RBAC rank (viewer < operator < approver < admin < owner), and the installation and per-broker permission switches set in the console.",
    protocols: "Scope Check · RBAC Rank · Panel Switches",
  },
  {
    id: "approval",
    step: "07",
    title: "Human Approval",
    subtitle: "Single-use SHA-256 payload-bound sign-off",
    boundary: "Agent request vs human confirmation",
    details:
      "Governed writes (upsert_entity, patch_entity, delete_entity) pause with APPROVAL_REQUIRED and emit an immutable SHA-256 payload hash. An approver confirms that exact payload in the console before it executes; each approval is single-use.",
    protocols: "POST /api/v1/approvals/{id}/approve",
  },
  {
    id: "audit",
    step: "08",
    title: "Execution & Audit",
    subtitle: "Downstream dispatch, OTel traces, audit log",
    boundary: "Tamper-evident accountability & webhook push",
    details:
      "Once approved, Sensifai executes the operation using env/vault secret references, emits OpenTelemetry trace spans, wakes subscribed MCP sessions on webhook events, and keeps audit entries for 30 days in the Community edition.",
    protocols: "OpenTelemetry / Structlog / Audit Log",
  },
];

export function ArchitectureDiagram() {
  const [selectedId, setSelectedId] = useState<string>("sensifai");
  const selected = ARCH_NODES.find((n) => n.id === selectedId) ?? ARCH_NODES[2]!;

  return (
    <div className="space-y-4">
      <div className="overflow-x-auto rounded-2xl border border-border bg-card p-5">
        <div className="min-w-[680px]">
          <div className="grid grid-cols-4 gap-3">
            {ARCH_NODES.slice(0, 4).map((node, i) => {
              const active = node.id === selected.id;
              return (
                <button
                  key={node.id}
                  type="button"
                  onClick={() => setSelectedId(node.id)}
                  className={`group relative rounded-xl border p-3.5 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground ${
                    active
                      ? "border-brand bg-muted/80 text-foreground"
                      : "border-border bg-background/60 text-muted-foreground hover:border-foreground/40 hover:text-foreground"
                  }`}
                >
                  <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-wider">
                    <span className={active ? "font-semibold text-brand" : ""}>STAGE {node.step}</span>
                    {i < 3 && <span aria-hidden="true">-&gt;</span>}
                  </div>
                  <div className="mt-1.5 text-xs font-semibold text-foreground">{node.title}</div>
                  <div className="mt-1 text-[11px] leading-snug text-muted-foreground">{node.subtitle}</div>
                </button>
              );
            })}
          </div>

          <div className="my-2 flex justify-end pr-20 font-mono text-xs text-muted-foreground" aria-hidden="true">
            <span>|</span>
          </div>

          <div className="grid grid-cols-4 gap-3">
            {ARCH_NODES.slice(4).map((node, i) => {
              const active = node.id === selected.id;
              return (
                <button
                  key={node.id}
                  type="button"
                  onClick={() => setSelectedId(node.id)}
                  className={`group relative rounded-xl border p-3.5 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground ${
                    active
                      ? "border-brand bg-muted/80 text-foreground"
                      : "border-border bg-background/60 text-muted-foreground hover:border-foreground/40 hover:text-foreground"
                  }`}
                >
                  <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-wider">
                    <span className={active ? "font-semibold text-brand" : ""}>STAGE {node.step}</span>
                    {i < 3 && <span aria-hidden="true">-&gt;</span>}
                  </div>
                  <div className="mt-1.5 text-xs font-semibold text-foreground">{node.title}</div>
                  <div className="mt-1 text-[11px] leading-snug text-muted-foreground">{node.subtitle}</div>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Selected Stage Technical Specification */}
      <div className="rounded-xl border border-border bg-muted/40 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <span className="rounded-md border border-border bg-card px-2 py-0.5 font-mono text-[11px] font-semibold text-brand">
              STAGE {selected.step}
            </span>
            <h3 className="text-sm font-semibold text-foreground">{selected.title}</h3>
          </div>
          <span className="font-mono text-[11px] text-muted-foreground">{selected.protocols}</span>
        </div>
        <p className="mt-2.5 text-sm leading-relaxed text-muted-foreground">{selected.details}</p>
        <div className="mt-2.5 font-mono text-[11px] text-foreground">
          Trust Boundary: <span className="text-muted-foreground">{selected.boundary}</span>
        </div>
      </div>
    </div>
  );
}
