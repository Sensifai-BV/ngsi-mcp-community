import { useState } from "react";
import { Link } from "react-router-dom";

import type { AuthMeResponse } from "../../api/client";
import { LocaleSwitcher } from "../../components/BrokerComponents";
import { BrandMark, BUTTON_PRIMARY, BUTTON_SECONDARY } from "../../components/ui/Surface";
import { COMMUNITY_REPO_URL, SENSIFAI_CONTACT_URL } from "../../lib/links";
import { ThemeToggle } from "../../theme/ThemeProvider";
import { ArchitectureDiagram } from "./ArchitectureDiagram";
import { CodeBlock } from "./CodeBlock";
import {
  AI_INTEGRATION_GUIDES,
  FAQ_ITEMS,
  OPERATIONAL_STEPS,
  TOOL_GROUPS,
  VERIFIED_ENV_VARS,
} from "./data";

const TOC_ITEMS = [
  { id: "overview", label: "1. Overview & Architecture" },
  { id: "workflow", label: "2. Step-by-Step Workflow" },
  { id: "firmware", label: "3. Firmware & IoT Layer" },
  { id: "platform", label: "4. Sensifai Control Plane" },
  { id: "integrations", label: "5. AI Integrations" },
  { id: "governance", label: "6. Security & Governance" },
  { id: "developer", label: "7. Developer Reference" },
  { id: "faq", label: "8. FAQ & Troubleshooting" },
] as const;

const CONSOLE_AREAS = [
  {
    name: "Connections",
    body: "Register Orion-LD, Scorpio, Stellio and Orion NGSI-v2 brokers with env:// secret references, then probe their real capabilities.",
  },
  {
    name: "MCP Tools",
    body: "Inspect every tool, its access mode, required OAuth scope and whether the panel currently enables it.",
  },
  {
    name: "Access & Tenants",
    body: "Toggle read, temporal, push and write permissions at runtime and approve or reject pending governed writes.",
  },
  {
    name: "Audit Log",
    body: "Review who called which tool against which broker and tenant, with the decision and latency of each call.",
  },
] as const;

export function HowItWorksPage({
  auth,
  onLocaleSync,
  embedded = false,
}: {
  readonly auth: AuthMeResponse;
  readonly onLocaleSync: (locale: string) => Promise<void>;
  readonly embedded?: boolean;
}) {
  const [selectedAi, setSelectedAi] = useState<"ollama" | "chatgpt" | "claude" | "gemini">("ollama");
  const activeGuide = AI_INTEGRATION_GUIDES.find((g) => g.id === selectedAi) ?? AI_INTEGRATION_GUIDES[0]!;
  const toolCount = TOOL_GROUPS.reduce((n, grp) => n + grp.tools.length, 0);

  const content = (
    <div className={embedded ? "mx-auto max-w-5xl" : "mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:py-14"}>
      <div className="grid gap-10 lg:grid-cols-12">
        {/* Sticky Technical Table of Contents */}
        <aside className="hidden lg:col-span-3 lg:block">
          <nav aria-label="Documentation Sections" className="sticky top-24 space-y-1 border-l border-border pl-4">
            <div className="pb-2 font-mono text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">
              Documentation
            </div>
            {TOC_ITEMS.map((item) => (
              <a
                key={item.id}
                href={`#${item.id}`}
                className="block rounded-md py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
              >
                {item.label}
              </a>
            ))}
          </nav>
        </aside>

        {/* Main Editorial Documentation Column */}
        <article className="min-w-0 space-y-16 lg:col-span-9">
          {/* Header */}
          <header className="space-y-4 border-b border-border pb-8">
            <p className="font-mono text-xs font-medium uppercase tracking-widest text-brand">
              Architecture &amp; Integration Guide
            </p>
            <h1 className="text-3xl font-semibold tracking-tight text-foreground sm:text-4xl">
              How Sensifai NGSI MCP Works
            </h1>
            <p className="max-w-3xl text-base leading-relaxed text-muted-foreground">
              An architectural guide explaining how industrial device telemetry moves from FIWARE IoT Agents
              through Context Brokers and Sensifai’s OAuth 2.1 governance layer to Ollama, ChatGPT, Claude,
              and Gemini—while preserving organization isolation and human sign-off.
            </p>
          </header>

          {/* SECTION 1 — OVERVIEW */}
          <section id="overview" className="scroll-mt-24 space-y-5">
            <h2 className="text-2xl font-semibold tracking-tight text-foreground">
              1. Overview &amp; Trust Architecture
            </h2>
            <p className="text-sm leading-relaxed text-muted-foreground sm:text-base">
              Sensifai NGSI MCP acts as a protocol, semantic, and governance bridge between AI agents
              and FIWARE operational infrastructure (Orion-LD, Scorpio, Stellio, Orion NGSI-v2 + QuantumLeap,
              and IoT Agents). Click any stage below to inspect exact protocol boundaries and trust invariants.
            </p>
            <ArchitectureDiagram />
          </section>

          {/* SECTION 2 — HOW IT WORKS STEP-BY-STEP */}
          <section id="workflow" className="scroll-mt-24 space-y-8 border-t border-border pt-12">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight text-foreground">
                2. Operational Flow Step by Step
              </h2>
              <p className="mt-2 text-sm text-muted-foreground">
                How a request travels from device telemetry, through governance, to an approved and audited write.
              </p>
            </div>

            <div className="space-y-10">
              {OPERATIONAL_STEPS.map((st) => (
                <div key={st.id} id={st.id} className="space-y-4 border-b border-border pb-8 last:border-none">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-3">
                      <span className="font-mono text-xs font-semibold text-brand">{st.number}</span>
                      <h3 className="text-lg font-semibold text-foreground">{st.title}</h3>
                    </div>
                    <span className="font-mono text-[11px] text-muted-foreground">{st.nextStep}</span>
                  </div>
                  <p className="text-sm leading-relaxed text-foreground">{st.summary}</p>
                  <div className="grid gap-4 text-xs leading-relaxed text-muted-foreground sm:grid-cols-2">
                    <div className="rounded-lg border border-border bg-card p-3.5">
                      <span className="font-semibold text-foreground">Technical mechanics: </span>
                      {st.technical}
                    </div>
                    <div className="rounded-lg border border-border bg-card p-3.5">
                      <span className="font-semibold text-foreground">Why it matters: </span>
                      {st.whyItMatters}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* SECTION 3 — FIRMWARE & INFRASTRUCTURE */}
          <section id="firmware" className="scroll-mt-24 space-y-5 border-t border-border pt-12">
            <h2 className="text-2xl font-semibold tracking-tight text-foreground">
              3. Firmware &amp; Infrastructure Boundary
            </h2>
            <p className="text-sm leading-relaxed text-muted-foreground sm:text-base">
              Hardware lifecycle and firmware flashing occur outside Sensifai at the edge gateway and
              vendor device-management layer. FIWARE IoT Agents (
              <code className="font-mono text-xs text-foreground">iotagent-json</code>,{" "}
              <code className="font-mono text-xs text-foreground">iotagent-ul</code>,{" "}
              <code className="font-mono text-xs text-foreground">iotagent-lwm2m</code>, and{" "}
              <code className="font-mono text-xs text-foreground">iotagent-opcua</code>) bridge physical protocols
              into NGSI attributes. Sensifai integrates strictly above the northbound IoT Agent REST surface.
            </p>
            <div className="grid gap-4 text-xs sm:grid-cols-2">
              <div className="rounded-xl border border-border bg-card p-4">
                <h3 className="font-semibold text-foreground">Owned by Gateway / Firmware System</h3>
                <ul className="mt-2 list-disc space-y-1 pl-4 text-muted-foreground">
                  <li>Bootloader updates, OTA binary flashing, and radio calibration</li>
                  <li>Southbound HTTP/MQTT/CoAP/OPC UA transport credentials &amp; API keys</li>
                  <li>Local edge watchdog loops and PLC interlocks</li>
                </ul>
              </div>
              <div className="rounded-xl border border-border bg-card p-4">
                <h3 className="font-semibold text-foreground">Owned by Sensifai NGSI MCP</h3>
                <ul className="mt-2 list-disc space-y-1 pl-4 text-muted-foreground">
                  <li>Probing /iot/about, /iot/services, and /iot/devices cleanly with SSRF checks</li>
                  <li>Redacting provisioning apikeys &amp; secrets before AI model consumption</li>
                  <li>Linking physical device IDs to NGSI-LD entities through device mappings</li>
                </ul>
              </div>
            </div>
          </section>

          {/* SECTION 4 — SENSIFAI PLATFORM */}
          <section id="platform" className="scroll-mt-24 space-y-5 border-t border-border pt-12">
            <h2 className="text-2xl font-semibold tracking-tight text-foreground">
              4. Sensifai Control Plane &amp; Workspaces
            </h2>
            <p className="text-sm leading-relaxed text-muted-foreground sm:text-base">
              Inside Sensifai NGSI MCP, an organization contains workspaces, each with per-broker capability
              probing, an inspectable MCP tool catalog, PostgreSQL-backed permission switches, a human approval
              queue for governed writes, and an audit log.
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              {CONSOLE_AREAS.map((area) => (
                <div key={area.name} className="rounded-xl border border-border bg-card p-4">
                  <h3 className="text-sm font-semibold text-foreground">{area.name}</h3>
                  <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{area.body}</p>
                </div>
              ))}
            </div>
          </section>

          {/* SECTION 5 — AI INTEGRATIONS */}
          <section id="integrations" className="scroll-mt-24 space-y-6 border-t border-border pt-12">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight text-foreground">
                5. AI Application Integration Guides
              </h2>
              <p className="mt-2 text-sm text-muted-foreground">
                AI hosts differ significantly in how they speak MCP (Streamable HTTP vs local STDIO vs
                client bridges) and how they authenticate OAuth clients. Select an AI environment below:
              </p>
            </div>

            <div className="flex flex-wrap gap-2" role="tablist" aria-label="AI Platforms">
              {AI_INTEGRATION_GUIDES.map((g) => (
                <button
                  key={g.id}
                  type="button"
                  role="tab"
                  aria-selected={selectedAi === g.id}
                  onClick={() => setSelectedAi(g.id)}
                  className={`rounded-lg border px-3.5 py-2 text-xs font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground ${
                    selectedAi === g.id
                      ? "border-primary bg-primary text-primary-foreground"
                      : "border-border bg-card text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {g.name.split(" (")[0]}
                </button>
              ))}
            </div>

            <div className="min-w-0 space-y-6 rounded-2xl border border-border bg-card p-4 sm:p-6">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-4">
                <h3 className="text-xl font-semibold text-foreground">{activeGuide.name}</h3>
                <span className="rounded-full border border-border bg-muted px-3 py-1 font-mono text-[11px] text-foreground">
                  {activeGuide.architectureBadge}
                </span>
              </div>

              <dl className="grid gap-3 text-xs sm:grid-cols-3">
                <div className="rounded-lg border border-border bg-background/60 p-3">
                  <dt className="font-semibold text-foreground">Compatibility</dt>
                  <dd className="mt-1 break-words text-muted-foreground">{activeGuide.compatibility}</dd>
                </div>
                <div className="rounded-lg border border-border bg-background/60 p-3">
                  <dt className="font-semibold text-foreground">Transport</dt>
                  <dd className="mt-1 text-muted-foreground">{activeGuide.transport}</dd>
                </div>
                <div className="rounded-lg border border-border bg-background/60 p-3">
                  <dt className="font-semibold text-foreground">Authentication</dt>
                  <dd className="mt-1 text-muted-foreground">{activeGuide.authModel}</dd>
                </div>
              </dl>

              <div className="grid gap-6 md:grid-cols-2">
                <div>
                  <h4 className="text-sm font-semibold text-foreground">Prerequisites</h4>
                  <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-muted-foreground">
                    {activeGuide.prerequisites.map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <h4 className="text-sm font-semibold text-foreground">Configuration Steps</h4>
                  <ol className="mt-2 list-decimal space-y-1.5 pl-4 text-xs leading-relaxed text-muted-foreground">
                    {activeGuide.steps.map((s) => (
                      <li key={s}>{s}</li>
                    ))}
                  </ol>
                </div>
              </div>

              <CodeBlock code={activeGuide.configCode} language="json" label={activeGuide.configLabel} />

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="rounded-lg border border-border bg-background/60 p-3.5 text-xs">
                  <div className="font-semibold text-foreground">Example Prompt</div>
                  <p className="mt-1 font-mono text-muted-foreground">{activeGuide.examplePrompt}</p>
                </div>
                <div className="rounded-lg border border-border bg-background/60 p-3.5 text-xs">
                  <div className="font-semibold text-foreground">Expected Behavior &amp; Discovery</div>
                  <p className="mt-1 text-muted-foreground">{activeGuide.expectedBehavior}</p>
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3.5 text-xs">
                  <div className="font-semibold text-foreground">Verified Plan &amp; Platform Limitations</div>
                  <ul className="mt-1.5 list-disc space-y-1 pl-4 text-muted-foreground">
                    {activeGuide.limitations.map((l) => (
                      <li key={l}>{l}</li>
                    ))}
                  </ul>
                </div>
                <div className="rounded-lg border border-border bg-background/60 p-3.5 text-xs">
                  <div className="font-semibold text-foreground">Security &amp; Troubleshooting</div>
                  <p className="mt-1.5 text-muted-foreground">{activeGuide.securityNote}</p>
                  <ul className="mt-1.5 list-disc space-y-1 pl-4 text-muted-foreground">
                    {activeGuide.troubleshooting.map((tr) => (
                      <li key={tr}>{tr}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          </section>

          {/* SECTION 6 — SECURITY & GOVERNANCE */}
          <section id="governance" className="scroll-mt-24 space-y-5 border-t border-border pt-12">
            <h2 className="text-2xl font-semibold tracking-tight text-foreground">
              6. Security, RBAC &amp; Human Approval Governance
            </h2>
            <p className="text-sm leading-relaxed text-muted-foreground sm:text-base">
              Every API call and MCP tool execution enforces layered checks: OAuth 2.1 audience + scope
              validation, strict non-passthrough of upstream credentials, organization membership rank (
              <code className="font-mono text-xs text-foreground">viewer &lt; operator &lt; approver &lt; admin &lt; owner</code>),
              runtime permission switches, and single-use, payload-bound SHA-256 human approvals for every
              governed write.
            </p>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="rounded-xl border border-border bg-card p-4 text-xs">
                <h3 className="font-semibold text-foreground">Included in this Community edition</h3>
                <ul className="mt-2 list-disc space-y-1 pl-4 text-muted-foreground">
                  <li>OAuth 2.1 resource server with audience and scope checks</li>
                  <li>Five organization roles and broker-scoped access groups</li>
                  <li>Installation and per-broker permission switches, read-only by default</li>
                  <li>Human approval of every governed write, bound to the exact payload</li>
                  <li>Audit log with 30-day retention</li>
                </ul>
              </div>
              <div className="rounded-xl border border-dashed border-border bg-card p-4 text-xs">
                <h3 className="font-semibold text-foreground">Added by the Business edition</h3>
                <ul className="mt-2 list-disc space-y-1 pl-4 text-muted-foreground">
                  <li>Four-eyes approvals that require a different approver</li>
                  <li>Workspace ABAC rules and attribute redaction</li>
                  <li>Audit export and long retention</li>
                  <li>External OPA and ODRL policy, multi-broker federation and device actuation</li>
                </ul>
                <a
                  href={SENSIFAI_CONTACT_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-3 inline-block font-medium text-foreground underline underline-offset-4 hover:opacity-80"
                >
                  Talk to Sensifai about Business
                </a>
              </div>
            </div>
          </section>

          {/* SECTION 7 — DEVELOPER DOCUMENTATION */}
          <section id="developer" className="scroll-mt-24 space-y-6 border-t border-border pt-12">
            <h2 className="text-2xl font-semibold tracking-tight text-foreground">
              7. Developer Documentation &amp; API Reference
            </h2>

            <CodeBlock
              language="bash"
              label="Self-host the Community edition & run the test suite"
              code={`git clone ${COMMUNITY_REPO_URL}.git && cd ngsi-mcp-community
cp .env.example .env
docker compose -f deploy/compose/docker-compose.yml up -d
uv sync && .venv/bin/pytest -v`}
            />

            <CodeBlock
              language="json"
              label="Streamable HTTP Client Configuration (/mcp)"
              code={JSON.stringify(
                {
                  mcpServers: {
                    "sensifai-ngsi-mcp": {
                      url: auth.mcp_endpoint,
                      transport: "streamable_http",
                      auth: { type: "oauth2", scopes: ["ngsi:read", "sdm:read"] },
                    },
                  },
                },
                null,
                2,
              )}
            />

            <div className="space-y-3">
              <h3 className="text-base font-semibold text-foreground">{toolCount} Registered MCP Tools</h3>
              <div className="overflow-x-auto rounded-xl border border-border bg-card">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/60 font-mono text-[11px] text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5">Category</th>
                      <th className="px-4 py-2.5">Scope</th>
                      <th className="px-4 py-2.5">Tools</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {TOOL_GROUPS.map((grp) => (
                      <tr key={grp.category}>
                        <td className="px-4 py-3 font-medium text-foreground">{grp.category}</td>
                        <td className="px-4 py-3 font-mono text-[11px] text-brand">{grp.scope}</td>
                        <td className="px-4 py-3 font-mono text-[11px] text-muted-foreground">
                          {grp.tools.join(", ")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="break-words font-mono text-xs text-muted-foreground">
                MCP Resources: sdm://models · sdm://models/{"{model_name}"} · events://brokers/{"{broker_id}"}
              </p>
            </div>

            <div className="space-y-3">
              <h3 className="text-base font-semibold text-foreground">Verified Environment Variables</h3>
              <div className="overflow-x-auto rounded-xl border border-border bg-card">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/60 font-mono text-[11px] text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5">Variable</th>
                      <th className="px-4 py-2.5">Example</th>
                      <th className="px-4 py-2.5">Role</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {VERIFIED_ENV_VARS.map((ev) => (
                      <tr key={ev.key}>
                        <td className="px-4 py-2.5 font-mono text-[11px] font-semibold text-foreground">{ev.key}</td>
                        <td className="px-4 py-2.5 font-mono text-[11px] text-muted-foreground">{ev.example}</td>
                        <td className="px-4 py-2.5 text-muted-foreground">{ev.purpose}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          {/* SECTION 8 — FAQ & TROUBLESHOOTING */}
          <section id="faq" className="scroll-mt-24 space-y-5 border-t border-border pt-12">
            <h2 className="text-2xl font-semibold tracking-tight text-foreground">
              8. FAQ &amp; Troubleshooting
            </h2>
            <div className="space-y-3">
              {FAQ_ITEMS.map((item) => (
                <div key={item.q} className="rounded-xl border border-border bg-card p-4">
                  <h3 className="text-sm font-semibold text-foreground">{item.q}</h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground sm:text-sm">{item.a}</p>
                </div>
              ))}
            </div>
          </section>
        </article>
      </div>
    </div>
  );

  if (embedded) return content;

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="sticky top-0 z-30 border-b border-border bg-background/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-4">
            <Link to="/" className="flex min-w-0 items-center gap-2">
              <BrandMark />
              <span className="truncate text-sm font-semibold tracking-tight text-foreground">
                Sensifai NGSI MCP
              </span>
            </Link>
            <nav aria-label="Documentation Navigation" className="hidden items-center gap-4 text-xs font-medium text-muted-foreground sm:flex">
              <Link to="/" className="transition-colors hover:text-foreground">Overview</Link>
              <Link to="/how-it-works" className="text-foreground">How It Works</Link>
              <a href={COMMUNITY_REPO_URL} target="_blank" rel="noreferrer" className="transition-colors hover:text-foreground">
                GitHub
              </a>
            </nav>
          </div>
          <div className="flex items-center gap-2">
            <LocaleSwitcher onLocaleSync={onLocaleSync} />
            <ThemeToggle />
            {auth.authenticated ? (
              <Link to="/" className={`${BUTTON_PRIMARY} h-8 px-3 py-0`}>
                Console
              </Link>
            ) : (
              auth.login_url && (
                <a href={auth.login_url} className={`${BUTTON_SECONDARY} h-8 px-3 py-0`}>
                  Sign in
                </a>
              )
            )}
          </div>
        </div>
      </header>
      <main id="how-it-works-main">{content}</main>
    </div>
  );
}
