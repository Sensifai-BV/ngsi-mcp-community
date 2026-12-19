export type BrokerVendor = "orion-ld" | "stellio" | "scorpio" | "orion-v2";
export type BrokerAuthMode = "none" | "static_header" | "client_credentials" | "token_exchange";
export type CapabilitySupport =
  | "SUPPORTED"
  | "PARTIAL"
  | "UNSUPPORTED"
  | "NOT_TESTED"
  | "VERSION_DEPENDENT";

export interface BrokerCapabilities {
  readonly spec_level: string;
  readonly concise_option: CapabilitySupport;
  readonly key_values_option: CapabilitySupport;
  readonly pick_omit: CapabilitySupport;
  readonly geo_queries: CapabilitySupport;
  readonly scope_q: CapabilitySupport;
  readonly language_property: CapabilitySupport;
  readonly json_property: CapabilitySupport;
  readonly temporal_api: CapabilitySupport;
  readonly subscriptions_api: CapabilitySupport;
  readonly list_attributes: CapabilitySupport;
  readonly count_header: CapabilitySupport;
  readonly source_identity: CapabilitySupport;
  readonly max_limit: number;
}

export interface BrokerConnection {
  readonly broker_id: string;
  readonly display_name: string;
  readonly vendor: BrokerVendor;
  readonly base_url: string;
  readonly allowed_tenants: readonly string[];
  readonly allowed_context_urls: readonly string[];
  readonly auth_mode: BrokerAuthMode;
  readonly allow_writes?: boolean;
  readonly allow_deletes?: boolean;
  readonly allow_subscription_writes?: boolean;
  readonly allow_temporal?: boolean;
  readonly temporal_base_url?: string | null;
  readonly enabled: boolean;
  readonly version: string | null;
  readonly last_probed_at: string | null;
  readonly last_probe_ok: boolean | null;
  readonly capabilities: BrokerCapabilities;
}

export interface CreateBrokerInput {
  readonly broker_id: string;
  readonly display_name: string;
  readonly vendor: BrokerVendor;
  readonly base_url: string;
  readonly allowed_tenants: readonly string[];
  readonly allowed_context_urls: readonly string[];
  readonly auth_mode: BrokerAuthMode;
  readonly secret_ref: string | null;
  readonly allow_writes?: boolean;
  readonly allow_deletes?: boolean;
  readonly allow_subscription_writes?: boolean;
  readonly allow_temporal?: boolean;
  readonly temporal_base_url?: string | null;
  readonly webhook_secret_ref?: string | null;
}

export interface InstallationPermissions {
  readonly allow_reads: boolean;
  readonly allow_temporal_reads: boolean;
  readonly allow_subscription_reads: boolean;
  readonly allow_webhook_push: boolean;
  readonly allow_entity_writes: boolean;
  readonly allow_entity_deletes: boolean;
  readonly allow_subscription_writes: boolean;
  readonly require_write_confirmation: boolean;
  readonly require_write_scope: boolean;
}

export interface BrokerPermissionsPatch {
  readonly enabled?: boolean;
  readonly allow_writes?: boolean;
  readonly allow_deletes?: boolean;
  readonly allow_subscription_writes?: boolean;
  readonly allow_temporal?: boolean;
}

export interface WriteApprovalItem {
  readonly approval_id: string;
  readonly installation_id: string;
  readonly requester_subject: string;
  readonly broker_id: string;
  readonly tenant: string | null;
  readonly operation_type: string;
  readonly target_id: string;
  readonly payload_sha256: string;
  readonly summary: string;
  readonly status: "pending" | "approved" | "rejected" | "consumed" | "expired";
  readonly expires_at: string;
  readonly created_at: string;
  readonly approver_subject: string | null;
  readonly approved_at: string | null;
  readonly consumed_at: string | null;
  readonly decision_note: string | null;
}

export interface BrokerNotificationEventItem {
  readonly event_id: string;
  readonly broker_id: string;
  readonly tenant: string | null;
  readonly subscription_id: string | null;
  readonly notified_at: string;
  readonly received_at: string;
  readonly entity_ids: readonly string[];
  readonly entity_types: readonly string[];
}

export interface WorkspaceSummary {
  readonly installation_id: string;
  readonly slug: string;
  readonly display_name: string;
  readonly environment: string;
}

export interface OrganizationSummary {
  readonly org_id: string;
  readonly slug: string;
  readonly display_name: string;
  readonly role: string;
  readonly workspaces: readonly WorkspaceSummary[];
}

export interface OrganizationMemberItem {
  readonly external_subject: string;
  readonly email: string | null;
  readonly display_name: string | null;
  readonly role: string;
  readonly status: string;
  readonly joined_at: string | null;
}

export interface OrganizationInvitationItem {
  readonly invite_id: string;
  readonly email: string;
  readonly role: string;
  readonly status: string;
  readonly expires_at: string | null;
  readonly created_at: string | null;
}

export interface OrganizationGroupItem {
  readonly group_id: string;
  readonly name: string;
  readonly allowed_broker_ids: readonly string[];
  readonly allowed_tenants: readonly string[];
}

export interface BillingQuotaMetric {
  readonly used: number;
  readonly limit: number | null;
}

export interface BillingSummaryResponse {
  readonly org_id: string;
  readonly billing_subject_id: string;
  readonly plan_tier: string;
  readonly plan_name: string;
  readonly edition?: "community" | "business";
  readonly upgrade_url?: string;
  readonly quotas: {
    readonly orgs: BillingQuotaMetric;
    readonly workspaces: BillingQuotaMetric;
    readonly seats: BillingQuotaMetric;
    readonly brokers: BillingQuotaMetric;
    readonly iot_agents: BillingQuotaMetric;
    readonly monthly_calls: BillingQuotaMetric;
  };
  readonly features: Record<string, boolean>;
}

export interface AuthMeResponse {
  readonly authenticated: boolean;
  readonly oidc_configured?: boolean;
  readonly login_url?: string | null;
  readonly subject?: string;
  readonly issuer?: string;
  readonly installation_id?: string;
  readonly active_org_id?: string;
  readonly org_name?: string | null;
  readonly plan_tier?: string;
  readonly edition?: "community" | "business";
  readonly upgrade_url?: string;
  readonly orgs?: readonly OrganizationSummary[];
  readonly locale?: string;
  readonly email?: string | null;
  readonly display_name?: string | null;
  readonly roles?: readonly string[];
  readonly read_only_mode: boolean;
  readonly mcp_endpoint: string;
}

export interface ToolInventoryItem {
  readonly name: string;
  readonly mode: string;
  readonly scope: string;
  readonly enabled?: boolean;
}

export interface UsageSummaryResponse {
  readonly subject: string;
  readonly unit: string;
  readonly pending_count: number;
  readonly sent_count: number;
  readonly total_quantity: number;
}

export interface AuditEventItem {
  readonly occurred_at: string;
  readonly subject: string | null;
  readonly client_id: string | null;
  readonly action: string;
  readonly broker_id: string | null;
  readonly tenant: string | null;
  readonly decision: string;
  readonly error_code: string | null;
  readonly latency_ms: number | null;
}

export class ApiError extends Error {
  public readonly status: number;
  public readonly code: string;

  public constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Accept", "application/json");
  if (init?.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  const resp = await fetch(url, {
    ...init,
    headers,
    credentials: "same-origin",
  });
  if (!resp.ok) {
    let code = "HTTP_ERROR";
    let msg = `Request failed (${resp.status})`;
    try {
      const data = (await resp.json()) as { error?: { code?: string; message?: string } };
      if (data.error?.code) code = data.error.code;
      if (data.error?.message) msg = data.error.message;
    } catch {
      // keep default error message
    }
    throw new ApiError(resp.status, code, msg);
  }
  return (await resp.json()) as T;
}

export const apiClient = {
  getAuthMe: (): Promise<AuthMeResponse> => requestJson<AuthMeResponse>("/api/v1/auth/me"),
  logout: (): Promise<{ logged_out: boolean; end_session_url: string | null }> =>
    requestJson("/api/v1/auth/logout", { method: "POST" }),
  setLocale: (locale: string): Promise<{ locale: string }> =>
    requestJson("/api/v1/settings/locale", {
      method: "POST",
      body: JSON.stringify({ locale }),
    }),
  listConnections: (): Promise<{ connections: BrokerConnection[] }> =>
    requestJson("/api/v1/connections"),
  createConnection: (payload: CreateBrokerInput): Promise<{ broker_id: string; version: string | null; last_probe_ok: boolean | null }> =>
    requestJson("/api/v1/connections", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  testConnection: (
    brokerId: string,
  ): Promise<{
    broker_id: string;
    vendor: BrokerVendor;
    version: string | null;
    last_probe_ok: boolean | null;
    last_probed_at: string | null;
    capabilities: BrokerCapabilities;
  }> => requestJson(`/api/v1/connections/${encodeURIComponent(brokerId)}/test`, { method: "POST" }),
  listTools: (): Promise<{
    read_only_mode: boolean;
    mcp_endpoint: string;
    tools: ToolInventoryItem[];
  }> => requestJson("/api/v1/tools"),
  getUsage: (): Promise<UsageSummaryResponse> => requestJson("/api/v1/usage"),
  listAudit: (limit = 50): Promise<{ events: AuditEventItem[] }> =>
    requestJson(`/api/v1/audit?limit=${limit}`),
  listBrokerEvents: (
    brokerId: string,
    limit = 10,
  ): Promise<{ events: BrokerNotificationEventItem[] }> =>
    requestJson(`/api/v1/events?broker_id=${encodeURIComponent(brokerId)}&limit=${limit}`),
  getPermissions: (): Promise<{
    installation_id: string;
    read_only_mode: boolean;
    permissions: InstallationPermissions;
  }> => requestJson("/api/v1/permissions"),
  updatePermissions: (
    patch: Partial<InstallationPermissions>,
  ): Promise<{
    installation_id: string;
    read_only_mode: boolean;
    permissions: InstallationPermissions;
  }> =>
    requestJson("/api/v1/permissions", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  updateBrokerPermissions: (
    brokerId: string,
    patch: BrokerPermissionsPatch,
  ): Promise<{
    broker_id: string;
    enabled: boolean;
    allow_writes: boolean;
    allow_deletes: boolean;
    allow_subscription_writes: boolean;
    allow_temporal: boolean;
  }> =>
    requestJson(`/api/v1/connections/${encodeURIComponent(brokerId)}/permissions`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  listApprovals: (): Promise<{ approvals: WriteApprovalItem[] }> =>
    requestJson("/api/v1/approvals"),
  approveWriteRequest: (
    approvalId: string,
    decisionNote?: string,
  ): Promise<{ approval: WriteApprovalItem }> =>
    requestJson(`/api/v1/approvals/${encodeURIComponent(approvalId)}/approve`, {
      method: "POST",
      body: JSON.stringify({ decision_note: decisionNote ?? null }),
    }),
  rejectWriteRequest: (
    approvalId: string,
    decisionNote?: string,
  ): Promise<{ approval: WriteApprovalItem }> =>
    requestJson(`/api/v1/approvals/${encodeURIComponent(approvalId)}/reject`, {
      method: "POST",
      body: JSON.stringify({ decision_note: decisionNote ?? null }),
    }),
  listOrgs: (): Promise<{ organizations: OrganizationSummary[] }> =>
    requestJson("/api/v1/orgs"),
  createOrg: (payload: { slug: string; display_name: string }): Promise<{ org_id: string }> =>
    requestJson("/api/v1/orgs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  switchContext: (
    orgId: string,
    installationId: string,
  ): Promise<{ active_org_id: string; installation_id: string; roles: readonly string[] }> =>
    requestJson("/api/v1/session/switch-context", {
      method: "POST",
      body: JSON.stringify({ org_id: orgId, installation_id: installationId }),
    }),
  createWorkspace: (
    orgId: string,
    payload: { slug: string; display_name: string; environment: string },
  ): Promise<WorkspaceSummary> =>
    requestJson(`/api/v1/orgs/${encodeURIComponent(orgId)}/workspaces`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listMembers: (orgId: string): Promise<{ members: OrganizationMemberItem[] }> =>
    requestJson(`/api/v1/orgs/${encodeURIComponent(orgId)}/members`),
  updateMemberRole: (
    orgId: string,
    memberSubject: string,
    role: string,
  ): Promise<{ external_subject: string; role: string }> =>
    requestJson(
      `/api/v1/orgs/${encodeURIComponent(orgId)}/members/${encodeURIComponent(memberSubject)}`,
      { method: "PATCH", body: JSON.stringify({ role }) },
    ),
  removeMember: (orgId: string, memberSubject: string): Promise<{ removed: boolean }> =>
    requestJson(
      `/api/v1/orgs/${encodeURIComponent(orgId)}/members/${encodeURIComponent(memberSubject)}`,
      { method: "DELETE" },
    ),
  listInvitations: (orgId: string): Promise<{ invitations: OrganizationInvitationItem[] }> =>
    requestJson(`/api/v1/orgs/${encodeURIComponent(orgId)}/invitations`),
  createInvitation: (
    orgId: string,
    payload: { email: string; role: string },
  ): Promise<{
    invite_id: string;
    email: string;
    role: string;
    invite_token: string;
    invite_url: string;
    expires_at: string | null;
  }> =>
    requestJson(`/api/v1/orgs/${encodeURIComponent(orgId)}/invitations`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  revokeInvitation: (orgId: string, inviteId: string): Promise<{ revoked: boolean }> =>
    requestJson(
      `/api/v1/orgs/${encodeURIComponent(orgId)}/invitations/${encodeURIComponent(inviteId)}`,
      { method: "DELETE" },
    ),
  acceptInvitation: (
    token: string,
  ): Promise<{ accepted: boolean; org_id: string; role: string }> =>
    requestJson(`/api/v1/invitations/${encodeURIComponent(token)}/accept`, { method: "POST" }),
  listGroups: (orgId: string): Promise<{ groups: OrganizationGroupItem[] }> =>
    requestJson(`/api/v1/orgs/${encodeURIComponent(orgId)}/groups`),
  upsertGroup: (
    orgId: string,
    payload: {
      group_id?: string | null;
      name: string;
      allowed_broker_ids: string[];
      allowed_tenants: string[];
    },
  ): Promise<OrganizationGroupItem> =>
    requestJson(`/api/v1/orgs/${encodeURIComponent(orgId)}/groups`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getBillingSummary: (orgId?: string): Promise<BillingSummaryResponse> =>
    requestJson(
      orgId ? `/api/v1/billing/summary?org_id=${encodeURIComponent(orgId)}` : "/api/v1/billing/summary",
    ),
};
