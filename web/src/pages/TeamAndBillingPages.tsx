import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";

import {
  apiClient,
  type AuthMeResponse,
  type BillingSummaryResponse,
  type OrganizationGroupItem,
  type OrganizationInvitationItem,
  type OrganizationMemberItem,
  type UsageSummaryResponse,
} from "../api/client";
import { UsageQuotaMeter } from "../components/affect/UsageQuotaMeter";
import {
  AlertBanner,
  BUTTON_PRIMARY,
  BUTTON_SECONDARY,
  INPUT_CLASS,
  PageHeader,
  SELECT_CLASS,
  SurfaceCard,
} from "../components/ui/Surface";
import { formatInteger } from "../i18n";
import { SENSIFAI_CONTACT_URL } from "../lib/links";

const ORG_ROLES = ["owner", "admin", "approver", "operator", "viewer"] as const;
type TeamTab = "members" | "workspaces" | "groups";

export function TeamPage({
  auth,
  onContextChanged,
}: {
  readonly auth: AuthMeResponse;
  readonly onContextChanged: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [tab, setTab] = useState<TeamTab>("members");
  const activeOrgId = auth.active_org_id ?? auth.orgs?.[0]?.org_id ?? "";
  const [selectedOrgId, setSelectedOrgId] = useState<string>(activeOrgId);
  const [members, setMembers] = useState<OrganizationMemberItem[]>([]);
  const [invitations, setInvitations] = useState<OrganizationInvitationItem[]>([]);
  const [groups, setGroups] = useState<OrganizationGroupItem[]>([]);
  const [newOrgSlug, setNewOrgSlug] = useState("");
  const [newOrgName, setNewOrgName] = useState("");
  const [newWsSlug, setNewWsSlug] = useState("");
  const [newWsName, setNewWsName] = useState("");
  const [newWsEnv, setNewWsEnv] = useState("production");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("operator");
  const [latestInviteUrl, setLatestInviteUrl] = useState<string | null>(null);
  const [groupName, setGroupName] = useState("");
  const [groupBrokers, setGroupBrokers] = useState("");
  const [groupTenants, setGroupTenants] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (activeOrgId && !selectedOrgId) {
      setSelectedOrgId(activeOrgId);
    }
  }, [activeOrgId, selectedOrgId]);

  const targetOrgId = selectedOrgId || activeOrgId;

  const loadOrgDetails = useCallback(async () => {
    if (!targetOrgId) return;
    await Promise.all([
      apiClient
        .listMembers(targetOrgId)
        .then((res) => setMembers(res.members))
        .catch(() => undefined),
      apiClient
        .listInvitations(targetOrgId)
        .then((res) => setInvitations(res.invitations))
        .catch(() => setInvitations([])),
      apiClient
        .listGroups(targetOrgId)
        .then((res) => setGroups(res.groups))
        .catch(() => setGroups([])),
    ]);
  }, [targetOrgId]);

  useEffect(() => {
    void loadOrgDetails();
  }, [loadOrgDetails]);

  const activeOrg = auth.orgs?.find((o) => o.org_id === targetOrgId) ?? auth.orgs?.[0];

  const handleCreateOrg = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const created = await apiClient.createOrg({ slug: newOrgSlug, display_name: newOrgName });
      setNewOrgSlug("");
      setNewOrgName("");
      setSelectedOrgId(created.org_id);
      await onContextChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("errors.unexpected"));
    }
  };

  const handleCreateWorkspace = async (e: FormEvent) => {
    e.preventDefault();
    if (!targetOrgId) return;
    setError(null);
    try {
      await apiClient.createWorkspace(targetOrgId, {
        slug: newWsSlug,
        display_name: newWsName,
        environment: newWsEnv,
      });
      setNewWsSlug("");
      setNewWsName("");
      await onContextChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("errors.unexpected"));
    }
  };

  const handleInvite = async (e: FormEvent) => {
    e.preventDefault();
    if (!targetOrgId) return;
    setError(null);
    setLatestInviteUrl(null);
    try {
      const created = await apiClient.createInvitation(targetOrgId, {
        email: inviteEmail,
        role: inviteRole,
      });
      setLatestInviteUrl(created.invite_url);
      setInviteEmail("");
      await loadOrgDetails();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("errors.unexpected"));
    }
  };

  const handleCreateGroup = async (e: FormEvent) => {
    e.preventDefault();
    if (!targetOrgId) return;
    setError(null);
    try {
      await apiClient.upsertGroup(targetOrgId, {
        name: groupName,
        allowed_broker_ids: groupBrokers.split(",").map((s) => s.trim()).filter(Boolean),
        allowed_tenants: groupTenants.split(",").map((s) => s.trim()).filter(Boolean),
      });
      setGroupName("");
      setGroupBrokers("");
      setGroupTenants("");
      await loadOrgDetails();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("errors.unexpected"));
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("team.heading")}
        actions={
          auth.orgs && auth.orgs.length > 0 ? (
            <div className="flex items-center gap-2">
              <label htmlFor="team-org-select" className="text-xs font-medium text-muted-foreground">
                {t("team.orgLabel")}
              </label>
              <select
                id="team-org-select"
                value={targetOrgId}
                onChange={(e) => setSelectedOrgId(e.target.value)}
                className={SELECT_CLASS}
              >
                {auth.orgs.map((o) => (
                  <option key={o.org_id} value={o.org_id}>
                    {o.display_name} ({o.role})
                  </option>
                ))}
              </select>
            </div>
          ) : undefined
        }
      />

      {error && <AlertBanner tone="error">{error}</AlertBanner>}

      {/* Launch UI Segmented Navigation for clean focus */}
      <div className="inline-flex flex-wrap rounded-lg border border-border bg-muted/60 p-1">
        {(
          [
            { id: "members", label: t("team.membersHeading") },
            { id: "workspaces", label: t("team.workspacesHeading") },
            { id: "groups", label: t("team.groupsHeading") },
          ] as const
        ).map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setTab(item.id)}
            className={`rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
              tab === item.id
                ? "bg-card text-foreground shadow-2xs"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === "members" && (
        <div className="grid gap-6 lg:grid-cols-12">
          <SurfaceCard className="space-y-4 overflow-hidden p-5 lg:col-span-7">
            <h2 className="text-sm font-semibold text-foreground">{t("team.membersHeading")}</h2>
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-border text-xs">
                <thead className="bg-muted/60 text-left text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2 font-medium">Subject</th>
                    <th className="px-3 py-2 font-medium">Email</th>
                    <th className="px-3 py-2 font-medium">Role</th>
                    <th className="px-3 py-2 font-medium">Status</th>
                    <th className="px-3 py-2 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {members.map((m) => (
                    <tr key={m.external_subject} className="hover:bg-muted/30">
                      <td className="px-3 py-2 font-mono text-foreground">{m.external_subject}</td>
                      <td className="px-3 py-2 text-muted-foreground">{m.email ?? "—"}</td>
                      <td className="px-3 py-2">
                        <select
                          aria-label={`Role for ${m.external_subject}`}
                          value={m.role}
                          onChange={(e) =>
                            void apiClient
                              .updateMemberRole(targetOrgId, m.external_subject, e.target.value)
                              .then(() => loadOrgDetails())
                              .catch((err) =>
                                setError(err instanceof Error ? err.message : t("errors.unexpected")),
                              )
                          }
                          className={SELECT_CLASS}
                        >
                          {ORG_ROLES.map((r) => (
                            <option key={r} value={r}>
                              {r}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="px-3 py-2 uppercase text-muted-foreground">{m.status}</td>
                      <td className="px-3 py-2 text-right">
                        <button
                          type="button"
                          onClick={() =>
                            void apiClient
                              .removeMember(targetOrgId, m.external_subject)
                              .then(() => loadOrgDetails())
                              .catch((err) =>
                                setError(err instanceof Error ? err.message : t("errors.unexpected")),
                              )
                          }
                          className="text-rose-700 hover:underline dark:text-rose-400"
                        >
                          Remove
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </SurfaceCard>

          <SurfaceCard className="space-y-4 p-5 lg:col-span-5">
            <h2 className="text-sm font-semibold text-foreground">{t("team.inviteHeading")}</h2>
            <form onSubmit={(e) => void handleInvite(e)} className="space-y-3">
              <div>
                <label htmlFor="team-invite-email" className="mb-1.5 block text-xs font-medium text-foreground">
                  {t("team.inviteEmail")}
                </label>
                <input
                  id="team-invite-email"
                  type="email"
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="teammate@company.eu"
                  className={INPUT_CLASS}
                />
              </div>
              <div className="flex flex-wrap gap-2">
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value)}
                  aria-label={t("team.inviteRole")}
                  className={SELECT_CLASS}
                >
                  {ORG_ROLES.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
                <button type="submit" className={BUTTON_PRIMARY}>
                  {t("team.inviteSubmit")}
                </button>
              </div>
              {latestInviteUrl && (
                <AlertBanner tone="success">
                  <div className="font-semibold">{t("team.inviteLinkReady")}</div>
                  <code className="mt-1 block break-all font-mono">{latestInviteUrl}</code>
                </AlertBanner>
              )}
            </form>

            {invitations.length > 0 && (
              <ul className="divide-y divide-border border-t border-border pt-3 text-xs">
                {invitations.map((inv) => (
                  <li key={inv.invite_id} className="flex items-center justify-between py-2">
                    <span className="text-foreground">
                      {inv.email} · <span className="font-mono">{inv.role}</span> ·{" "}
                      <span className="uppercase text-muted-foreground">{inv.status}</span>
                    </span>
                    {inv.status === "pending" && (
                      <button
                        type="button"
                        onClick={() =>
                          void apiClient
                            .revokeInvitation(targetOrgId, inv.invite_id)
                            .then(() => loadOrgDetails())
                        }
                        className="text-rose-700 hover:underline dark:text-rose-400"
                      >
                        Revoke
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </SurfaceCard>
        </div>
      )}

      {tab === "workspaces" && (
        <div className="grid gap-6 lg:grid-cols-2">
          <SurfaceCard className="space-y-4 p-5">
            <h2 className="text-sm font-semibold text-foreground">{t("team.workspacesHeading")}</h2>
            <ul className="divide-y divide-border text-xs">
              {(activeOrg?.workspaces ?? []).map((ws) => (
                <li key={ws.installation_id} className="flex items-center justify-between py-2.5">
                  <div>
                    <span className="font-medium text-foreground">{ws.display_name}</span>
                    <span className="ml-2 font-mono text-muted-foreground">{ws.installation_id}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="rounded-full border border-border bg-muted px-2 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">
                      {ws.environment}
                    </span>
                    {auth.installation_id !== ws.installation_id ? (
                      <button
                        type="button"
                        onClick={() =>
                          void apiClient
                            .switchContext(targetOrgId, ws.installation_id)
                            .then(() => onContextChanged())
                        }
                        className={`${BUTTON_SECONDARY} px-2.5 py-1 text-[11px]`}
                      >
                        Switch
                      </button>
                    ) : (
                      <span className="text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                        Active
                      </span>
                    )}
                  </div>
                </li>
              ))}
            </ul>

            <form onSubmit={(e) => void handleCreateWorkspace(e)} className="space-y-2.5 border-t border-border pt-4">
              <h3 className="text-xs font-semibold text-muted-foreground">{t("team.createWorkspaceHeading")}</h3>
              <div className="grid gap-2 sm:grid-cols-3">
                <input
                  type="text"
                  required
                  placeholder="staging"
                  value={newWsSlug}
                  onChange={(e) => setNewWsSlug(e.target.value)}
                  aria-label="Workspace slug"
                  className={INPUT_CLASS}
                />
                <input
                  type="text"
                  required
                  placeholder="Staging Twin"
                  value={newWsName}
                  onChange={(e) => setNewWsName(e.target.value)}
                  aria-label="Workspace display name"
                  className={INPUT_CLASS}
                />
                <select
                  value={newWsEnv}
                  onChange={(e) => setNewWsEnv(e.target.value)}
                  aria-label={t("team.workspaceEnvLabel")}
                  className={SELECT_CLASS}
                >
                  <option value="production">production</option>
                  <option value="staging">staging</option>
                  <option value="sandbox">sandbox</option>
                </select>
              </div>
              <button type="submit" className={BUTTON_PRIMARY}>
                {t("team.createWorkspaceBtn")}
              </button>
            </form>
          </SurfaceCard>

          <SurfaceCard className="space-y-4 p-5">
            <h2 className="text-sm font-semibold text-foreground">{t("team.createOrgHeading")}</h2>
            <form onSubmit={(e) => void handleCreateOrg(e)} className="space-y-3">
              <input
                type="text"
                required
                placeholder={t("team.orgNamePlaceholder")}
                value={newOrgName}
                onChange={(e) => setNewOrgName(e.target.value)}
                aria-label={t("team.orgNamePlaceholder")}
                className={INPUT_CLASS}
              />
              <input
                type="text"
                required
                placeholder={t("team.orgSlugPlaceholder")}
                value={newOrgSlug}
                onChange={(e) => setNewOrgSlug(e.target.value)}
                aria-label={t("team.orgSlugPlaceholder")}
                className={`${INPUT_CLASS} font-mono text-xs`}
              />
              <button type="submit" className={BUTTON_PRIMARY}>
                {t("team.createOrgBtn")}
              </button>
            </form>
          </SurfaceCard>
        </div>
      )}

      {tab === "groups" && (
        <SurfaceCard className="space-y-4 p-5">
          <h2 className="text-sm font-semibold text-foreground">{t("team.groupsHeading")}</h2>
          <form onSubmit={(e) => void handleCreateGroup(e)} className="grid gap-2.5 sm:grid-cols-4">
            <input
              type="text"
              required
              placeholder="Plant Berlin Ops"
              value={groupName}
              onChange={(e) => setGroupName(e.target.value)}
              aria-label="Group name"
              className={INPUT_CLASS}
            />
            <input
              type="text"
              placeholder="broker-1, broker-2"
              value={groupBrokers}
              onChange={(e) => setGroupBrokers(e.target.value)}
              aria-label="Allowed broker IDs"
              className={`${INPUT_CLASS} font-mono text-xs`}
            />
            <input
              type="text"
              placeholder="tenant-eu"
              value={groupTenants}
              onChange={(e) => setGroupTenants(e.target.value)}
              aria-label="Allowed tenants"
              className={`${INPUT_CLASS} font-mono text-xs`}
            />
            <button type="submit" className={BUTTON_PRIMARY}>
              Save Group
            </button>
          </form>
          {groups.length > 0 && (
            <ul className="divide-y divide-border text-xs">
              {groups.map((g) => (
                <li key={g.group_id} className="flex justify-between py-2.5">
                  <span className="font-semibold text-foreground">{g.name}</span>
                  <span className="font-mono text-muted-foreground">
                    brokers=[{g.allowed_broker_ids.join(",")}] tenants=[{g.allowed_tenants.join(",")}]
                  </span>
                </li>
              ))}
            </ul>
          )}
        </SurfaceCard>
      )}
    </div>
  );
}

export function InviteAcceptPage({
  auth,
  onAccepted,
}: {
  readonly auth: AuthMeResponse;
  readonly onAccepted: () => Promise<void>;
}) {
  const { token } = useParams<{ token: string }>();
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleAccept = async () => {
    if (!token) return;
    setError(null);
    try {
      const res = await apiClient.acceptInvitation(token);
      setStatus(`Joined organization ${res.org_id} (${res.role})`);
      await onAccepted();
      navigate("/team");
    } catch (err) {
      setError(err instanceof Error ? err.message : t("errors.unexpected"));
    }
  };

  return (
    <SurfaceCard className="mx-auto max-w-lg space-y-4 p-6">
      <h1 className="text-lg font-semibold text-foreground">{t("team.acceptTitle")}</h1>
      {error && <AlertBanner tone="error">{error}</AlertBanner>}
      {status && <AlertBanner tone="success">{status}</AlertBanner>}
      {!auth.authenticated ? (
        <div className="space-y-3">
          <p className="text-xs text-muted-foreground">{t("app.signInTitle")}</p>
          {auth.login_url && (
            <a href={auth.login_url} className={BUTTON_PRIMARY}>
              {t("app.signInButton")}
            </a>
          )}
        </div>
      ) : (
        <div className="flex items-center gap-3">
          <button type="button" onClick={() => void handleAccept()} className={BUTTON_PRIMARY}>
            {t("team.acceptButton")}
          </button>
          <Link to="/" className={BUTTON_SECONDARY}>
            {t("nav.overview")}
          </Link>
        </div>
      )}
    </SurfaceCard>
  );
}

// Community edition audit retention (days). Mirrors the backend Community plan limits.
const COMMUNITY_AUDIT_RETENTION_DAYS = 30;

export function PlanUsagePage() {
  const { t, i18n } = useTranslation();
  const [usage, setUsage] = useState<UsageSummaryResponse | null>(null);
  const [billing, setBilling] = useState<BillingSummaryResponse | null>(null);

  useEffect(() => {
    void apiClient.getUsage().then(setUsage).catch(() => undefined);
    void apiClient.getBillingSummary().then(setBilling).catch(() => undefined);
  }, []);

  const isCommunity = !billing || billing.edition !== "business";

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("plan.heading")}
        actions={
          billing ? (
            <span className="rounded-full border border-border bg-muted px-3 py-1 font-mono text-xs font-semibold uppercase text-foreground">
              {billing.plan_name}
            </span>
          ) : undefined
        }
      />

      {isCommunity && (
        <SurfaceCard className="flex flex-col gap-3 p-5 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-foreground">{t("editions.consoleHeading")}</h2>
            <p className="mt-1 max-w-2xl text-xs leading-relaxed text-muted-foreground">
              {t("editions.consoleBody")}
            </p>
          </div>
          <a
            href={billing?.upgrade_url ?? SENSIFAI_CONTACT_URL}
            target="_blank"
            rel="noreferrer"
            className={`${BUTTON_PRIMARY} shrink-0`}
          >
            {t("editions.contactCta")}
          </a>
        </SurfaceCard>
      )}

      {billing && (
        <SurfaceCard className="space-y-4 p-5">
          <div>
            <h2 className="text-sm font-semibold text-foreground">
              {isCommunity ? t("plan.limitsHeading") : t("plan.limitsHeadingGeneric")}
            </h2>
            <p className="mt-1 text-xs text-muted-foreground">{t("plan.limitsHelp")}</p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <UsageQuotaMeter label={t("plan.orgs")} used={billing.quotas.orgs.used} limit={billing.quotas.orgs.limit} />
            <UsageQuotaMeter label={t("plan.workspaces")} used={billing.quotas.workspaces.used} limit={billing.quotas.workspaces.limit} />
            <UsageQuotaMeter label={t("plan.seats")} used={billing.quotas.seats.used} limit={billing.quotas.seats.limit} />
            <UsageQuotaMeter label={t("plan.brokers")} used={billing.quotas.brokers.used} limit={billing.quotas.brokers.limit} />
            <UsageQuotaMeter label={t("plan.iotAgents")} used={billing.quotas.iot_agents.used} limit={billing.quotas.iot_agents.limit} />
            <UsageQuotaMeter label={t("plan.monthlyCalls")} used={billing.quotas.monthly_calls.used} limit={billing.quotas.monthly_calls.limit} />
          </div>
          {isCommunity && (
            <p className="text-xs text-muted-foreground">
              <span className="font-medium text-foreground">{t("plan.auditRetention")}:</span>{" "}
              {t("plan.auditRetentionValue", { days: COMMUNITY_AUDIT_RETENTION_DAYS })}
            </p>
          )}
        </SurfaceCard>
      )}

      <SurfaceCard className="p-5">
        <h2 className="text-sm font-semibold text-foreground">{t("plan.usageHeading")}</h2>
        <dl className="mt-4">
          <dt className="text-xs font-medium text-muted-foreground">{t("plan.totalCalls")}</dt>
          <dd className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
            {formatInteger(usage?.total_quantity ?? 0, i18n.language)}
          </dd>
        </dl>
      </SurfaceCard>
    </div>
  );
}
