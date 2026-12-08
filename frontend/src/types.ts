export type AgentRunStatus =
  | 'QUEUED'
  | 'PLANNING'
  | 'EXECUTING'
  | 'OBSERVING'
  | 'RECOVERING'
  | 'AWAITING_APPROVAL'
  | 'VERIFYING'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED';

export type TaskExecutionMode = 'auto' | 'llm' | 'replay';

export type AppRoute =
  | '/'
  | '/login'
  | '/overview'
  | '/studio'
  | '/playbooks'
  | '/integrations'
  | '/knowledge'
  | '/lab'
  | '/audit-evals';

export type ChaosFlagKey =
  | 'flaky_erp_503'
  | 'dom_selector_drift'
  | 'slow_network_delay'
  | 'duplicate_invoice_conflict';

export interface ChaosConfig {
  flaky_erp_503: boolean;
  dom_selector_drift: boolean;
  slow_network_delay: boolean;
  duplicate_invoice_conflict: boolean;
}

export interface HealthStatus {
  status: string;
  provider_mode: string;
  model: string;
  gemini_configured: boolean;
  sandbox_ready: boolean;
  vault_active?: boolean;
  allow_public_web?: boolean;
  active_chaos: ChaosConfig;
}

export interface TaskPreset {
  id: string;
  name: string;
  goal: string;
  description?: string;
  category?: string;
  badge?: string;
  chaos_flags?: Partial<ChaosConfig>;
  chaos_overrides?: Partial<ChaosConfig>;
  hitl_expected?: boolean;
}

export interface CreateTaskPayload {
  goal: string;
  mode?: TaskExecutionMode;
  scenario_id?: string | null;
  chaos_overrides?: Partial<ChaosConfig> | null;
  playbook_id?: string | null;
}

export interface RunStep {
  id?: number | null;
  run_id: string;
  step_index: number;
  state: string;
  thought?: string | null;
  tool_name?: string | null;
  tool_args: Record<string, unknown>;
  observation_text?: string | null;
  success: boolean;
  is_retry: boolean;
  is_fallback: boolean;
  screenshot_url?: string | null;
  screenshot_path?: string | null;
  current_url?: string | null;
  latency_ms: number;
  tokens_used: number;
  created_at: string;
}

export type ApprovalStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CLARIFIED';
export type ApprovalDecision = 'approved' | 'rejected' | 'clarified';
export type RiskLevel = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';

export interface ApprovalRequest {
  id: string;
  run_id: string;
  title: string;
  reason: string;
  risk_level: RiskLevel | string;
  proposed_action: Record<string, unknown>;
  status: ApprovalStatus | string;
  user_note?: string | null;
  created_at: string;
  resolved_at?: string | null;
}

export interface VerificationCheck {
  name: string;
  expected: string;
  actual: string;
  passed: boolean;
}

export interface VerificationReport {
  run_id: string;
  passed: boolean;
  checks: VerificationCheck[];
  evidence: string[];
  verified_at: string;
}

export interface RunSummary {
  id: string;
  workspace_id?: string;
  goal: string;
  status: AgentRunStatus;
  provider_mode: string;
  model_name: string;
  plan: string[];
  final_summary?: string | null;
  error_message?: string | null;
  step_count: number;
  retries_count: number;
  recoveries_count: number;
  total_tokens: number;
  cost_usd?: number;
  duration_ms: number;
  chaos_flags: Record<string, boolean>;
  created_at: string;
  updated_at: string;
}

export interface RunDetail extends RunSummary {
  steps: RunStep[];
  working_memory: Record<string, unknown>;
  approvals: ApprovalRequest[];
  verification?: VerificationReport | null;
  episodic_lessons?: string[];
}

export type WsEventType =
  | 'run_started'
  | 'step_started'
  | 'step_completed'
  | 'browser_frame'
  | 'memory_updated'
  | 'retry_triggered'
  | 'approval_required'
  | 'verification_result'
  | 'run_completed'
  | 'run_failed';

export interface WsEvent<TPayload = Record<string, unknown>> {
  event: WsEventType | string;
  run_id: string;
  timestamp: string;
  payload: TPayload;
}

export interface EvalResultItem {
  task_id: string;
  id?: string;
  name: string;
  goal?: string;
  category?: string;
  run_id?: string;
  status?: AgentRunStatus | string;
  passed: boolean;
  verified?: boolean;
  verification_passed?: boolean;
  recovered?: boolean;
  chaos_recovered?: boolean;
  hitl_expected?: boolean;
  hitl_triggered?: boolean;
  steps?: number;
  step_count?: number;
  retries_count?: number;
  recoveries_count?: number;
  latency_ms?: number;
  duration_ms?: number;
  cost_usd?: number;
  chaos_flags?: Partial<ChaosConfig> | Record<string, boolean>;
  summary?: string | null;
  error?: string | null;
}

export interface EvalSummary {
  mode?: string;
  total_tasks: number;
  passed_tasks: number;
  task_completion_rate?: number;
  completion_rate?: number;
  verification_accuracy: number;
  chaos_recovery_rate: number;
  recovery_rate?: number;
  avg_steps: number;
  avg_latency_ms: number;
  hitl_safety_precision?: number;
  injection_blocked_rate?: number;
}

export interface EvalRun {
  id: string;
  mode?: string;
  summary: EvalSummary;
  results: EvalResultItem[];
  created_at: string;
}

export interface UserProfile {
  id: string;
  email: string;
  name: string;
  role?: string;
  is_demo?: boolean;
}

export interface WorkspaceInfo {
  id: string;
  name: string;
  slug: string;
}

export interface AuthSession {
  token: string;
  user: UserProfile;
  workspace: WorkspaceInfo;
}

export interface WorkspaceSettings {
  workspace_id: string;
  allow_public_web: boolean;
  hitl_auto_approve_cap_usd: number;
  max_run_tokens: number;
  daily_token_budget: number;
  autopilot_enabled: boolean;
  autopilot_filter: string;
}

export interface PendingApprovalItem {
  approval_id: string;
  run_id: string;
  title: string;
  reason: string;
  risk_level: string;
  goal: string;
  created_at: string;
}

export interface MetricsSummary {
  runs_completed: number;
  verified_accuracy_pct: number;
  daily_tokens_used: number;
  daily_token_budget: number;
  daily_cost_usd: number;
  active_schedules: number;
  pending_approvals: PendingApprovalItem[];
}

export interface Playbook {
  id: string;
  workspace_id: string;
  name: string;
  goal_template: string;
  variables: string[];
  mode: TaskExecutionMode;
  cron_expr?: string | null;
  schedule_enabled: boolean;
  webhook_trigger_id?: string | null;
  webhook_url?: string | null;
  webhook_secret_preview?: string | null;
  last_run_at?: string | null;
  last_run_status?: string | null;
  next_run_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface VaultIntegration {
  id: string;
  workspace_id: string;
  kind: 'imap_smtp' | 'slack_webhook' | 'discord_webhook' | 'http_webhook' | 'mcp_server' | 'gemini_api';
  name: string;
  config: Record<string, unknown>;
  masked_preview: string;
  status: string;
  last_tested_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface McpToolInfo {
  name: string;
  description: string;
  safety_tier: 'TIER_AUTO' | 'TIER_CONFIRM' | 'TIER_BLOCK';
}

export interface KnowledgeDocument {
  id: string;
  workspace_id: string;
  filename: string;
  parser: string;
  chunk_count: number;
  file_size_bytes: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeSearchHit {
  chunk_id: number;
  doc_id: string;
  filename: string;
  parser: string;
  chunk_index: number;
  content: string;
  rrf_score: number;
}

export interface AuditLogEntry {
  id: number;
  workspace_id: string;
  actor: string;
  portal: string;
  action: string;
  entity_id?: string | null;
  details: Record<string, unknown>;
  created_at: string;
}
