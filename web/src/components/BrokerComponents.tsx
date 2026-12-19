import { useState } from "react";
import { useTranslation } from "react-i18next";

import type {
  AuditEventItem,
  BrokerCapabilities,
  CapabilitySupport,
  ToolInventoryItem,
} from "../api/client";
import { EU_LOCALES, formatIsoDateTime, normalizeEuLocale } from "../i18n";
import { BUTTON_PRIMARY, BUTTON_SECONDARY, SELECT_CLASS, SurfaceCard } from "./ui/Surface";

export function BrokerStatusBadge({ probeOk }: { readonly probeOk: boolean | null }) {
  const { t } = useTranslation();
  if (probeOk === true) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
        <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
        {t("connections.status.healthy")}
      </span>
    );
  }
  if (probeOk === false) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/30 bg-rose-500/10 px-2.5 py-0.5 text-xs font-medium text-rose-700 dark:text-rose-300">
        <span className="h-1.5 w-1.5 rounded-full bg-rose-500" aria-hidden="true" />
        {t("connections.status.failing")}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted px-2.5 py-0.5 text-xs font-medium text-muted-foreground">
      {t("connections.status.untested")}
    </span>
  );
}

const CAPABILITY_STYLE: Record<CapabilitySupport, string> = {
  SUPPORTED:
    "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  PARTIAL: "border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  VERSION_DEPENDENT: "border-sky-500/30 bg-sky-500/10 text-sky-800 dark:text-sky-300",
  NOT_TESTED: "border-border bg-muted text-muted-foreground",
  UNSUPPORTED: "border-rose-500/30 bg-rose-500/10 text-rose-800 dark:text-rose-300",
};

const CAPABILITY_KEYS: ReadonlyArray<keyof Omit<BrokerCapabilities, "spec_level" | "max_limit">> = [
  "concise_option",
  "key_values_option",
  "pick_omit",
  "geo_queries",
  "scope_q",
  "language_property",
  "json_property",
  "temporal_api",
  "subscriptions_api",
  "list_attributes",
  "count_header",
  "source_identity",
];

export function BrokerCapabilityTable({ capabilities }: { readonly capabilities: BrokerCapabilities }) {
  const { t } = useTranslation();
  return (
    <SurfaceCard className="overflow-hidden">
      <table className="min-w-full divide-y divide-border text-sm">
        <thead className="bg-muted/60">
          <tr>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("connections.detail.capabilityCol")}
            </th>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("connections.detail.supportCol")}
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {CAPABILITY_KEYS.map((key) => {
            const support = capabilities[key];
            return (
              <tr key={key} className="hover:bg-muted/30">
                <td className="px-4 py-2.5 font-mono text-xs text-foreground">{key}</td>
                <td className="px-4 py-2.5">
                  <span
                    className={`inline-flex rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium ${CAPABILITY_STYLE[support]}`}
                  >
                    {support}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </SurfaceCard>
  );
}

export function McpEndpointCard({ endpoint }: { readonly endpoint: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(endpoint);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <SurfaceCard className="p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <div className="text-xs font-medium text-muted-foreground">{t("overview.mcpEndpointTitle")}</div>
          <p className="truncate font-mono text-xs text-foreground">{endpoint}</p>
        </div>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className={BUTTON_SECONDARY}
        >
          {copied ? t("overview.copied") : t("overview.copyEndpoint")}
        </button>
      </div>
    </SurfaceCard>
  );
}

export function ConnectionTestPanel({
  onTest,
  probing,
  lastProbedAt,
  version,
}: {
  readonly onTest: () => Promise<void>;
  readonly probing: boolean;
  readonly lastProbedAt: string | null;
  readonly version: string | null;
}) {
  const { t, i18n } = useTranslation();
  return (
    <SurfaceCard className="flex flex-wrap items-center justify-between gap-4 p-4">
      <div className="space-y-1 text-xs">
        <div>
          <span className="font-medium text-muted-foreground">{t("connections.detail.version")}: </span>
          <span className="font-mono text-foreground">{version ?? "—"}</span>
        </div>
        <div>
          <span className="font-medium text-muted-foreground">{t("connections.detail.lastProbed")}: </span>
          <span className="text-foreground">{formatIsoDateTime(lastProbedAt, i18n.language)}</span>
        </div>
      </div>
      <button
        type="button"
        disabled={probing}
        onClick={() => void onTest()}
        className={BUTTON_PRIMARY}
      >
        {probing ? t("connections.actions.testing") : t("connections.actions.test")}
      </button>
    </SurfaceCard>
  );
}

export function ToolPermissionTable({ tools }: { readonly tools: readonly ToolInventoryItem[] }) {
  const { t } = useTranslation();
  return (
    <SurfaceCard className="overflow-hidden">
      <table className="min-w-full divide-y divide-border text-sm">
        <thead className="bg-muted/60">
          <tr>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("tools.toolName")}
            </th>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("tools.mode")}
            </th>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("tools.scope")}
            </th>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("tools.status")}
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {tools.map((tool) => {
            const isEnabled = tool.enabled ?? true;
            return (
              <tr key={tool.name} className="hover:bg-muted/30">
                <td className="px-4 py-2.5 font-mono text-xs font-semibold text-foreground">{tool.name}</td>
                <td
                  className={`px-4 py-2.5 font-mono text-xs ${
                    tool.mode === "write"
                      ? "text-amber-700 dark:text-amber-300"
                      : "text-emerald-700 dark:text-emerald-300"
                  }`}
                >
                  {tool.mode}
                </td>
                <td className="px-4 py-2.5 font-mono text-xs text-muted-foreground">{tool.scope}</td>
                <td className="px-4 py-2.5">
                  <span
                    className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                      isEnabled
                        ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                        : "border-border bg-muted text-muted-foreground"
                    }`}
                  >
                    {isEnabled ? t("tools.enabledLabel") : t("tools.disabledLabel")}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </SurfaceCard>
  );
}

export function AuditEventTable({ events }: { readonly events: readonly AuditEventItem[] }) {
  const { t, i18n } = useTranslation();
  if (events.length === 0) {
    return (
      <SurfaceCard className="p-5 text-sm text-muted-foreground">
        {t("audit.empty")}
      </SurfaceCard>
    );
  }
  return (
    <SurfaceCard className="overflow-x-auto">
      <table className="min-w-full divide-y divide-border text-sm">
        <thead className="bg-muted/60">
          <tr>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("audit.time")}
            </th>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("audit.action")}
            </th>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("audit.broker")}
            </th>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("audit.tenant")}
            </th>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("audit.decision")}
            </th>
            <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">
              {t("audit.latency")}
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {events.map((ev, idx) => (
            <tr key={`${ev.occurred_at}-${idx}`} className="hover:bg-muted/30">
              <td className="px-4 py-2 text-xs text-muted-foreground">
                {formatIsoDateTime(ev.occurred_at, i18n.language)}
              </td>
              <td className="px-4 py-2 font-mono text-xs text-foreground">{ev.action}</td>
              <td className="px-4 py-2 font-mono text-xs text-muted-foreground">{ev.broker_id ?? "—"}</td>
              <td className="px-4 py-2 font-mono text-xs text-muted-foreground">{ev.tenant ?? "—"}</td>
              <td className="px-4 py-2 font-mono text-xs font-medium text-foreground">
                {ev.decision}
              </td>
              <td className="px-4 py-2 font-mono text-xs text-muted-foreground tabular-nums">
                {ev.latency_ms !== null ? Math.round(ev.latency_ms) : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </SurfaceCard>
  );
}

export function LocaleSwitcher({
  onLocaleSync,
}: {
  readonly onLocaleSync?: (locale: string) => Promise<void>;
}) {
  const { i18n, t } = useTranslation();
  const current = normalizeEuLocale(i18n.language);

  const handleChange = async (code: string) => {
    const next = normalizeEuLocale(code);
    window.localStorage.setItem("contextbridge.locale", next);
    document.documentElement.lang = next;
    await i18n.changeLanguage(next);
    if (onLocaleSync && next !== "en-XA") {
      await onLocaleSync(next).catch(() => undefined);
    }
  };

  return (
    <label className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
      <span className="sr-only">{t("nav.settings")}</span>
      <select
        aria-label={t("settings.languageLabel")}
        value={current}
        onChange={(e) => void handleChange(e.target.value)}
        className={`${SELECT_CLASS} h-8 max-w-[96px] px-1.5 sm:max-w-[190px] sm:px-3`}
      >
        {EU_LOCALES.map((loc) => (
          <option key={loc.code} value={loc.code}>
            {loc.nativeName} ({loc.code}){loc.verifiedP0 ? "" : " *"}
          </option>
        ))}
        <option value="en-XA">Pseudo-Locale (en-XA)</option>
      </select>
    </label>
  );
}
