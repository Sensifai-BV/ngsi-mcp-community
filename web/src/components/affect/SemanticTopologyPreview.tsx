import type { BrokerConnection } from "../../api/client";
import { SurfaceCard } from "../ui/Surface";

export function SemanticTopologyPreview({
  title,
  connections,
}: {
  readonly title: string;
  readonly connections: readonly BrokerConnection[];
}) {
  return (
    <SurfaceCard className="p-4">
      <div className="mb-3 flex items-center justify-between">
        <span className="text-xs font-medium text-muted-foreground">{title}</span>
        <span className="rounded-full border border-border bg-muted px-2 py-0.5 font-mono text-[10px] font-medium text-muted-foreground">
          {connections.length} NODES
        </span>
      </div>
      <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
        {connections.slice(0, 6).map((b) => (
          <div
            key={b.broker_id}
            className="rounded-lg border border-border bg-background/80 p-3"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="truncate font-mono text-xs font-semibold text-foreground">
                {b.broker_id}
              </span>
              <span className="shrink-0 rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                {b.vendor}
              </span>
            </div>
            <div className="mt-1 truncate text-xs text-muted-foreground">{b.display_name}</div>
          </div>
        ))}
      </div>
    </SurfaceCard>
  );
}
