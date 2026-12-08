import type {
  ApprovalDecision,
  ApprovalRequest,
  AuditLogEntry,
  AuthSession,
  ChaosConfig,
  CreateTaskPayload,
  EvalRun,
  HealthStatus,
  KnowledgeDocument,
  KnowledgeSearchHit,
  McpToolInfo,
  MetricsSummary,
  Playbook,
  RunDetail,
  RunSummary,
  TaskExecutionMode,
  TaskPreset,
  UserProfile,
  VaultIntegration,
  WorkspaceInfo,
  WorkspaceSettings,
  WsEvent,
} from './types';

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

const TOKEN_STORAGE_KEY = 'aiployee_jwt';
const WORKSPACE_STORAGE_KEY = 'aiployee_ws_id';

export function getStoredToken(): string | null {
  try {
    return typeof window !== 'undefined' ? window.localStorage.getItem(TOKEN_STORAGE_KEY) : null;
  } catch {
    return null;
  }
}

export function getStoredWorkspaceId(): string | null {
  try {
    return typeof window !== 'undefined' ? window.localStorage.getItem(WORKSPACE_STORAGE_KEY) : null;
  } catch {
    return null;
  }
}

export function saveAuthSession(session: AuthSession): void {
  try {
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, session.token);
      window.localStorage.setItem(WORKSPACE_STORAGE_KEY, session.workspace.id);
    }
  } catch {
    // Ignore storage quota errors
  }
}

export function setActiveWorkspaceId(workspaceId: string): void {
  try {
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(WORKSPACE_STORAGE_KEY, workspaceId);
    }
  } catch {
    // Ignore storage errors
  }
}

export function clearAuthSession(): void {
  try {
    if (typeof window !== 'undefined') {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
      window.localStorage.removeItem(WORKSPACE_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors
  }
}

function buildAuthHeaders(extra?: HeadersInit): Record<string, string> {
  const headers: Record<string, string> = {};
  const tok = getStoredToken();
  const wsId = getStoredWorkspaceId();
  if (tok) headers.Authorization = `Bearer ${tok}`;
  if (wsId) headers['X-Workspace-Id'] = wsId;
  if (extra && typeof extra === 'object' && !Array.isArray(extra)) {
    Object.assign(headers, extra);
  }
  return headers;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...buildAuthHeaders(init?.headers),
    },
  });

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status} ${response.statusText}`.trim();
    if (parsed && typeof parsed === 'object') {
      const errObj = parsed as { detail?: unknown; message?: unknown };
      if (typeof errObj.detail === 'string') {
        detail = errObj.detail;
      } else if (typeof errObj.message === 'string') {
        detail = errObj.message;
      }
    } else if (typeof parsed === 'string' && parsed.trim()) {
      detail = parsed.trim();
    }
    throw new ApiError(response.status, detail);
  }

  return parsed as T;
}

// Auth & Workspaces
export async function authDemo(): Promise<AuthSession> {
  const res = await requestJson<AuthSession>('/api/auth/demo', { method: 'POST' });
  saveAuthSession(res);
  return res;
}

export async function authLogin(email: string, password: string): Promise<AuthSession> {
  const res = await requestJson<AuthSession>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  saveAuthSession(res);
  return res;
}

export async function authRegister(payload: {
  email: string;
  password: string;
  name: string;
  workspace_name: string;
}): Promise<AuthSession> {
  const res = await requestJson<AuthSession>('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  saveAuthSession(res);
  return res;
}

export async function getAuthMe(): Promise<{
  user: UserProfile;
  workspace: WorkspaceInfo;
  workspaces: WorkspaceInfo[];
}> {
  return requestJson('/api/auth/me');
}

export async function createWorkspace(name: string): Promise<WorkspaceInfo> {
  return requestJson<WorkspaceInfo>('/api/workspaces', {
    method: 'POST',
    body: JSON.stringify({ name }),
  });
}

export async function getWorkspaceSettings(): Promise<WorkspaceSettings> {
  return requestJson<WorkspaceSettings>('/api/workspace/settings');
}

export async function updateWorkspaceSettings(
  payload: Partial<WorkspaceSettings>,
): Promise<WorkspaceSettings> {
  return requestJson<WorkspaceSettings>('/api/workspace/settings', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

// Core Control Plane
export async function getHealth(): Promise<HealthStatus> {
  return requestJson<HealthStatus>('/api/health');
}

export async function getMetricsSummary(): Promise<MetricsSummary> {
  return requestJson<MetricsSummary>('/api/metrics/summary');
}

export async function getPresets(): Promise<TaskPreset[]> {
  const data = await requestJson<TaskPreset[] | { presets: TaskPreset[] }>('/api/presets');
  return Array.isArray(data) ? data : (data.presets ?? []);
}

export async function listTasks(): Promise<RunSummary[]> {
  const data = await requestJson<RunSummary[] | { runs?: RunSummary[]; tasks?: RunSummary[] }>(
    '/api/tasks',
  );
  return Array.isArray(data) ? data : (data.runs ?? data.tasks ?? []);
}

export async function createTask(payload: CreateTaskPayload): Promise<RunSummary> {
  return requestJson<RunSummary>('/api/tasks', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function getTask(runId: string): Promise<RunDetail> {
  return requestJson<RunDetail>(`/api/tasks/${encodeURIComponent(runId)}`);
}

export async function submitApproval(
  runId: string,
  approvalId: string,
  decision: ApprovalDecision,
  note = '',
): Promise<ApprovalRequest | RunDetail | { status: string; ok?: boolean }> {
  return requestJson(`/api/tasks/${encodeURIComponent(runId)}/approve`, {
    method: 'POST',
    body: JSON.stringify({ approval_id: approvalId, decision, note }),
  });
}

export async function cancelTask(runId: string): Promise<RunSummary> {
  return requestJson<RunSummary>(`/api/tasks/${encodeURIComponent(runId)}/cancel`, {
    method: 'POST',
  });
}

export async function getChaos(): Promise<ChaosConfig> {
  return requestJson<ChaosConfig>('/api/chaos');
}

export async function updateChaos(cfg: Partial<ChaosConfig>): Promise<ChaosConfig> {
  return requestJson<ChaosConfig>('/api/chaos', {
    method: 'POST',
    body: JSON.stringify(cfg),
  });
}

export async function resetSandbox(): Promise<{ status?: string; message?: string }> {
  return requestJson<{ status?: string; message?: string }>('/api/sandbox/reset', {
    method: 'POST',
  });
}

export async function runEvals(mode = 'auto'): Promise<EvalRun> {
  return requestJson<EvalRun>(`/api/evals/run?mode=${encodeURIComponent(mode)}`, {
    method: 'POST',
    body: JSON.stringify({ mode }),
  });
}

export async function listEvals(): Promise<EvalRun[]> {
  const data = await requestJson<EvalRun[] | { eval_runs?: EvalRun[]; runs?: EvalRun[] }>(
    '/api/evals',
  );
  return Array.isArray(data) ? data : (data.eval_runs ?? data.runs ?? []);
}

// Playbooks & Schedules
export async function listPlaybooks(): Promise<Playbook[]> {
  return requestJson<Playbook[]>('/api/playbooks');
}

export async function createPlaybook(payload: {
  name: string;
  goal_template: string;
  mode?: TaskExecutionMode;
  cron_expr?: string | null;
  schedule_enabled?: boolean;
  enable_webhook?: boolean;
}): Promise<Playbook> {
  return requestJson<Playbook>('/api/playbooks', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updatePlaybook(
  playbookId: string,
  payload: Partial<{
    name: string;
    goal_template: string;
    mode: TaskExecutionMode;
    cron_expr: string | null;
    schedule_enabled: boolean;
    enable_webhook: boolean;
  }>,
): Promise<Playbook> {
  return requestJson<Playbook>(`/api/playbooks/${encodeURIComponent(playbookId)}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function deletePlaybook(playbookId: string): Promise<void> {
  await requestJson(`/api/playbooks/${encodeURIComponent(playbookId)}`, { method: 'DELETE' });
}

export async function runPlaybook(
  playbookId: string,
  variables: Record<string, string>,
  mode?: TaskExecutionMode,
): Promise<{ playbook_id: string; run_id: string; goal: string }> {
  return requestJson(`/api/playbooks/${encodeURIComponent(playbookId)}/run`, {
    method: 'POST',
    body: JSON.stringify({ variables, mode }),
  });
}

export async function saveRunAsPlaybook(runId: string, name?: string): Promise<Playbook> {
  return requestJson<Playbook>(`/api/playbooks/from-run/${encodeURIComponent(runId)}`, {
    method: 'POST',
    body: JSON.stringify({ name }),
  });
}

// Integrations Vault & MCP
export async function listIntegrations(): Promise<VaultIntegration[]> {
  return requestJson<VaultIntegration[]>('/api/integrations');
}

export async function createIntegration(payload: {
  kind: VaultIntegration['kind'];
  name: string;
  config: Record<string, unknown>;
  secret: string;
}): Promise<VaultIntegration> {
  return requestJson<VaultIntegration>('/api/integrations', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateIntegration(
  integrationId: string,
  payload: {
    name?: string;
    config?: Record<string, unknown>;
    secret?: string;
  },
): Promise<VaultIntegration> {
  return requestJson<VaultIntegration>(`/api/integrations/${encodeURIComponent(integrationId)}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function deleteIntegration(integrationId: string): Promise<void> {
  await requestJson(`/api/integrations/${encodeURIComponent(integrationId)}`, { method: 'DELETE' });
}

export async function testIntegration(
  integrationId: string,
): Promise<{ ok: boolean; status: string; message: string }> {
  return requestJson(`/api/integrations/${encodeURIComponent(integrationId)}/test`, {
    method: 'POST',
  });
}

export async function listMcpTools(): Promise<{
  endpoint: string;
  remote_discovered: Array<{ local_name: string; remote_name: string; server: string }>;
  tools: McpToolInfo[];
}> {
  return requestJson('/api/mcp/tools');
}

// Knowledge Base
export async function listKnowledgeDocs(): Promise<KnowledgeDocument[]> {
  return requestJson<KnowledgeDocument[]>('/api/knowledge');
}

export async function uploadKnowledgeFile(file: File): Promise<KnowledgeDocument> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch('/api/knowledge/upload', {
    method: 'POST',
    headers: buildAuthHeaders(),
    body: form,
  });
  if (!res.ok) {
    throw new ApiError(res.status, await res.text());
  }
  return (await res.json()) as KnowledgeDocument;
}

export async function getKnowledgeChunks(
  docId: string,
): Promise<Array<{ id: number; chunk_index: number; content: string }>> {
  return requestJson(`/api/knowledge/${encodeURIComponent(docId)}/chunks`);
}

export async function deleteKnowledgeDoc(docId: string): Promise<void> {
  await requestJson(`/api/knowledge/${encodeURIComponent(docId)}`, { method: 'DELETE' });
}

export async function searchKnowledge(
  query: string,
  topK = 4,
): Promise<{ query: string; mode: string; hits: KnowledgeSearchHit[] }> {
  return requestJson('/api/knowledge/search', {
    method: 'POST',
    body: JSON.stringify({ query, top_k: topK }),
  });
}

// Audit Trail
export async function listAuditLogs(q = ''): Promise<AuditLogEntry[]> {
  const qs = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : '';
  return requestJson<AuditLogEntry[]>(`/api/audit${qs}`);
}

export function getAuditExportUrl(format: 'csv' | 'json' = 'csv'): string {
  return `/api/audit/export?format=${format}`;
}

export function connectRunWebSocket(
  runId: string,
  onEvent: (event: WsEvent) => void,
  onConnectionChange?: (connected: boolean) => void,
): () => void {
  if (typeof window === 'undefined' || typeof WebSocket === 'undefined') {
    onConnectionChange?.(false);
    return () => undefined;
  }

  let socket: WebSocket | null = null;
  let closedByClient = false;

  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const wsUrl = `${protocol}//${window.location.host}/ws/runs/${encodeURIComponent(runId)}`;

  try {
    socket = new WebSocket(wsUrl);
  } catch {
    onConnectionChange?.(false);
    return () => undefined;
  }

  socket.onopen = () => {
    if (!closedByClient) onConnectionChange?.(true);
  };

  socket.onmessage = (messageEvent) => {
    if (closedByClient || typeof messageEvent.data !== 'string') return;
    try {
      const parsed = JSON.parse(messageEvent.data) as WsEvent;
      if (parsed && typeof parsed.event === 'string') {
        onEvent(parsed);
      }
    } catch {
      // Ignore malformed frames
    }
  };

  socket.onerror = () => {
    if (!closedByClient) onConnectionChange?.(false);
  };

  socket.onclose = () => {
    onConnectionChange?.(false);
  };

  return () => {
    closedByClient = true;
    onConnectionChange?.(false);
    if (
      socket &&
      (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)
    ) {
      socket.close();
    }
  };
}
