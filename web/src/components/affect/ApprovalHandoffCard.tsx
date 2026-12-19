import type { WriteApprovalItem } from "../../api/client";
import { BUTTON_PRIMARY, SurfaceCard } from "../ui/Surface";

export function ApprovalHandoffCard({
  item,
  busy = false,
  onApprove,
  onReject,
  approveLabel,
  rejectLabel,
}: {
  readonly item: WriteApprovalItem;
  readonly busy?: boolean;
  readonly onApprove: (approvalId: string) => void;
  readonly onReject: (approvalId: string) => void;
  readonly approveLabel: string;
  readonly rejectLabel: string;
}) {
  const isDelete = item.operation_type.includes("delete");

  return (
    <SurfaceCard className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-semibold text-foreground">
              {item.operation_type}
            </span>
            <span
              className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${
                isDelete
                  ? "border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300"
                  : "border-border bg-muted text-foreground"
              }`}
            >
              {isDelete ? "destructive" : "state mutation"}
            </span>
            <span className="rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10px] text-muted-foreground">
              {item.status}
            </span>
          </div>
          <p className="font-mono text-xs text-foreground">{item.target_id}</p>
          <p className="text-xs text-muted-foreground">
            Broker: <span className="font-mono">{item.broker_id}</span> · Requester:{" "}
            <span className="font-mono">{item.requester_subject}</span> · Digest:{" "}
            <span className="font-mono">{item.payload_sha256.slice(0, 16)}…</span>
          </p>
        </div>

        {item.status === "pending" && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => onApprove(item.approval_id)}
              className={BUTTON_PRIMARY}
            >
              {approveLabel}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onReject(item.approval_id)}
              className="inline-flex items-center justify-center rounded-lg border border-rose-500/40 bg-card px-3 py-2 text-xs font-semibold text-rose-700 transition-colors hover:bg-rose-500/10 disabled:opacity-50 dark:text-rose-300"
            >
              {rejectLabel}
            </button>
          </div>
        )}
      </div>
    </SurfaceCard>
  );
}
