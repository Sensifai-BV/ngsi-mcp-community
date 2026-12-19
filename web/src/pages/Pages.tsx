import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";

import {
  apiClient,
  type AuditEventItem,
  type AuthMeResponse,
  type BrokerAuthMode,
  type BrokerConnection,
  type BrokerNotificationEventItem,
  type BrokerPermissionsPatch,
  type BrokerVendor,
  type InstallationPermissions,
  type ToolInventoryItem,
  type WriteApprovalItem,
} from "../api/client";
import {
  AuditEventTable,
  BrokerCapabilityTable,
  BrokerStatusBadge,
  ConnectionTestPanel,
  LocaleSwitcher,
  McpEndpointCard,
  ToolPermissionTable,
} from "../components/BrokerComponents";
import {
  AgentRunTraceCard,
  auditEventsToTraceSteps,
} from "../components/affect/AgentRunTraceCard";
import { ApprovalHandoffCard } from "../components/affect/ApprovalHandoffCard";
import { AutonomyModeSelector } from "../components/affect/AutonomyModeSelector";
import { SemanticTopologyPreview } from "../components/affect/SemanticTopologyPreview";
import {
  AlertBanner,
  BUTTON_PRIMARY,
  BUTTON_SECONDARY,
  INPUT_CLASS,
  PageHeader,
  SELECT_CLASS,
  StatCard,
  SurfaceCard,
} from "../components/ui/Surface";
import { EU_LOCALES, formatInteger, normalizeEuLocale } from "../i18n";
import { useTheme, type ThemePreference } from "../theme/ThemeProvider";

export function OverviewPage({ auth }: { readonly auth: AuthMeResponse }) {
  const { t, i18n } = useTranslation();
  const [brokers, setBrokers] = useState<BrokerConnection[]>([]);
  const [toolCount, setToolCount] = useState<number>(0);
  const [recentAudit, setRecentAudit] = useState<AuditEventItem[]>([]);
  const [pendingApprovals, setPendingApprovals] = useState<WriteApprovalItem[]>([]);

  useEffect(() => {
    void apiClient
      .listConnections()
      .then((res) => setBrokers(res.connections))
      .catch(() => undefined);
    void apiClient
      .listTools()
      .then((res) => setToolCount(res.tools.length))
      .catch(() => undefined);
    void apiClient
      .listAudit(6)
      .then((res) => setRecentAudit(res.events))
      .catch(() => undefined);
    void apiClient
      .listApprovals()
      .then((res) => setPendingApprovals(res.approvals.filter((a) => a.status === "pending")))
      .catch(() => undefined);
  }, [auth.installation_id]);

  const traceSteps = auditEventsToTraceSteps(recentAudit);

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("overview.heading")}
        subtitle={t("app.subtitle")}
        actions={
          <>
            <Link to="/landing" className={BUTTON_SECONDARY}>
              {t("landing.storyLink")}
            </Link>
            <Link to="/connections" className={BUTTON_PRIMARY}>
              {t("overview.openConnections")}
            </Link>
          </>
        }
      />

      {pendingApprovals.length > 0 && (
        <div className="space-y-2.5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            {t("approvals.heading")}
          </h2>
          {pendingApprovals.slice(0, 2).map((item) => (
            <ApprovalHandoffCard
              key={item.approval_id}
              item={item}
              approveLabel={t("approvals.approve")}
              rejectLabel={t("approvals.reject")}
              onApprove={(id) =>
                void apiClient.approveWriteRequest(id).then(() =>
                  setPendingApprovals((prev) => prev.filter((x) => x.approval_id !== id)),
                )
              }
              onReject={(id) =>
                void apiClient.rejectWriteRequest(id).then(() =>
                  setPendingApprovals((prev) => prev.filter((x) => x.approval_id !== id)),
                )
              }
            />
          ))}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard
          label={t("overview.configuredBrokers")}
          value={formatInteger(brokers.length, i18n.language)}
          badge="NGSI-LD / v2"
        />
        <StatCard
          label={t("overview.readOnlyTools")}
          value={formatInteger(toolCount, i18n.language)}
          badge="MCP 2026"
        />
        <StatCard
          label={t("overview.euLocales")}
          value={formatInteger(EU_LOCALES.length, i18n.language)}
          badge={auth.plan_tier ? auth.plan_tier.toUpperCase() : "BCP 47"}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-6 lg:col-span-7">
          {traceSteps.length > 0 ? (
            <AgentRunTraceCard title={t("affect.traceHeading")} steps={traceSteps} />
          ) : (
            <SurfaceCard className="p-6">
              <div className="text-xs font-medium text-muted-foreground">{t("affect.traceHeading")}</div>
              <p className="mt-2 text-sm text-muted-foreground">{t("audit.empty")}</p>
              <div className="mt-4 flex flex-wrap gap-2">
                <Link to="/connections/new" className={BUTTON_PRIMARY}>
                  {t("connections.addBroker")}
                </Link>
                <Link to="/docs" className={BUTTON_SECONDARY}>
                  {t("overview.readDocs")}
                </Link>
              </div>
            </SurfaceCard>
          )}

          {brokers.length > 0 && (
            <SemanticTopologyPreview title={t("affect.topologyHeading")} connections={brokers} />
          )}
        </div>

        <div className="space-y-4 lg:col-span-5">
          <McpEndpointCard endpoint={auth.mcp_endpoint} />
          <AutonomyModeSelector readOnlyMode={auth.read_only_mode} />
          <SurfaceCard className="p-4">
            <div className="text-xs font-medium text-muted-foreground">{t("navGroups.workspace")}</div>
            <div className="mt-3 flex flex-wrap gap-2">
              <Link to="/team" className={BUTTON_SECONDARY}>
                {t("nav.team")}
              </Link>
              <Link to="/access" className={BUTTON_SECONDARY}>
                {t("nav.access")}
              </Link>
              <Link to="/docs" className={BUTTON_SECONDARY}>
                {t("overview.readDocs")}
              </Link>
            </div>
          </SurfaceCard>
        </div>
      </div>
    </div>
  );
}

export function ConnectionsListPage() {
  const { t } = useTranslation();
  const [items, setItems] = useState<BrokerConnection[]>([]);
  const [loading, setLoading] = useState(true);
  const [probingId, setProbingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await apiClient.listConnections();
      setItems(res.connections);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("errors.unexpected"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleTest = async (brokerId: string) => {
    setProbingId(brokerId);
    try {
      await apiClient.testConnection(brokerId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("errors.unexpected"));
    } finally {
      setProbingId(null);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title={t("connections.heading")}
        actions={
          <Link to="/connections/new" className={BUTTON_PRIMARY}>
            {t("connections.addBroker")}
          </Link>
        }
      />

      {error && <AlertBanner tone="error">{error}</AlertBanner>}

      {loading ? (
        <p className="text-sm text-muted-foreground">{t("app.loading")}</p>
      ) : items.length === 0 ? (
        <SurfaceCard className="p-6 text-sm text-muted-foreground">{t("connections.empty")}</SurfaceCard>
      ) : (
        <SurfaceCard className="overflow-x-auto">
          <table className="min-w-full divide-y divide-border text-sm">
            <thead className="bg-muted/60">
              <tr>
                <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">{t("connections.table.id")}</th>
                <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">{t("connections.table.name")}</th>
                <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">{t("connections.table.vendor")}</th>
                <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">{t("connections.table.tenants")}</th>
                <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">{t("connections.table.status")}</th>
                <th scope="col" className="px-4 py-2.5 text-left text-xs font-medium text-muted-foreground">{t("connections.table.actions")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {items.map((item) => (
                <tr key={item.broker_id} className="hover:bg-muted/30">
                  <td className="px-4 py-2.5 font-mono text-xs font-semibold text-foreground">
                    <Link to={`/connections/${encodeURIComponent(item.broker_id)}`} className="underline underline-offset-4">
                      {item.broker_id}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 text-xs text-foreground">{item.display_name}</td>
                  <td className="px-4 py-2.5 font-mono text-xs text-muted-foreground">{item.vendor}</td>
                  <td className="px-4 py-2.5 font-mono text-xs text-muted-foreground">
                    {item.allowed_tenants.length > 0 ? item.allowed_tenants.join(", ") : "*"}
                  </td>
                  <td className="px-4 py-2.5">
                    <BrokerStatusBadge probeOk={item.last_probe_ok} />
                  </td>
                  <td className="flex flex-wrap gap-2 px-4 py-2.5">
                    <button
                      type="button"
                      disabled={probingId === item.broker_id}
                      onClick={() => void handleTest(item.broker_id)}
                      className={`${BUTTON_SECONDARY} px-2.5 py-1 text-xs`}
                    >
                      {probingId === item.broker_id ? t("connections.actions.testing") : t("connections.actions.test")}
                    </button>
                    <Link
                      to={`/connections/${encodeURIComponent(item.broker_id)}`}
                      className={`${BUTTON_SECONDARY} px-2.5 py-1 text-xs`}
                    >
                      {t("connections.actions.inspect")}
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </SurfaceCard>
      )}
    </div>
  );
}

export function NewConnectionPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [brokerId, setBrokerId] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [vendor, setVendor] = useState<BrokerVendor>("orion-ld");
  const [baseUrl, setBaseUrl] = useState("");
  const [tenants, setTenants] = useState("");
  const [contextUrls, setContextUrls] = useState(
    "https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.9.jsonld",
  );
  const [authMode, setAuthMode] = useState<BrokerAuthMode>("none");
  const [secretRef, setSecretRef] = useState("");
  const [temporalBaseUrl, setTemporalBaseUrl] = useState("");
  const [webhookSecretRef, setWebhookSecretRef] = useState("");
  const [allowWrites, setAllowWrites] = useState(false);
  const [allowDeletes, setAllowDeletes] = useState(false);
  const [allowSubscriptionWrites, setAllowSubscriptionWrites] = useState(false);
  const [allowTemporal, setAllowTemporal] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await apiClient.createConnection({
        broker_id: brokerId.trim(),
        display_name: displayName.trim(),
        vendor,
        base_url: baseUrl.trim(),
        allowed_tenants: tenants
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        allowed_context_urls: contextUrls
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        auth_mode: authMode,
        secret_ref: secretRef.trim() ? secretRef.trim() : null,
        allow_writes: allowWrites,
        allow_deletes: allowDeletes,
        allow_subscription_writes: allowSubscriptionWrites,
        allow_temporal: allowTemporal,
        temporal_base_url: temporalBaseUrl.trim() ? temporalBaseUrl.trim() : null,
        webhook_secret_ref: webhookSecretRef.trim() ? webhookSecretRef.trim() : null,
      });
      navigate("/connections");
    } catch (err) {
      setError(err instanceof Error ? err.message : t("errors.unexpected"));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <PageHeader title={t("connections.form.title")} />
      {error && <AlertBanner tone="error">{error}</AlertBanner>}
      <SurfaceCard className="p-6">
        <form onSubmit={(e) => void onSubmit(e)} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="broker-id" className="mb-1.5 block text-xs font-medium text-foreground">
                {t("connections.form.brokerId")}
              </label>
              <input
                id="broker-id"
                required
                pattern={String.raw`[a-zA-Z0-9._\-]+`}
                value={brokerId}
                onChange={(e) => setBrokerId(e.target.value)}
                placeholder="orion-berlin-prod"
                className={INPUT_CLASS}
              />
            </div>
            <div>
              <label htmlFor="display-name" className="mb-1.5 block text-xs font-medium text-foreground">
                {t("connections.form.displayName")}
              </label>
              <input
                id="display-name"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                className={INPUT_CLASS}
              />
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="vendor" className="mb-1.5 block text-xs font-medium text-foreground">
                {t("connections.form.vendor")}
              </label>
              <select
                id="vendor"
                value={vendor}
                onChange={(e) => setVendor(e.target.value as BrokerVendor)}
                className={`${SELECT_CLASS} w-full py-2 text-sm`}
              >
                <option value="orion-ld">orion-ld</option>
                <option value="stellio">stellio</option>
                <option value="scorpio">scorpio</option>
                <option value="orion-v2">orion-v2</option>
              </select>
            </div>
            <div>
              <label htmlFor="auth-mode" className="mb-1.5 block text-xs font-medium text-foreground">
                {t("connections.form.authMode")}
              </label>
              <select
                id="auth-mode"
                value={authMode}
                onChange={(e) => setAuthMode(e.target.value as BrokerAuthMode)}
                className={`${SELECT_CLASS} w-full py-2 text-sm`}
              >
                <option value="none">none</option>
                <option value="static_header">static_header</option>
                <option value="client_credentials">client_credentials</option>
                <option value="token_exchange">token_exchange</option>
              </select>
            </div>
          </div>
          <div>
            <label htmlFor="base-url" className="mb-1.5 block text-xs font-medium text-foreground">
              {t("connections.form.baseUrl")}
            </label>
            <input
              id="base-url"
              type="url"
              required
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://broker.customer.eu"
              className={INPUT_CLASS}
            />
          </div>
          <div>
            <label htmlFor="tenants" className="mb-1.5 block text-xs font-medium text-foreground">
              {t("connections.form.tenants")}
            </label>
            <input
              id="tenants"
              value={tenants}
              onChange={(e) => setTenants(e.target.value)}
              placeholder="berlin,munich"
              className={INPUT_CLASS}
            />
          </div>
          <div>
            <label htmlFor="context-urls" className="mb-1.5 block text-xs font-medium text-foreground">
              {t("connections.form.contextUrls")}
            </label>
            <input
              id="context-urls"
              value={contextUrls}
              onChange={(e) => setContextUrls(e.target.value)}
              className={`${INPUT_CLASS} font-mono text-xs`}
            />
          </div>
          {authMode !== "none" && (
            <div>
              <label htmlFor="secret-ref" className="mb-1.5 block text-xs font-medium text-foreground">
                {t("connections.form.secretRef")}
              </label>
              <input
                id="secret-ref"
                value={secretRef}
                onChange={(e) => setSecretRef(e.target.value)}
                placeholder="bearer-env://BROKER_TOKEN_EU"
                className={`${INPUT_CLASS} font-mono text-xs`}
              />
            </div>
          )}
          {vendor === "orion-v2" && (
            <div>
              <label htmlFor="temporal-base-url" className="mb-1.5 block text-xs font-medium text-foreground">
                {t("connections.form.temporalBaseUrl")}
              </label>
              <input
                id="temporal-base-url"
                type="url"
                value={temporalBaseUrl}
                onChange={(e) => setTemporalBaseUrl(e.target.value)}
                placeholder="https://quantumleap.customer.eu"
                className={INPUT_CLASS}
              />
            </div>
          )}
          <div>
            <label htmlFor="webhook-secret-ref" className="mb-1.5 block text-xs font-medium text-foreground">
              {t("connections.form.webhookSecretRef")}
            </label>
            <input
              id="webhook-secret-ref"
              value={webhookSecretRef}
              onChange={(e) => setWebhookSecretRef(e.target.value)}
              placeholder="bearer-env://BROKER_WEBHOOK_TOKEN"
              className={`${INPUT_CLASS} font-mono text-xs`}
            />
          </div>
          <fieldset className="space-y-2 rounded-lg border border-border bg-muted/30 p-3.5">
            <legend className="px-1 text-xs font-medium text-muted-foreground">
              {t("permissions.brokerLegend")}
            </legend>
            <label className="flex items-center gap-2.5 text-xs text-foreground">
              <input
                type="checkbox"
                checked={allowTemporal}
                onChange={(e) => setAllowTemporal(e.target.checked)}
                className="h-4 w-4 rounded border-input-border accent-foreground"
              />
              <span>{t("permissions.broker.allow_temporal")}</span>
            </label>
            <label className="flex items-center gap-2.5 text-xs text-foreground">
              <input
                type="checkbox"
                checked={allowWrites}
                onChange={(e) => setAllowWrites(e.target.checked)}
                className="h-4 w-4 rounded border-input-border accent-foreground"
              />
              <span>{t("permissions.broker.allow_writes")}</span>
            </label>
            <label className="flex items-center gap-2.5 text-xs text-foreground">
              <input
                type="checkbox"
                checked={allowDeletes}
                onChange={(e) => setAllowDeletes(e.target.checked)}
                className="h-4 w-4 rounded border-input-border accent-foreground"
              />
              <span>{t("permissions.broker.allow_deletes")}</span>
            </label>
            <label className="flex items-center gap-2.5 text-xs text-foreground">
              <input
                type="checkbox"
                checked={allowSubscriptionWrites}
                onChange={(e) => setAllowSubscriptionWrites(e.target.checked)}
                className="h-4 w-4 rounded border-input-border accent-foreground"
              />
              <span>{t("permissions.broker.allow_subscription_writes")}</span>
            </label>
          </fieldset>
          <div className="flex items-center gap-3 pt-2">
            <button type="submit" disabled={submitting} className={BUTTON_PRIMARY}>
              {submitting ? t("connections.form.submitting") : t("connections.form.submit")}
            </button>
            <Link to="/connections" className={BUTTON_SECONDARY}>
              {t("connections.form.cancel")}
            </Link>
          </div>
        </form>
      </SurfaceCard>
    </div>
  );
}

export function ConnectionDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { t } = useTranslation();
  const [broker, setBroker] = useState<BrokerConnection | null>(null);
  const [events, setEvents] = useState<BrokerNotificationEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [probing, setProbing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await apiClient.listConnections();
      const found = res.connections.find((c) => c.broker_id === id) ?? null;
      setBroker(found);
      if (found) {
        await apiClient
          .listBrokerEvents(found.broker_id, 10)
          .then((ev) => setEvents(ev.events))
          .catch(() => undefined);
      } else {
        setError(t("connections.empty"));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : t("errors.unexpected"));
    } finally {
      setLoading(false);
    }
  }, [id, t]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return <p className="text-sm text-muted-foreground">{t("app.loading")}</p>;
  }

  if (!broker) {
    return <AlertBanner tone="error">{error ?? t("connections.empty")}</AlertBanner>;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title={broker.display_name}
        subtitle={`${broker.broker_id} · ${broker.vendor} · ${broker.base_url}`}
        actions={<BrokerStatusBadge probeOk={broker.last_probe_ok} />}
      />

      {error && <AlertBanner tone="error">{error}</AlertBanner>}

      <ConnectionTestPanel
        probing={probing}
        lastProbedAt={broker.last_probed_at}
        version={broker.version}
        onTest={async () => {
          setProbing(true);
          setError(null);
          try {
            await apiClient.testConnection(broker.broker_id);
          } catch (err) {
            setError(err instanceof Error ? err.message : t("errors.unexpected"));
          } finally {
            await load();
            setProbing(false);
          }
        }}
      />

      <SurfaceCard className="space-y-3 p-5">
        <h2 className="text-sm font-semibold text-foreground">{t("permissions.brokerLegend")}</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          {(
            [
              ["enabled", broker.enabled],
              ["allow_temporal", broker.allow_temporal ?? true],
              ["allow_writes", broker.allow_writes ?? false],
              ["allow_deletes", broker.allow_deletes ?? false],
              ["allow_subscription_writes", broker.allow_subscription_writes ?? false],
            ] as ReadonlyArray<readonly [keyof BrokerPermissionsPatch, boolean]>
          ).map(([permKey, checked]) => (
            <label
              key={permKey}
              className="flex items-center gap-2.5 rounded-lg border border-border bg-background/60 px-3 py-2 text-xs text-foreground"
            >
              <input
                type="checkbox"
                checked={checked}
                onChange={(e) => {
                  const nextVal = e.target.checked;
                  const previous = broker;
                  setBroker({ ...broker, [permKey]: nextVal });
                  void apiClient
                    .updateBrokerPermissions(broker.broker_id, {
                      [permKey]: nextVal,
                    } as BrokerPermissionsPatch)
                    .then(() => load())
                    .catch((err) => {
                      setBroker(previous);
                      setError(err instanceof Error ? err.message : t("errors.unexpected"));
                    });
                }}
                className="h-4 w-4 rounded border-input-border accent-foreground"
              />
              <span>{t(`permissions.broker.${permKey}`)}</span>
            </label>
          ))}
        </div>
      </SurfaceCard>

      <div className="space-y-3">
        <h2 className="text-sm font-semibold text-foreground">{t("connections.detail.heading")}</h2>
        <BrokerCapabilityTable capabilities={broker.capabilities} />
      </div>

      <div className="space-y-3">
        <h2 className="text-sm font-semibold text-foreground">
          {t("connections.detail.recentEventsHeading")}
        </h2>
        {events.length === 0 ? (
          <SurfaceCard className="p-4 text-xs text-muted-foreground">
            {t("connections.detail.recentEventsEmpty")}
          </SurfaceCard>
        ) : (
          <SurfaceCard className="overflow-hidden">
            <ul className="divide-y divide-border text-xs">
              {events.map((ev) => (
                <li key={ev.event_id} className="flex flex-wrap justify-between gap-2 px-4 py-2.5">
                  <span className="font-mono text-foreground">
                    {ev.entity_ids.join(", ") || ev.event_id}
                  </span>
                  <span className="text-muted-foreground">{ev.notified_at}</span>
                </li>
              ))}
            </ul>
          </SurfaceCard>
        )}
      </div>
    </div>
  );
}

export function ToolsPage() {
  const { t } = useTranslation();
  const [tools, setTools] = useState<ToolInventoryItem[]>([]);

  useEffect(() => {
    void apiClient.listTools().then((res) => setTools(res.tools)).catch(() => undefined);
  }, []);

  return (
    <div className="space-y-5">
      <PageHeader title={t("tools.heading")} subtitle={t("tools.description")} />
      <ToolPermissionTable tools={tools} />
    </div>
  );
}

const INSTALLATION_PERMISSION_KEYS: ReadonlyArray<keyof InstallationPermissions> = [
  "allow_reads",
  "allow_temporal_reads",
  "allow_subscription_reads",
  "allow_webhook_push",
  "allow_entity_writes",
  "allow_entity_deletes",
  "allow_subscription_writes",
  "require_write_confirmation",
  "require_write_scope",
];

export function AccessPage({
  auth,
  onPermissionsUpdated,
}: {
  readonly auth: AuthMeResponse;
  readonly onPermissionsUpdated?: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [perms, setPerms] = useState<InstallationPermissions | null>(null);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [permError, setPermError] = useState<string | null>(null);
  const [approvals, setApprovals] = useState<WriteApprovalItem[]>([]);
  const [decidingId, setDecidingId] = useState<string | null>(null);

  const loadAccessState = useCallback(async () => {
    await Promise.all([
      apiClient
        .getPermissions()
        .then((res) => setPerms(res.permissions))
        .catch(() => undefined),
      apiClient
        .listApprovals()
        .then((res) => setApprovals(res.approvals))
        .catch(() => undefined),
    ]);
  }, []);

  useEffect(() => {
    void loadAccessState();
  }, [loadAccessState, auth.installation_id]);

  const handleApprovalDecision = async (approvalId: string, approve: boolean) => {
    setDecidingId(approvalId);
    setPermError(null);
    try {
      if (approve) {
        await apiClient.approveWriteRequest(approvalId);
      } else {
        await apiClient.rejectWriteRequest(approvalId);
      }
      await loadAccessState();
    } catch (err) {
      setPermError(err instanceof Error ? err.message : t("errors.unexpected"));
    } finally {
      setDecidingId(null);
    }
  };

  const handleToggle = async (key: keyof InstallationPermissions, nextVal: boolean) => {
    const previous = perms;
    setSavingKey(key);
    setPermError(null);
    if (perms) {
      setPerms({ ...perms, [key]: nextVal });
    }
    try {
      const updated = await apiClient.updatePermissions({ [key]: nextVal });
      setPerms(updated.permissions);
      if (onPermissionsUpdated) {
        await onPermissionsUpdated();
      }
    } catch (err) {
      setPerms(previous);
      setPermError(err instanceof Error ? err.message : t("errors.unexpected"));
    } finally {
      setSavingKey(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader title={t("access.heading")} subtitle={t("access.boundaryNote")} />

      <SurfaceCard className="p-5">
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-xs font-medium text-muted-foreground">{t("access.subject")}</dt>
            <dd className="mt-1 truncate font-mono text-xs text-foreground">{auth.subject ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-muted-foreground">{t("access.installation")}</dt>
            <dd className="mt-1 truncate font-mono text-xs text-foreground">{auth.installation_id ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-muted-foreground">{t("access.issuer")}</dt>
            <dd className="mt-1 truncate font-mono text-xs text-muted-foreground">{auth.issuer ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-muted-foreground">{t("access.roles")}</dt>
            <dd className="mt-1 font-mono text-xs text-foreground">
              {auth.roles && auth.roles.length > 0 ? auth.roles.join(", ") : "reader"}
            </dd>
          </div>
        </dl>
      </SurfaceCard>

      {permError && <AlertBanner tone="error">{permError}</AlertBanner>}

      <SurfaceCard className="space-y-4 p-5">
        <div>
          <h2 className="text-sm font-semibold text-foreground">
            {t("permissions.installationHeading")}
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">{t("permissions.installationHelp")}</p>
        </div>
        {perms && (
          <div className="grid gap-2.5 sm:grid-cols-2">
            {INSTALLATION_PERMISSION_KEYS.map((key) => (
              <label
                key={key}
                className="flex items-start gap-2.5 rounded-lg border border-border bg-background/60 px-3 py-2.5 text-xs text-foreground"
              >
                <input
                  type="checkbox"
                  disabled={savingKey === key}
                  checked={perms[key]}
                  onChange={(e) => void handleToggle(key, e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-input-border accent-foreground"
                />
                <span>{t(`permissions.keys.${key}`)}</span>
              </label>
            ))}
          </div>
        )}
      </SurfaceCard>

      <SurfaceCard className="space-y-3 p-5">
        <div>
          <h2 className="text-sm font-semibold text-foreground">{t("approvals.heading")}</h2>
          <p className="mt-1 text-xs text-muted-foreground">{t("approvals.help")}</p>
        </div>
        {approvals.length === 0 ? (
          <p className="text-xs text-muted-foreground">{t("approvals.empty")}</p>
        ) : (
          <div className="space-y-3">
            {approvals.map((item) => (
              <ApprovalHandoffCard
                key={item.approval_id}
                item={item}
                busy={decidingId === item.approval_id}
                approveLabel={t("approvals.approve")}
                rejectLabel={t("approvals.reject")}
                onApprove={(id) => void handleApprovalDecision(id, true)}
                onReject={(id) => void handleApprovalDecision(id, false)}
              />
            ))}
          </div>
        )}
      </SurfaceCard>
    </div>
  );
}

export function AuditPage() {
  const { t } = useTranslation();
  const [events, setEvents] = useState<AuditEventItem[]>([]);

  useEffect(() => {
    void apiClient.listAudit().then((res) => setEvents(res.events)).catch(() => undefined);
  }, []);

  return (
    <div className="space-y-5">
      <PageHeader title={t("audit.heading")} subtitle={t("audit.retentionNote")} />
      <AuditEventTable events={events} />
    </div>
  );
}

export function SettingsPage({
  onLocaleSync,
}: {
  readonly onLocaleSync: (locale: string) => Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const { preference, setPreference } = useTheme();
  const active = normalizeEuLocale(i18n.language);
  const descriptor = EU_LOCALES.find((l) => l.code === active);

  const themeOptions: ReadonlyArray<{ value: ThemePreference; labelKey: string }> = [
    { value: "light", labelKey: "theme.light" },
    { value: "dark", labelKey: "theme.dark" },
    { value: "system", labelKey: "theme.system" },
  ];

  return (
    <div className="space-y-6">
      <PageHeader title={t("settings.heading")} />

      <div className="grid gap-6 lg:grid-cols-2">
        <SurfaceCard className="space-y-4 p-5">
          <div className="space-y-1">
            <h2 className="text-sm font-semibold text-foreground">{t("theme.heading")}</h2>
            <p className="text-xs text-muted-foreground">{t("theme.help")}</p>
          </div>
          <div className="inline-flex rounded-lg border border-border bg-muted/60 p-1">
            {themeOptions.map((opt) => {
              const selected = preference === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setPreference(opt.value)}
                  className={`rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                    selected
                      ? "bg-card text-foreground shadow-2xs"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {t(opt.labelKey)}
                </button>
              );
            })}
          </div>
        </SurfaceCard>

        <SurfaceCard className="space-y-3 p-5">
          <h2 className="text-sm font-semibold text-foreground">{t("settings.languageLabel")}</h2>
          <LocaleSwitcher onLocaleSync={onLocaleSync} />
          <p className="text-xs leading-relaxed text-muted-foreground">
            {t("settings.languageHelp")}
          </p>
          {descriptor && !descriptor.verifiedP0 && (
            <AlertBanner tone="warning">
              {t("settings.fallbackNotice", { lang: `${descriptor.nativeName} (${descriptor.code})` })}
            </AlertBanner>
          )}
        </SurfaceCard>
      </div>
    </div>
  );
}

export function DocsPage({ auth }: { readonly auth: AuthMeResponse }) {
  const { t } = useTranslation();
  const clientConfigJson = JSON.stringify(
    {
      mcpServers: {
        contextbridge: {
          url: auth.mcp_endpoint,
          transport: "streamable_http",
          auth: { type: "oauth2", scopes: ["ngsi:read", "sdm:read"] },
        },
      },
    },
    null,
    2,
  );

  return (
    <div className="space-y-5">
      <PageHeader title={t("docs.heading")} subtitle={t("docs.streamableHttpHelp")} />
      <SurfaceCard className="overflow-x-auto p-5">
        <pre className="font-mono text-xs text-foreground">{clientConfigJson}</pre>
      </SurfaceCard>
      <SurfaceCard className="p-4 text-xs text-muted-foreground">
        {t("docs.euComplianceNote")}
      </SurfaceCard>
    </div>
  );
}
