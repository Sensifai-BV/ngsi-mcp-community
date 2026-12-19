import type { AuditEventItem } from "../../api/client";
import { SurfaceCard } from "../ui/Surface";

export interface TraceStepItem {
  readonly id: string;
  readonly toolName: string;
  readonly status: "ok" | "pending" | "denied" | "running";
  readonly detail: string;
  readonly latencyMs?: number | null;
  readonly timestamp?: string;
}

const STATUS_DOT: Record<TraceStepItem["status"], string> = {
  ok: "bg-emerald-500",
  pending: "bg-amber-500",
  denied: "bg-rose-500",
  running: "bg-orange-500 animate-pulse",
};

const STATUS_PILL: Record<TraceStepItem["status"], string> = {
  ok: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  pending: "border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  denied: "border-rose-500/30 bg-rose-500/10 text-rose-800 dark:text-rose-300",
  running: "border-orange-500/30 bg-orange-500/10 text-orange-800 dark:text-orange-300",
};

export function auditEventsToTraceSteps(events: readonly AuditEventItem[]): TraceStepItem[] {
  return events.slice(0, 6).map((ev, idx) => ({
    id: `${ev.occurred_at}-${idx}`,
    toolName: ev.action,
    status: ev.decision === "ALLOW" ? "ok" : "denied",
    detail: [ev.broker_id, ev.tenant, ev.error_code].filter(Boolean).join(" · ") || "control-plane",
    latencyMs: ev.latency_ms,
    timestamp: ev.occurred_at,
  }));
}

export function AgentRunTraceCard({
  title,
  steps,
}: {
  readonly title: string;
  readonly steps: readonly TraceStepItem[];
}) {
  return (
    <SurfaceCard className="p-5">
      <div className="mb-4 flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-muted-foreground">{title}</span>
        <span className="rounded-full border border-border bg-muted px-2 py-0.5 font-mono text-[10px] font-medium text-muted-foreground">
          MCP TRACE
        </span>
      </div>

      <ol className="relative space-y-3.5 border-l border-border pl-4">
        {steps.map((step) => (
          <li key={step.id} className="relative">
            <span
              className={`absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full ring-2 ring-card ${STATUS_DOT[step.status]}`}
              aria-hidden="true"
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-xs font-semibold text-foreground">{step.toolName}</span>
              <div className="flex items-center gap-1.5">
                {typeof step.latencyMs === "number" && (
                  <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                    {step.latencyMs} ms
                  </span>
                )}
                <span
                  className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${STATUS_PILL[step.status]}`}
                >
                  {step.status}
                </span>
              </div>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">{step.detail}</p>
          </li>
        ))}
      </ol>
    </SurfaceCard>
  );
}
