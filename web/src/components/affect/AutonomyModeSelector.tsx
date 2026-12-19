import { useTranslation } from "react-i18next";

import { SurfaceCard } from "../ui/Surface";

export function AutonomyModeSelector({ readOnlyMode }: { readonly readOnlyMode: boolean }) {
  const { t } = useTranslation();

  const stages = [
    {
      key: "read_only",
      label: t("affect.autonomyReadOnly"),
      active: readOnlyMode,
      tone: "border-emerald-500/40 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200",
    },
    {
      key: "supervised",
      label: t("affect.autonomySupervised"),
      active: !readOnlyMode,
      tone: "border-amber-500/40 bg-amber-500/10 text-amber-900 dark:text-amber-200",
    },
  ];

  return (
    <SurfaceCard className="p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-muted-foreground">
          {t("affect.autonomyTitle")}
        </span>
        <span className="rounded-full border border-border bg-muted px-2 py-0.5 font-mono text-[10px] font-medium text-muted-foreground">
          AUTONOMY GATE
        </span>
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        {stages.map((stage) => (
          <div
            key={stage.key}
            className={`rounded-lg border px-3 py-2 text-xs font-medium transition-colors ${
              stage.active ? stage.tone : "border-border bg-muted/50 text-muted-foreground"
            }`}
          >
            {stage.label}
          </div>
        ))}
      </div>
    </SurfaceCard>
  );
}
