import type { ReactNode } from "react";

export const INPUT_CLASS =
  "w-full rounded-lg border border-input-border bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground/70 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-foreground";

export const SELECT_CLASS =
  "rounded-lg border border-input-border bg-background px-3 py-1.5 text-xs font-medium text-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-foreground";

export const BUTTON_PRIMARY =
  "inline-flex items-center justify-center rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow-xs transition-opacity hover:opacity-90 disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground";

export const BUTTON_SECONDARY =
  "inline-flex items-center justify-center rounded-lg border border-border bg-card px-3.5 py-2 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground";

export function BrandMark() {
  return (
    <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-border bg-card shadow-xs">
      <svg
        width="15"
        height="15"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="text-foreground"
        aria-hidden="true"
      >
        <path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z" />
        <path d="M12 12l8-4.5M12 12v9M12 12L4 7.5" />
      </svg>
    </span>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  readonly title: string;
  readonly subtitle?: string;
  readonly actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-5">
      <div className="space-y-1">
        <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">{title}</h1>
        {subtitle && <p className="max-w-2xl text-sm text-muted-foreground">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
    </div>
  );
}

export function SurfaceCard({
  children,
  className = "",
}: {
  readonly children: ReactNode;
  readonly className?: string;
}) {
  return <div className={`launch-surface rounded-xl ${className}`}>{children}</div>;
}

export function StatCard({
  label,
  value,
  badge,
  hint,
}: {
  readonly label: string;
  readonly value: string;
  readonly badge?: string;
  readonly hint?: string;
}) {
  return (
    <SurfaceCard className="p-5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-muted-foreground">{label}</span>
        {badge && (
          <span className="rounded-full border border-border bg-muted px-2 py-0.5 font-mono text-[10px] font-medium text-foreground">
            {badge}
          </span>
        )}
      </div>
      <div className="mt-3 font-sans text-2xl font-semibold tracking-tight tabular-nums text-foreground">
        {value}
      </div>
      {hint && <p className="mt-1.5 text-xs text-muted-foreground">{hint}</p>}
    </SurfaceCard>
  );
}

export function AlertBanner({
  tone = "error",
  children,
}: {
  readonly tone?: "error" | "success" | "warning";
  readonly children: ReactNode;
}) {
  const styles =
    tone === "success"
      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200"
      : tone === "warning"
        ? "border-amber-500/30 bg-amber-500/10 text-amber-900 dark:text-amber-200"
        : "border-rose-500/30 bg-rose-500/10 text-rose-900 dark:text-rose-200";
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`rounded-lg border px-4 py-3 text-xs font-medium ${styles}`}
    >
      {children}
    </div>
  );
}
