import { useTranslation } from "react-i18next";

import { SurfaceCard } from "../ui/Surface";

export function UsageQuotaMeter({
  label,
  used,
  limit,
}: {
  readonly label: string;
  readonly used: number;
  readonly limit: number | null;
}) {
  const { t } = useTranslation();
  const ratio = limit && limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 12;
  const barTone =
    limit && used >= limit
      ? "bg-rose-500"
      : limit && ratio >= 80
        ? "bg-amber-500"
        : "bg-foreground";

  return (
    <SurfaceCard className="p-4">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-muted-foreground">{label}</span>
        <span className="font-mono font-semibold tabular-nums text-foreground">
          {used} / {limit ?? t("affect.unlimited")}
        </span>
      </div>
      <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-muted">
        <div
          className={`h-full rounded-full transition-all ${barTone}`}
          style={{ width: `${limit === null ? 24 : ratio}%` }}
        />
      </div>
    </SurfaceCard>
  );
}
