import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  authDemo,
  cancelTask,
  clearAuthSession,
  connectRunWebSocket,
  createTask,
  createWorkspace,
  getAuditExportUrl,
  getAuthMe,
  getChaos,
  getHealth,
  getMetricsSummary,
  getPresets,
  getTask,
  getWorkspaceSettings,
  listAuditLogs,
  listEvals,
  listIntegrations,
  listKnowledgeDocs,
  listMcpTools,
  listPlaybooks,
  listTasks,
  resetSandbox,
  runEvals,
  saveRunAsPlaybook,
  setActiveWorkspaceId,
  submitApproval,
  updateChaos,
} from './api';
import { AppShell } from './components/AppShell';
import { AuditEvalsView } from './components/AuditEvalsView';
import { AuthView } from './components/AuthView';
import { MsIcon } from './components/BrandMark';
import { CommandPalette } from './components/CommandPalette';
import { HomepageView } from './components/HomepageView';
import { IntegrationsView } from './components/IntegrationsView';
import { KnowledgeBaseView } from './components/KnowledgeBaseView';
import { OverviewView } from './components/OverviewView';
import { PlaybooksView } from './components/PlaybooksView';
import { TaskStudioView } from './components/TaskStudioView';
import { TrainingLabView } from './components/TrainingLabView';
import type {
  AgentRunStatus,
  ApprovalDecision,
  ApprovalRequest,
  AppRoute,
  AuditLogEntry,
  AuthSession,
  ChaosConfig,
  ChaosFlagKey,
  EvalRun,
  HealthStatus,
  KnowledgeDocument,
  McpToolInfo,
  MetricsSummary,
  Playbook,
  RunDetail,
  RunStep,
  RunSummary,
  TaskExecutionMode,
  TaskPreset,
  UserProfile,
  VaultIntegration,
  VerificationReport,
  WorkspaceInfo,
  WorkspaceSettings,
  WsEvent,
} from './types';
import { DEFAULT_CHAOS_CONFIG, resolveScreenshotUrl } from './utils';

const VALID_ROUTES = new Set<AppRoute>([
  '/',
  '/login',
  '/overview',
  '/studio',
  '/playbooks',
  '/integrations',
  '/knowledge',
  '/lab',
  '/audit-evals',
]);

function readInitialRoute(): AppRoute {
  if (typeof window === 'undefined') return '/';
  const path = window.location.pathname as AppRoute;
  return VALID_ROUTES.has(path) ? path : '/';
}

function upsertStep(steps: RunStep[], incoming: RunStep): RunStep[] {
  const idx = steps.findIndex((s) => s.step_index === incoming.step_index);
  if (idx === -1) return [...steps, incoming].sort((a, b) => a.step_index - b.step_index);
  const next = [...steps];
  next[idx] = { ...next[idx], ...incoming };
  return next;
}

function upsertApproval(
  approvals: ApprovalRequest[],
  incoming: ApprovalRequest,
): ApprovalRequest[] {
  const idx = approvals.findIndex((a) => a.id === incoming.id);
  if (idx === -1) return [incoming, ...approvals];
  const next = [...approvals];
  next[idx] = { ...next[idx], ...incoming };
  return next;
}

const DEFAULT_USER: UserProfile = {
  id: 'usr-demo-ops',
  email: 'alex@acmeops.ai',
  name: 'Alex Rivera',
  is_demo: true,
};

const DEFAULT_WORKSPACE: WorkspaceInfo = {
  id: 'ws-demo',
  name: 'Acme Ops',
  slug: 'acme-ops',
};

const DEFAULT_METRICS: MetricsSummary = {
  runs_completed: 0,
  verified_accuracy_pct: 100,
  daily_tokens_used: 0,
  daily_token_budget: 500000,
  daily_cost_usd: 0,
  active_schedules: 0,
  pending_approvals: [],
};

const DEFAULT_SETTINGS: WorkspaceSettings = {
  workspace_id: 'ws-demo',
  allow_public_web: true,
  hitl_auto_approve_cap_usd: 5000,
  max_run_tokens: 40000,
  daily_token_budget: 500000,
  autopilot_enabled: false,
  autopilot_filter: 'Invoice|Urgent',
};

export const App: React.FC = () => {
  const [route, setRoute] = useState<AppRoute>(readInitialRoute);
  const [paletteOpen, setPaletteOpen] = useState(false);

  // Auth & Workspace state
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [user, setUser] = useState<UserProfile>(DEFAULT_USER);
  const [workspace, setWorkspace] = useState<WorkspaceInfo>(DEFAULT_WORKSPACE);
  const [workspaces, setWorkspaces] = useState<WorkspaceInfo[]>([DEFAULT_WORKSPACE]);
  const [wsSettings, setWsSettings] = useState<WorkspaceSettings>(DEFAULT_SETTINGS);

  // Global Data
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [metrics, setMetrics] = useState<MetricsSummary>(DEFAULT_METRICS);
  const [presets, setPresets] = useState<TaskPreset[]>([]);
  const [chaosConfig, setChaosConfig] = useState<ChaosConfig>(DEFAULT_CHAOS_CONFIG);

  // Runs & Task Studio
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [activeRun, setActiveRun] = useState<RunDetail | null>(null);
  const [goal, setGoal] = useState('');
  const [mode, setMode] = useState<TaskExecutionMode>('auto');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [selectedStepIndex, setSelectedStepIndex] = useState<number | null>(null);
  const [liveFrameUrl, setLiveFrameUrl] = useState<string | null>(null);
  const [liveCurrentUrl, setLiveCurrentUrl] = useState<string | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);

  // Playbooks, Integrations, Knowledge, Lab, Audit & Evals
  const [playbooks, setPlaybooks] = useState<Playbook[]>([]);
  const [pbTab, setPbTab] = useState<'playbooks' | 'schedules' | 'webhooks'>('playbooks');
  const [pbModalOpen, setPbModalOpen] = useState(false);

  const [integrations, setIntegrations] = useState<VaultIntegration[]>([]);
  const [mcpTools, setMcpTools] = useState<McpToolInfo[]>([]);
  const [connectModalOpen, setConnectModalOpen] = useState(false);

  const [kbDocs, setKbDocs] = useState<KnowledgeDocument[]>([]);
  const [kbUploadTrigger, setKbUploadTrigger] = useState(0);
  const [labResetMsg, setLabResetMsg] = useState<string | null>(null);

  const [evalRuns, setEvalRuns] = useState<EvalRun[]>([]);
  const [isRunningEval, setIsRunningEval] = useState(false);
  const [evalError, setEvalError] = useState<string | null>(null);
  const [evalMode, setEvalMode] = useState<TaskExecutionMode>('replay');
  const [auditTab, setAuditTab] = useState<'benchmark' | 'audit' | 'budgets'>('benchmark');
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [auditQuery, setAuditQuery] = useState('');

  const activeRunIdRef = useRef<string | null>(null);
  activeRunIdRef.current = activeRun?.id ?? null;

  const navigate = useCallback((nextRoute: AppRoute, openRunId?: string) => {
    setRoute(nextRoute);
    if (typeof window !== 'undefined' && window.location.pathname !== nextRoute) {
      window.history.pushState({}, '', nextRoute);
    }
    if (openRunId) {
      setLiveFrameUrl(null);
      setLiveCurrentUrl(null);
      setSelectedStepIndex(null);
      void getTask(openRunId).then((detail) => {
        setActiveRun(detail);
        setSelectedStepIndex(null);
      });
    }
  }, []);

  // Global Cmd+K shortcut
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const refreshWorkspaceData = useCallback(async () => {
    const [
      meRes,
      healthRes,
      metricsRes,
      presetsRes,
      chaosRes,
      tasksRes,
      pbRes,
      intRes,
      mcpRes,
      kbRes,
      evalRes,
      auditRes,
      settingsRes,
    ] = await Promise.allSettled([
      getAuthMe(),
      getHealth(),
      getMetricsSummary(),
      getPresets(),
      getChaos(),
      listTasks(),
      listPlaybooks(),
      listIntegrations(),
      listMcpTools(),
      listKnowledgeDocs(),
      listEvals(),
      listAuditLogs(auditQuery),
      getWorkspaceSettings(),
    ]);

    if (meRes.status === 'fulfilled') {
      setUser(meRes.value.user);
      setWorkspace(meRes.value.workspace);
      setWorkspaces(meRes.value.workspaces);
    }
    if (healthRes.status === 'fulfilled') setHealth(healthRes.value);
    if (metricsRes.status === 'fulfilled') setMetrics(metricsRes.value);
    if (presetsRes.status === 'fulfilled') setPresets(presetsRes.value);
    if (chaosRes.status === 'fulfilled') setChaosConfig(chaosRes.value);
    if (pbRes.status === 'fulfilled') setPlaybooks(pbRes.value);
    if (intRes.status === 'fulfilled') setIntegrations(intRes.value);
    if (mcpRes.status === 'fulfilled') setMcpTools(mcpRes.value.tools);
    if (kbRes.status === 'fulfilled') setKbDocs(kbRes.value);
    if (evalRes.status === 'fulfilled') setEvalRuns(evalRes.value);
    if (auditRes.status === 'fulfilled') setAuditLogs(auditRes.value);
    if (settingsRes.status === 'fulfilled') setWsSettings(settingsRes.value);
    if (tasksRes.status === 'fulfilled') {
      setRuns(tasksRes.value);
      if (tasksRes.value.length > 0 && !activeRunIdRef.current) {
        try {
          const detail = await getTask(tasksRes.value[0].id);
          setActiveRun(detail);
        } catch {
          // ignore
        }
      }
    }
  }, [auditQuery]);

  useEffect(() => {
    void refreshWorkspaceData();
  }, [refreshWorkspaceData]);

  // WebSocket event handler
  const handleWsEvent = useCallback((event: WsEvent) => {
    const targetId = event.run_id;
    const payload = event.payload ?? {};

    setActiveRun((prev) => {
      if (!prev || prev.id !== targetId) return prev;
      switch (event.event) {
        case 'run_started':
          return {
            ...prev,
            status: (payload.status as AgentRunStatus | undefined) ?? 'PLANNING',
          };
        case 'step_started':
          return {
            ...prev,
            status: (payload.status as AgentRunStatus | undefined) ?? 'EXECUTING',
          };
        case 'step_completed': {
          const sc = (payload.step as RunStep | undefined) ?? (payload as unknown as RunStep);
          const nextSteps = sc?.step_index ? upsertStep(prev.steps, sc) : prev.steps;
          const url = sc ? resolveScreenshotUrl(sc) : null;
          if (url) setLiveFrameUrl(url);
          if (sc?.current_url) setLiveCurrentUrl(sc.current_url);
          return {
            ...prev,
            steps: nextSteps,
            step_count: nextSteps.length,
          };
        }
        case 'browser_frame': {
          const frameUrl = resolveScreenshotUrl({
            screenshot_url: payload.screenshot_url as string | undefined,
          });
          if (frameUrl) setLiveFrameUrl(frameUrl);
          if (typeof payload.current_url === 'string') setLiveCurrentUrl(payload.current_url);
          return prev;
        }
        case 'memory_updated':
          return {
            ...prev,
            working_memory: (payload.working_memory as Record<string, unknown>) ?? prev.working_memory,
          };
        case 'approval_required':
          return {
            ...prev,
            status: 'AWAITING_APPROVAL',
            approvals: upsertApproval(prev.approvals, payload as unknown as ApprovalRequest),
          };
        case 'verification_result':
          return {
            ...prev,
            status: 'VERIFYING',
            verification: payload as unknown as VerificationReport,
          };
        case 'run_completed':
          return {
            ...prev,
            status: 'COMPLETED',
            final_summary: (payload.final_summary as string | undefined) ?? prev.final_summary,
            cost_usd: (payload.cost_usd as number | undefined) ?? prev.cost_usd,
          };
        case 'run_failed':
          return {
            ...prev,
            status: 'FAILED',
            error_message: (payload.error_message as string | undefined) ?? prev.error_message,
          };
        default:
          return prev;
      }
    });
  }, []);

  const activeRunId = activeRun?.id ?? null;
  const activeRunStatus = activeRun?.status ?? null;
  const isRunActive = useMemo(
    () =>
      activeRunStatus !== null &&
      ['QUEUED', 'PLANNING', 'EXECUTING', 'OBSERVING', 'RECOVERING', 'AWAITING_APPROVAL', 'VERIFYING'].includes(
        activeRunStatus,
      ),
    [activeRunStatus],
  );

  useEffect(() => {
    if (!activeRunId) return;
    const closeWs = connectRunWebSocket(activeRunId, handleWsEvent);
    let pollTimer: number | undefined;
    if (isRunActive) {
      pollTimer = window.setInterval(() => {
        void getTask(activeRunId).then((detail) => {
          setActiveRun(detail);
          if (['COMPLETED', 'FAILED', 'CANCELLED'].includes(detail.status)) {
            void refreshWorkspaceData();
          }
        });
      }, 1500);
    }
    return () => {
      closeWs();
      if (pollTimer) window.clearInterval(pollTimer);
    };
  }, [activeRunId, handleWsEvent, isRunActive, refreshWorkspaceData]);

  // Handlers
  const handleAuthenticated = async (session: AuthSession) => {
    setIsAuthenticated(true);
    setUser(session.user);
    setWorkspace(session.workspace);
    setActiveRun(null);
    await refreshWorkspaceData();
    navigate('/overview');
  };

  const handleEnterDemo = async () => {
    const session = await authDemo();
    await handleAuthenticated(session);
  };

  const handleSignOut = () => {
    clearAuthSession();
    setIsAuthenticated(false);
    navigate('/');
  };

  const handleSwitchWorkspace = async (workspaceId: string) => {
    setActiveWorkspaceId(workspaceId);
    setActiveRun(null);
    await refreshWorkspaceData();
  };

  const handleCreateWorkspace = async (name: string) => {
    const ws = await createWorkspace(name);
    setActiveWorkspaceId(ws.id);
    setActiveRun(null);
    await refreshWorkspaceData();
  };

  const handleRunTask = async () => {
    if (!goal.trim()) return;
    setIsSubmitting(true);
    setSubmitError(null);
    setSelectedStepIndex(null);
    setLiveFrameUrl(null);
    try {
      const created = await createTask({ goal: goal.trim(), mode });
      const detail = await getTask(created.id);
      setActiveRun(detail);
      setGoal('');
      void refreshWorkspaceData();
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Unable to start task.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleApproval = async (
    runId: string,
    approvalId: string,
    decision: ApprovalDecision,
    note = '',
  ) => {
    await submitApproval(runId, approvalId, decision, note);
    const detail = await getTask(runId);
    setActiveRun(detail);
    void refreshWorkspaceData();
  };

  const handleToggleChaos = async (flag: ChaosFlagKey) => {
    const next = { ...chaosConfig, [flag]: !chaosConfig[flag] };
    setChaosConfig(next);
    const updated = await updateChaos({ [flag]: next[flag] });
    setChaosConfig(updated);
  };

  const handleResetLab = async () => {
    const res = await resetSandbox();
    setLabResetMsg(res.message || 'Sandbox baseline restored cleanly.');
    setTimeout(() => setLabResetMsg(null), 4000);
    await refreshWorkspaceData();
  };

  const handleTriggerEval = async () => {
    setIsRunningEval(true);
    setEvalError(null);
    try {
      const result = await runEvals(evalMode);
      setEvalRuns((prev) => [result, ...prev.filter((r) => r.id !== result.id)]);
      await refreshWorkspaceData();
    } catch (err) {
      setEvalError(err instanceof Error ? err.message : 'Failed to run benchmark suite.');
    } finally {
      setIsRunningEval(false);
    }
  };

  // Public Homepage Route
  if (route === '/') {
    return (
      <HomepageView
        isAuthenticated={isAuthenticated}
        onGoLogin={() => navigate('/login')}
        onEnterDemo={handleEnterDemo}
        onGoOverview={() => navigate('/overview')}
      />
    );
  }

  // Dedicated Sign-In Route
  if (route === '/login') {
    return (
      <AuthView
        onAuthenticated={(sess) => void handleAuthenticated(sess)}
        onBackHome={() => navigate('/')}
      />
    );
  }

  // Header slots mapped strictly per Clean Obsidian view
  let headerLeft: React.ReactNode = null;
  let headerCenter: React.ReactNode | undefined;
  let headerRight: React.ReactNode = null;

  if (route === '/overview') {
    headerLeft = <h1 className="font-title text-page-title text-text-primary">Overview</h1>;
    headerRight = (
      <button
        type="button"
        onClick={() => navigate('/studio')}
        className="inline-flex items-center gap-1.5 rounded-sm bg-accent hover:bg-accent-hover text-on-accent px-3.5 py-1.5 transition-colors duration-state-change"
      >
        <MsIcon name="add" className="text-[16px]" />
        <span className="font-label text-label-sm text-on-accent">New Task</span>
      </button>
    );
  } else if (route === '/studio') {
    headerLeft = (
      <div className="flex items-center gap-4 min-w-0">
        <nav aria-label="Breadcrumb" className="flex items-center gap-2 min-w-0">
          <span className="font-title text-card-title text-text-secondary">Task Studio</span>
          {activeRun && (
            <>
              <span className="text-text-secondary">/</span>
              <span className="font-mono text-mono tabular-nums text-text-primary">
                {activeRun.id.slice(0, 10)}
              </span>
            </>
          )}
        </nav>
        {activeRun && (
          <span className="inline-flex items-center gap-2 px-2.5 py-1 rounded-sm bg-surface border border-border">
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                activeRun.status === 'COMPLETED'
                  ? 'bg-success'
                  : activeRun.status === 'AWAITING_APPROVAL'
                    ? 'bg-warning'
                    : activeRun.status === 'FAILED'
                      ? 'bg-danger'
                      : 'bg-accent'
              }`}
            />
            <span className="font-label text-label-sm text-text-secondary">
              {activeRun.status} ·{' '}
              <span className="font-mono text-mono tabular-nums text-text-primary">
                Step {activeRun.step_count}
              </span>
            </span>
          </span>
        )}
      </div>
    );
    headerCenter = <div className="hidden" />;
    headerRight = (
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => setHistoryOpen((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-sm bg-transparent hover:bg-surface-subtle border border-transparent hover:border-border text-text-secondary hover:text-text-primary px-3 py-1.5 transition-colors duration-state-change"
        >
          <MsIcon name="history" className="text-[16px]" />
          <span className="font-label text-label-sm">History</span>
        </button>
        {isRunActive && activeRun && (
          <button
            type="button"
            onClick={() => void cancelTask(activeRun.id).then(refreshWorkspaceData)}
            className="inline-flex items-center justify-center rounded-sm bg-transparent hover:bg-surface-subtle border border-border hover:border-border-strong text-text-primary px-3 py-1.5 transition-colors duration-state-change"
          >
            <span className="font-label text-label-sm text-text-primary">Cancel</span>
          </button>
        )}
      </div>
    );
  } else if (route === '/playbooks') {
    headerLeft = (
      <h1 className="font-title text-page-title text-text-primary">Playbooks &amp; Automations</h1>
    );
    headerCenter = (
      <div
        role="tablist"
        aria-label="Playbook views"
        className="inline-flex items-center rounded-sm bg-surface border border-border p-0.5"
      >
        {(['playbooks', 'schedules', 'webhooks'] as const).map((t) => (
          <button
            key={t}
            type="button"
            role="tab"
            aria-selected={pbTab === t}
            onClick={() => setPbTab(t)}
            className={`px-3 py-1 rounded-sm font-label text-label-sm capitalize transition-colors duration-state-change ${
              pbTab === t
                ? 'bg-surface-subtle text-text-primary'
                : 'text-text-secondary hover:text-text-primary'
            }`}
          >
            {t}
          </button>
        ))}
      </div>
    );
    headerRight = (
      <button
        type="button"
        onClick={() => setPbModalOpen(true)}
        className="inline-flex items-center gap-1.5 rounded-sm bg-accent hover:bg-accent-hover text-on-accent px-4 py-1.5 transition-colors duration-state-change"
      >
        <MsIcon name="add" className="text-[16px]" />
        <span className="font-label text-label-sm text-on-accent">New Playbook</span>
      </button>
    );
  } else if (route === '/integrations') {
    headerLeft = (
      <h1 className="font-title text-page-title text-text-primary">Integrations &amp; MCP</h1>
    );
    headerCenter = <div className="hidden" />;
    headerRight = (
      <div className="flex items-center gap-3">
        <span className="hidden sm:inline-flex items-center gap-1.5 rounded-sm bg-surface border border-border px-2.5 py-1">
          <MsIcon name="shield" className="text-[15px] text-success" />
          <span className="font-label text-label-sm text-text-secondary">
            {health?.vault_active !== false ? 'AES-GCM Encrypted Vault' : 'Vault Ready'}
          </span>
        </span>
        <button
          type="button"
          onClick={() => setConnectModalOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-sm bg-accent hover:bg-accent-hover text-on-accent px-4 py-1.5 transition-colors duration-state-change"
        >
          <MsIcon name="add" className="text-[16px]" />
          <span className="font-label text-label-sm text-on-accent">Connect Tool</span>
        </button>
      </div>
    );
  } else if (route === '/knowledge') {
    const totalChunks = kbDocs.reduce((acc, d) => acc + d.chunk_count, 0);
    headerLeft = (
      <div className="flex items-center gap-3">
        <h1 className="font-title text-page-title text-text-primary">Knowledge Base</h1>
        <span className="font-mono text-mono tabular-nums text-text-secondary">
          {kbDocs.length} documents · {totalChunks} chunks
        </span>
      </div>
    );
    headerCenter = <div className="hidden" />;
    headerRight = (
      <button
        type="button"
        onClick={() => setKbUploadTrigger((n) => n + 1)}
        className="inline-flex items-center gap-1.5 rounded-sm bg-accent hover:bg-accent-hover text-on-accent px-4 py-1.5 transition-colors duration-state-change"
      >
        <MsIcon name="add" className="text-[16px]" />
        <span className="font-label text-label-sm text-on-accent">Upload File</span>
      </button>
    );
  } else if (route === '/lab') {
    headerLeft = (
      <h1 className="font-title text-page-title text-text-primary">Training &amp; Chaos Lab</h1>
    );
    headerCenter = <div className="hidden" />;
    headerRight = (
      <button
        type="button"
        onClick={() => void handleResetLab()}
        className="inline-flex items-center justify-center rounded-sm bg-transparent hover:bg-surface-subtle border border-border hover:border-border-strong text-text-primary px-4 py-1.5 transition-colors duration-state-change"
      >
        <span className="font-label text-label-sm text-text-primary">Reset Baseline</span>
      </button>
    );
  } else if (route === '/audit-evals') {
    headerLeft = (
      <h1 className="font-title text-page-title text-text-primary">Audit &amp; Evaluations</h1>
    );
    headerCenter = (
      <div
        role="tablist"
        aria-label="Evaluation views"
        className="inline-flex items-center rounded-sm bg-surface border border-border p-0.5"
      >
        {(
          [
            { id: 'benchmark', label: '8-Task Benchmark' },
            { id: 'audit', label: 'Audit Log' },
            { id: 'budgets', label: 'Safety Budgets' },
          ] as const
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={auditTab === t.id}
            onClick={() => setAuditTab(t.id)}
            className={`px-3 py-1 rounded-sm font-label text-label-sm transition-colors duration-state-change ${
              auditTab === t.id
                ? 'bg-surface-subtle text-text-primary'
                : 'text-text-secondary hover:text-text-primary'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
    );
    headerRight =
      auditTab === 'audit' ? (
        <a
          href={getAuditExportUrl('csv')}
          download
          className="inline-flex items-center justify-center gap-1.5 rounded-sm bg-accent hover:bg-accent-hover text-on-accent px-4 py-1.5 transition-colors duration-state-change"
        >
          <span className="font-label text-label-sm text-on-accent">Export CSV</span>
        </a>
      ) : (
        <button
          type="button"
          disabled={isRunningEval}
          onClick={() => void handleTriggerEval()}
          className="inline-flex items-center justify-center gap-1.5 rounded-sm bg-accent hover:bg-accent-hover disabled:opacity-50 text-on-accent px-4 py-1.5 transition-colors duration-state-change"
        >
          <span className="font-label text-label-sm text-on-accent">
            {isRunningEval ? 'Running Suite...' : 'Run Suite'}
          </span>
        </button>
      );
  }

  return (
    <>
      <AppShell
        currentRoute={route}
        onNavigate={(r) => navigate(r)}
        user={user}
        workspace={workspace}
        workspaces={workspaces}
        onSwitchWorkspace={(id) => void handleSwitchWorkspace(id)}
        onCreateWorkspace={handleCreateWorkspace}
        onSignOut={handleSignOut}
        dailyTokensUsed={metrics.daily_tokens_used}
        dailyTokenBudget={metrics.daily_token_budget}
        onOpenPalette={() => setPaletteOpen(true)}
        headerLeft={headerLeft}
        headerCenter={headerCenter}
        headerRight={headerRight}
      >
        {route === '/overview' && (
          <OverviewView
            metrics={metrics}
            runs={runs}
            onOpenRun={(runId) => navigate('/studio', runId)}
            onApprovePending={(runId, aid) => handleApproval(runId, aid, 'approved')}
            onNavigate={(r) => navigate(r)}
          />
        )}

        {route === '/studio' && (
          <TaskStudioView
            activeRun={activeRun}
            runs={runs}
            presets={presets}
            playbooks={playbooks}
            goal={goal}
            onGoalChange={setGoal}
            mode={mode}
            onModeChange={setMode}
            isSubmitting={isSubmitting}
            isRunActive={isRunActive}
            submitError={submitError}
            selectedStepIndex={selectedStepIndex}
            onSelectStep={setSelectedStepIndex}
            liveFrameUrl={liveFrameUrl}
            liveCurrentUrl={liveCurrentUrl}
            historyOpen={historyOpen}
            onCloseHistory={() => setHistoryOpen(false)}
            onSelectRun={(id) => navigate('/studio', id)}
            onSubmitTask={handleRunTask}
            onApprovalDecision={(aid, dec, note) =>
              activeRun ? handleApproval(activeRun.id, aid, dec, note) : Promise.resolve()
            }
            onSaveAsPlaybook={async (runId) => {
              await saveRunAsPlaybook(runId);
              await refreshWorkspaceData();
            }}
          />
        )}

        {route === '/playbooks' && (
          <PlaybooksView
            playbooks={playbooks}
            activeTab={pbTab}
            createModalOpen={pbModalOpen}
            onCloseCreateModal={() => setPbModalOpen(false)}
            onRefresh={refreshWorkspaceData}
            onDispatchedRun={(runId) => navigate('/studio', runId)}
          />
        )}

        {route === '/integrations' && (
          <IntegrationsView
            integrations={integrations}
            mcpTools={mcpTools}
            connectModalOpen={connectModalOpen}
            onCloseConnectModal={() => setConnectModalOpen(false)}
            onRefresh={refreshWorkspaceData}
          />
        )}

        {route === '/knowledge' && (
          <KnowledgeBaseView
            documents={kbDocs}
            uploadTrigger={kbUploadTrigger}
            onRefresh={refreshWorkspaceData}
          />
        )}

        {route === '/lab' && (
          <TrainingLabView
            chaosConfig={chaosConfig}
            onToggleChaos={handleToggleChaos}
            resetMessage={labResetMsg}
          />
        )}

        {route === '/audit-evals' && (
          <AuditEvalsView
            activeTab={auditTab}
            evalRuns={evalRuns}
            isRunningEval={isRunningEval}
            evalError={evalError}
            evalMode={evalMode}
            onEvalModeChange={setEvalMode}
            auditLogs={auditLogs}
            auditQuery={auditQuery}
            onAuditQueryChange={(q) => {
              setAuditQuery(q);
              void listAuditLogs(q).then(setAuditLogs);
            }}
            wsSettings={wsSettings}
            onSettingsUpdated={setWsSettings}
            onInspectRun={(runId) => navigate('/studio', runId)}
          />
        )}
      </AppShell>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onNavigate={(r, runId) => navigate(r, runId)}
        runs={runs}
        playbooks={playbooks}
      />
    </>
  );
};

export default App;
