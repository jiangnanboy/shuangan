/* Thin typed client for the ShuangAn Console API (v1). */

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: { method?: string; token?: string; body?: unknown } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.token) headers["Authorization"] = `Bearer ${options.token}`;

  const resp = await fetch(path, {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const payload = (await resp.json()) as { detail?: string | unknown };
      if (typeof payload.detail === "string") detail = payload.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(resp.status, detail);
  }
  if (resp.status === 204) return undefined as T;
  return (await resp.json()) as T;
}

// --- domain types --------------------------------------------------------------

export interface Tokens {
  access_token: string;
  refresh_token: string;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
}

export interface Membership {
  organization_id: string;
  organization_name: string;
  organization_slug: string;
  role: "owner" | "admin" | "member" | "viewer";
}

export interface Me {
  user: User;
  memberships: Membership[];
}

export interface Session {
  id: string;
  organization_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  last_message_at: string | null;
  last_message_preview: string;
}

export interface Citation {
  source?: string;
  page?: number;
  quote?: string;
}

export interface Message {
  id: number;
  session_id: string;
  role: "user" | "assistant";
  kind: "text" | "notice" | "error";
  content: string;
  user_id: string | null;
  sender_name: string;
  created_at: string;
  citations: Citation[];
  requires_confirmation: boolean;
  is_fallback: boolean;
  completeness: string;
}

export interface SendResult {
  messages: Message[];
}

// --- storage -------------------------------------------------------------------

const ACCESS_KEY = "shuang_console_access";
const REFRESH_KEY = "shuang_console_refresh";
const ORG_KEY = "shuang_console_org";

export function saveTokens(t: Tokens): void {
  localStorage.setItem(ACCESS_KEY, t.access_token);
  localStorage.setItem(REFRESH_KEY, t.refresh_token);
}

export function loadTokens(): Tokens | null {
  const access = localStorage.getItem(ACCESS_KEY);
  const refresh = localStorage.getItem(REFRESH_KEY);
  return access && refresh ? { access_token: access, refresh_token: refresh } : null;
}

export function clearTokens(): void {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

export function saveActiveOrg(id: string): void {
  localStorage.setItem(ORG_KEY, id);
}

export function loadActiveOrg(): string | null {
  return localStorage.getItem(ORG_KEY);
}

// --- auth ----------------------------------------------------------------------

export function login(email: string, password: string): Promise<Tokens> {
  return request<Tokens>("/api/v1/auth/login", {
    method: "POST",
    body: { email, password },
  });
}

export function register(input: {
  email: string;
  password: string;
  full_name: string;
  organization_name?: string;
  /** join an org that enabled self-registration (becomes a plain member) */
  organization_id?: string;
}): Promise<Tokens> {
  return request<Tokens>("/api/v1/auth/register", { method: "POST", body: input });
}

export interface RegistrationTarget {
  organization_id: string;
  name: string;
  slug: string;
}

/** Organizations that accept direct self-registration (public). */
export function registrationTargets(): Promise<RegistrationTarget[]> {
  return request<RegistrationTarget[]>("/api/v1/auth/registration-targets");
}

export function requestPasswordReset(email: string): Promise<{ ok: boolean; message: string }> {
  return request<{ ok: boolean; message: string }>("/api/v1/auth/password-reset/request", {
    method: "POST",
    body: { email },
  });
}

export function confirmPasswordReset(
  token: string,
  newPassword: string,
): Promise<{ ok: boolean; message: string }> {
  return request<{ ok: boolean; message: string }>("/api/v1/auth/password-reset/confirm", {
    method: "POST",
    body: { token, new_password: newPassword },
  });
}

export function me(token: string): Promise<Me> {
  return request<Me>("/api/v1/auth/me", { token });
}

// --- organization members & invites (org admin) ------------------------------------

export type RoleKey = "owner" | "admin" | "member" | "viewer";

export interface MemberRow {
  user_id: string;
  email: string;
  full_name: string;
  role: RoleKey;
  joined_at: string;
}

export interface InviteRow {
  id: string;
  email: string;
  role: RoleKey;
  expires_at: string;
  accepted_at: string | null;
  /** only present on the response of the create call */
  accept_token: string;
}

export function listMembers(token: string, orgId: string): Promise<MemberRow[]> {
  return request<MemberRow[]>(`/api/v1/organizations/${orgId}/members`, { token });
}

export function changeMemberRole(
  token: string,
  orgId: string,
  userId: string,
  role: RoleKey,
): Promise<MemberRow> {
  return request<MemberRow>(`/api/v1/organizations/${orgId}/members/${userId}`, {
    method: "PATCH",
    token,
    body: { role },
  });
}

export function removeMember(token: string, orgId: string, userId: string): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>(`/api/v1/organizations/${orgId}/members/${userId}`, {
    method: "DELETE",
    token,
  });
}

export function listInvites(token: string, orgId: string): Promise<InviteRow[]> {
  return request<InviteRow[]>(`/api/v1/organizations/${orgId}/invites`, { token });
}

export function createInvite(
  token: string,
  orgId: string,
  email: string,
  role: RoleKey,
): Promise<InviteRow> {
  return request<InviteRow>(`/api/v1/organizations/${orgId}/invites`, {
    method: "POST",
    token,
    body: { email, role },
  });
}

export function revokeInvite(token: string, orgId: string, inviteId: string): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>(`/api/v1/organizations/${orgId}/invites/${inviteId}`, {
    method: "DELETE",
    token,
  });
}

// --- org settings & admin password-reset fallback ------------------------------

export interface OrgSettings {
  id: string;
  name: string;
  slug: string;
  open_registration: boolean;
}

export function orgDetail(token: string, orgId: string): Promise<OrgSettings> {
  return request<OrgSettings>(`/api/v1/organizations/${orgId}`, { token });
}

export function updateOrganization(
  token: string,
  orgId: string,
  patch: { open_registration?: boolean },
): Promise<OrgSettings> {
  return request<OrgSettings>(`/api/v1/organizations/${orgId}`, { method: "PATCH", token, body: patch });
}

export function adminResetPassword(
  token: string,
  orgId: string,
  userId: string,
): Promise<{ ok: boolean; message: string; reset_url: string; emailed: boolean }> {
  return request(`/api/v1/organizations/${orgId}/members/${userId}/password-reset`, {
    method: "POST",
    token,
  });
}

export function acceptInvite(token: string, fullName: string, password: string): Promise<Tokens> {
  return request<Tokens>("/api/v1/auth/invites/accept", {
    method: "POST",
    body: { token, full_name: fullName, password },
  });
}

export function joinInvite(token: string): Promise<Tokens> {
  return request<Tokens>("/api/v1/auth/invites/join", {
    method: "POST",
    token,
    body: { token },
  });
}

// --- chat ----------------------------------------------------------------------

export function listSessions(token: string, orgId: string): Promise<Session[]> {
  return request<Session[]>(`/api/v1/organizations/${orgId}/chat/sessions`, { token });
}

export function createSession(
  token: string,
  orgId: string,
  title: string,
): Promise<Session> {
  return request<Session>(`/api/v1/organizations/${orgId}/chat/sessions`, {
    method: "POST",
    token,
    body: { title },
  });
}

export function deleteSession(token: string, orgId: string, sessionId: string): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>(
    `/api/v1/organizations/${orgId}/chat/sessions/${sessionId}`,
    { method: "DELETE", token },
  );
}

export function listMessages(
  token: string,
  orgId: string,
  sessionId: string,
): Promise<Message[]> {
  return request<Message[]>(
    `/api/v1/organizations/${orgId}/chat/sessions/${sessionId}/messages`,
    { token },
  );
}

export function sendMessage(
  token: string,
  orgId: string,
  sessionId: string,
  text: string,
): Promise<SendResult> {
  return request<SendResult>(
    `/api/v1/organizations/${orgId}/chat/sessions/${sessionId}/messages`,
    { method: "POST", token, body: { text } },
  );
}

/** URL of the session's SSE stream (EventSource cannot send headers). */
export function eventSourceUrl(orgId: string, sessionId: string, token: string): string {
  return `/api/v1/organizations/${orgId}/chat/sessions/${sessionId}/events?access_token=${encodeURIComponent(
    token,
  )}`;
}

// --- connectors (P3) --------------------------------------------------------------

export interface CatalogItem {
  connector_type: string;
  label: string;
  description: string;
  kind: string;
  asset_capable: boolean;
}

export interface Connector {
  id: string;
  organization_id: string;
  name: string;
  connector_type: string;
  enabled: boolean;
  is_primary: boolean;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface TestResult {
  ok: boolean;
  message: string;
}

export function connectorCatalog(token: string, orgId: string): Promise<CatalogItem[]> {
  return request<CatalogItem[]>(`/api/v1/organizations/${orgId}/connectors/catalog`, { token });
}

export function listConnectors(token: string, orgId: string): Promise<Connector[]> {
  return request<Connector[]>(`/api/v1/organizations/${orgId}/connectors`, { token });
}

export function createConnector(
  token: string,
  orgId: string,
  input: { name: string; connector_type: string; settings: Record<string, unknown>; enabled: boolean },
): Promise<Connector> {
  return request<Connector>(`/api/v1/organizations/${orgId}/connectors`, {
    method: "POST",
    token,
    body: input,
  });
}

export function updateConnector(
  token: string,
  orgId: string,
  connectorId: string,
  patch: Record<string, unknown>,
): Promise<Connector> {
  return request<Connector>(`/api/v1/organizations/${orgId}/connectors/${connectorId}`, {
    method: "PATCH",
    token,
    body: patch,
  });
}

export function deleteConnector(token: string, orgId: string, connectorId: string): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>(`/api/v1/organizations/${orgId}/connectors/${connectorId}`, {
    method: "DELETE",
    token,
  });
}

export function testConnector(token: string, orgId: string, connectorId: string): Promise<TestResult> {
  return request<TestResult>(`/api/v1/organizations/${orgId}/connectors/${connectorId}/test`, {
    method: "POST",
    token,
  });
}

// --- tenant LLM / model settings (P7) ----------------------------------------------

export interface LlmProviderMeta {
  provider: string;
  label: string;
  description: string;
  needs_api_key: boolean;
  needs_base_url: boolean;
  model_hint: string;
}

export interface LlmKnownEndpoint {
  label: string;
  url: string;
  model: string;
}
export interface LlmConfig {
  organization_id: string;
  provider: string;
  model: string;
  base_url: string;
  /** masked "••••••••" when a key is stored, "" otherwise — never cleartext */
  api_key: string;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface LlmStatus {
  configured: LlmConfig | null;
  active_provider: string;
  active_model: string;
  active_source: "org" | "global" | "none";
  global_default: string;
}

export interface LlmConfigInput {
  provider?: string;
  model?: string;
  api_key?: string;
  base_url?: string;
  enabled?: boolean;
}

export function llmCatalog(token: string, orgId: string): Promise<LlmProviderMeta[]> {
  return request<LlmProviderMeta[]>(`/api/v1/organizations/${orgId}/llm/catalog`, { token });
}

export function llmKnownEndpoints(token: string, orgId: string): Promise<LlmKnownEndpoint[]> {
  return request<LlmKnownEndpoint[]>(`/api/v1/organizations/${orgId}/llm/known-endpoints`, { token });
}

export function llmStatus(token: string, orgId: string): Promise<LlmStatus> {
  return request<LlmStatus>(`/api/v1/organizations/${orgId}/llm`, { token });
}

export function saveLlmConfig(token: string, orgId: string, input: LlmConfigInput): Promise<LlmConfig> {
  return request<LlmConfig>(`/api/v1/organizations/${orgId}/llm`, {
    method: "PUT",
    token,
    body: input,
  });
}

export function testLlm(token: string, orgId: string, input: LlmConfigInput): Promise<TestResult> {
  return request<TestResult>(`/api/v1/organizations/${orgId}/llm/test`, {
    method: "POST",
    token,
    body: input,
  });
}

// --- ops dashboard (P4) -----------------------------------------------------------

export interface AssetRow {
  id: string;
  name: string;
  type: string;
  location: string;
  manufacturer: string;
  model: string;
  criticality: string;
  status: string;
  install_date: string;
}

export interface WoRow {
  id: string;
  type: string;
  priority: string;
  status: string;
  asset_id: string;
  description: string;
  due_date: string;
  created_at: string;
}

export interface SpareRow {
  id: string;
  name: string;
  sku: string;
  quantity_on_hand: string;
  reorder_point: string;
  compatible_assets: string[];
}

export interface AlertItem {
  kind: string;
  level: string;
  asset_id: string;
  asset_name: string;
  title: string;
  ref_id: string;
  status: string;
}

export interface OpsOverview {
  assets: number;
  open_work_orders: number;
  high_risk_work_orders: number;
  critical_assets: number;
  spare_parts: number;
  stock_alerts: number;
  recent_work_orders: WoRow[];
  recent_assets: AssetRow[];
}

export interface AssetDetail {
  asset: AssetRow;
  open_work_orders: WoRow[];
  work_order_count: number;
  compatible_spares: { id: string; name: string }[];
}

export function opsOverview(token: string, orgId: string): Promise<OpsOverview> {
  return request<OpsOverview>(`/api/v1/organizations/${orgId}/ops/overview`, { token });
}

export function opsAssets(
  token: string,
  orgId: string,
  query: { search?: string; asset_type?: string; limit?: number } = {},
): Promise<{ total: number; assets: AssetRow[] }> {
  const params = new URLSearchParams();
  if (query.search) params.set("search", query.search);
  if (query.asset_type) params.set("asset_type", query.asset_type);
  if (query.limit) params.set("limit", String(query.limit));
  return request<{ total: number; assets: AssetRow[] }>(
    `/api/v1/organizations/${orgId}/ops/assets?${params.toString()}`,
    { token },
  );
}

export function opsAsset(token: string, orgId: string, assetId: string): Promise<AssetDetail> {
  return request<AssetDetail>(`/api/v1/organizations/${orgId}/ops/assets/${assetId}`, { token });
}

export function opsWorkOrders(
  token: string,
  orgId: string,
  query: { asset_id?: string; status?: string; priority?: string; limit?: number } = {},
): Promise<{ total: number; work_orders: WoRow[] }> {
  const params = new URLSearchParams();
  if (query.asset_id) params.set("asset_id", query.asset_id);
  if (query.status) params.set("status", query.status);
  if (query.priority) params.set("priority", query.priority);
  if (query.limit) params.set("limit", String(query.limit));
  return request<{ total: number; work_orders: WoRow[] }>(
    `/api/v1/organizations/${orgId}/ops/work-orders?${params.toString()}`,
    { token },
  );
}

export function opsSpareParts(
  token: string,
  orgId: string,
  query: { below_reorder?: boolean } = {},
): Promise<{ total: number; spare_parts: SpareRow[] }> {
  const params = new URLSearchParams();
  if (query.below_reorder) params.set("below_reorder", "true");
  return request<{ total: number; spare_parts: SpareRow[] }>(
    `/api/v1/organizations/${orgId}/ops/spare-parts?${params.toString()}`,
    { token },
  );
}

export function opsAlerts(token: string, orgId: string): Promise<{ total: number; alerts: AlertItem[] }> {
  return request<{ total: number; alerts: AlertItem[] }>(
    `/api/v1/organizations/${orgId}/ops/alerts`,
    { token },
  );
}

// --- monitoring (P5) -----------------------------------------------------------------

export interface SystemStatus {
  status: string;
  app: string;
  env: string;
  shuangan_version: string;
  db: string;
  uptime_seconds: number;
  counts: { organizations: number; users: number; chat_messages: number };
  gateway: { cached_agents: number; started_agents: number; live_streams: number };
}

export interface TenantRow {
  organization_id: string;
  name: string;
  slug: string;
  created_at: string;
  members: number;
  sessions: number;
  messages: number;
  connectors: number;
}

export interface OrgUsage {
  organization_id: string;
  members: number;
  roles: Record<string, number>;
  sessions: number;
  connectors_enabled: number;
  messages_in_window: number;
  last_activity_at: string | null;
  by_user: { user_id: string | null; sender: string; messages: number; last_at: string }[];
  trend: { day: string; messages: number; chars: number }[];
  days: number;
}

export interface AuditRow {
  session_id: string;
  title: string;
  created_by: string;
  created_at: string;
  last_message_at: string | null;
  user_messages: number;
  assistant_messages: number;
  total_messages: number;
}

export interface CostReport {
  model: string;
  rate_usd_per_1k_tokens: number;
  estimated_tokens: number;
  estimated_cost_usd: number;
  days: number;
  approximate: boolean;
  series: { day: string; messages: number; chars: number }[];
}

export function adminSystem(token: string): Promise<SystemStatus> {
  return request<SystemStatus>("/api/v1/admin/system", { token });
}

export function adminTenants(token: string): Promise<TenantRow[]> {
  return request<TenantRow[]>("/api/v1/admin/tenants", { token });
}

export function orgUsage(token: string, orgId: string): Promise<OrgUsage> {
  return request<OrgUsage>(`/api/v1/organizations/${orgId}/monitor/usage`, { token });
}

export function auditSessions(token: string, orgId: string): Promise<AuditRow[]> {
  return request<AuditRow[]>(`/api/v1/organizations/${orgId}/monitor/sessions`, { token });
}

export function orgCost(token: string, orgId: string): Promise<CostReport> {
  return request<CostReport>(`/api/v1/organizations/${orgId}/monitor/cost`, { token });
}

// --- visual workflows (P9) ---------------------------------------------------------

export interface WorkflowTrigger {
  type: "manual" | "alarm" | "schedule" | "condition";
  filter: Record<string, unknown>;
}

export interface WorkflowStep {
  name: string;
  action: string;
  description: string;
  prompt: string;
  template: string;
  depends_on: string[];
  on_error: "retry" | "skip" | "stop" | "notify";
  retries: number;
  timeout_seconds: number | null;
  inputs: Record<string, unknown>;
  is_write: boolean | null;
  required_inputs: string[];
}

export interface WorkflowDefinition {
  id: string;
  organization_id: string;
  name: string;
  description: string;
  trigger_type: WorkflowTrigger["type"];
  trigger_filter: Record<string, unknown>;
  steps: WorkflowStep[];
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface WorkflowNode {
  kind: "connector" | "service" | "llm" | "notify";
  category: string;
  action: string;
  label: string;
  description: string;
  is_write: boolean;
}

export interface WorkflowTriggerNode {
  value: WorkflowTrigger["type"];
  label: string;
  description: string;
}

export interface WorkflowNodeCatalog {
  triggers: WorkflowTriggerNode[];
  nodes: WorkflowNode[];
}

export interface WorkflowRunResult {
  id: string;
  workflow_id: string;
  trigger_event: Record<string, unknown>;
  status: "running" | "success" | "failed";
  result: {
    workflow_name: string;
    success: boolean;
    duration_ms: number;
    steps: {
      name: string;
      success: boolean;
      skipped: boolean;
      error: string | null;
      duration_ms: number;
      output: unknown;
    }[];
  };
  error: string;
  created_at: string;
}

export interface WorkflowInput {
  name: string;
  description: string;
  trigger: WorkflowTrigger;
  steps: WorkflowStep[];
  enabled: boolean;
}

export function workflowNodes(token: string, orgId: string): Promise<WorkflowNodeCatalog> {
  return request<WorkflowNodeCatalog>(`/api/v1/organizations/${orgId}/workflows/nodes`, { token });
}

export function listWorkflows(token: string, orgId: string): Promise<WorkflowDefinition[]> {
  return request<WorkflowDefinition[]>(`/api/v1/organizations/${orgId}/workflows`, { token });
}

export function createWorkflow(
  token: string,
  orgId: string,
  input: WorkflowInput,
): Promise<WorkflowDefinition> {
  return request<WorkflowDefinition>(`/api/v1/organizations/${orgId}/workflows`, {
    method: "POST",
    token,
    body: input,
  });
}

export function updateWorkflow(
  token: string,
  orgId: string,
  workflowId: string,
  input: WorkflowInput,
): Promise<WorkflowDefinition> {
  return request<WorkflowDefinition>(`/api/v1/organizations/${orgId}/workflows/${workflowId}`, {
    method: "PUT",
    token,
    body: input,
  });
}

export function deleteWorkflow(
  token: string,
  orgId: string,
  workflowId: string,
): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>(`/api/v1/organizations/${orgId}/workflows/${workflowId}`, {
    method: "DELETE",
    token,
  });
}

export function runWorkflow(
  token: string,
  orgId: string,
  workflowId: string,
  triggerEvent: Record<string, unknown>,
): Promise<WorkflowRunResult> {
  return request<WorkflowRunResult>(`/api/v1/organizations/${orgId}/workflows/${workflowId}/run`, {
    method: "POST",
    token,
    body: { trigger_event: triggerEvent },
  });
}

export function listWorkflowRuns(
  token: string,
  orgId: string,
  workflowId: string,
): Promise<WorkflowRunResult[]> {
  return request<WorkflowRunResult[]>(
    `/api/v1/organizations/${orgId}/workflows/${workflowId}/runs`,
    { token },
  );
}
