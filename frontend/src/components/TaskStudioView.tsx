import React, { useEffect, useMemo, useState } from 'react';
import type {
  ApprovalDecision,
  Playbook,
  RunDetail,
  RunSummary,
  TaskExecutionMode,
  TaskPreset,
} from '../types';
import { formatLatency, formatRelativeTime, resolveScreenshotUrl } from '../utils';
import { MsIcon } from './BrandMark';

interface TaskStudioViewProps {
  activeRun: RunDetail | null;
  runs: RunSummary[];
  presets: TaskPreset[];
  playbooks: Playbook[];
  goal: string;
  onGoalChange: (val: string) => void;
  mode: TaskExecutionMode;
  onModeChange: (m: TaskExecutionMode) => void;
  isSubmitting: boolean;
  isRunActive: boolean;
  submitError: string | null;
  selectedStepIndex: number | null;
  onSelectStep: (idx: number | null) => void;
  liveFrameUrl: string | null;
  liveCurrentUrl: string | null;
  historyOpen: boolean;
  onCloseHistory: () => void;
  onSelectRun: (runId: string) => void;
  onSubmitTask: () => Promise<void>;
  onApprovalDecision: (approvalId: string, decision: ApprovalDecision, note?: string) => Promise<void>;
  onSaveAsPlaybook: (runId: string) => Promise<void>;
}

type StageTab = 'browser' | 'proof' | 'memory';
type BrowserStageMode = 'capture' | 'portal';

function inferPortalPath(rawUrl?: string | null, goal?: string | null): string | null {
  const urlStr = (rawUrl || '').toLowerCase();
  if (urlStr.includes('/sandbox/erp')) return '/sandbox/erp';
  if (urlStr.includes('/sandbox/ops')) return '/sandbox/ops';
  if (urlStr.includes('/sandbox/mail')) return '/sandbox/mail';
  const g = (goal || '').toLowerCase();
  if (g.includes('ledgerops') || g.includes('invoice')) return '/sandbox/erp';
  if (g.includes('opsdesk') || g.includes('vendor') || g.includes('ticket')) return '/sandbox/ops';
  if (g.includes('centrmail') || g.includes('email')) return '/sandbox/mail';
  return null;
}

export const TaskStudioView: React.FC<TaskStudioViewProps> = ({
  activeRun,
  runs,
  presets,
  playbooks,
  goal,
  onGoalChange,
  mode,
  onModeChange,
  isSubmitting,
  isRunActive,
  submitError,
  selectedStepIndex,
  onSelectStep,
  liveFrameUrl,
  liveCurrentUrl,
  historyOpen,
  onCloseHistory,
  onSelectRun,
  onSubmitTask,
  onApprovalDecision,
  onSaveAsPlaybook,
}) => {
  const [stageTab, setStageTab] = useState<StageTab>('browser');
  const [browserStageMode, setBrowserStageMode] = useState<BrowserStageMode>('capture');
  const [imgBroken, setImgBroken] = useState(false);
  const [expandedSteps, setExpandedSteps] = useState<Record<number, boolean>>({});
  const [playbookMenuOpen, setPlaybookMenuOpen] = useState(false);
  const [hitlNote, setHitlNote] = useState('');
  const [savingPb, setSavingPb] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);

  const steps = activeRun?.steps ?? [];
  const screenshotSteps = useMemo(
    () => steps.filter((s) => Boolean(resolveScreenshotUrl(s))),
    [steps],
  );

  const displayedStep = useMemo(() => {
    if (selectedStepIndex !== null) {
      return steps.find((s) => s.step_index === selectedStepIndex) ?? null;
    }
    return screenshotSteps[screenshotSteps.length - 1] ?? steps[steps.length - 1] ?? null;
  }, [screenshotSteps, selectedStepIndex, steps]);

  const latestScreenshotUrl =
    screenshotSteps.length > 0 ? resolveScreenshotUrl(screenshotSteps[screenshotSteps.length - 1]) : null;

  const activeFrameSrc =
    selectedStepIndex !== null
      ? resolveScreenshotUrl(displayedStep)
      : liveFrameUrl || latestScreenshotUrl;

  useEffect(() => {
    setImgBroken(false);
  }, [activeFrameSrc, activeRun?.id]);

  useEffect(() => {
    setBrowserStageMode('capture');
  }, [activeRun?.id]);

  const portalHref = useMemo(
    () =>
      inferPortalPath(
        (selectedStepIndex !== null ? displayedStep?.current_url : null) ||
          liveCurrentUrl ||
          displayedStep?.current_url,
        activeRun?.goal,
      ),
    [activeRun?.goal, displayedStep?.current_url, liveCurrentUrl, selectedStepIndex],
  );

  const displayUrl =
    (selectedStepIndex !== null && displayedStep?.current_url) ||
    liveCurrentUrl ||
    displayedStep?.current_url ||
    (portalHref && typeof window !== 'undefined' ? `${window.location.origin}${portalHref}` : 'Viewport idle');

  const pendingApproval = useMemo(
    () => (activeRun?.approvals ?? []).find((a) => a.status === 'PENDING') ?? null,
    [activeRun],
  );

  const toggleStepJson = (stepIndex: number) => {
    setExpandedSteps((prev) => ({ ...prev, [stepIndex]: !prev[stepIndex] }));
  };

  const handleSavePlaybook = async () => {
    if (!activeRun) return;
    setSavingPb(true);
    try {
      await onSaveAsPlaybook(activeRun.id);
      setSavedNotice(true);
      setTimeout(() => setSavedNotice(false), 2500);
    } finally {
      setSavingPb(false);
    }
  };

  const cycleMode = () => {
    const order: TaskExecutionMode[] = ['auto', 'llm', 'replay'];
    const idx = order.indexOf(mode);
    onModeChange(order[(idx + 1) % order.length]);
  };

  const stepScrubPos = displayedStep
    ? Math.max(0, steps.findIndex((s) => s.step_index === displayedStep.step_index))
    : 0;

  return (
    <div className="flex-1 w-full flex flex-col lg:flex-row lg:h-[calc(100vh-48px)] lg:max-h-[calc(100vh-48px)] lg:overflow-hidden min-h-0 relative">
      {/* Slide-over Run History Drawer */}
      {historyOpen && (
        <aside
          aria-label="Run history drawer"
          className="fixed inset-y-12 left-[220px] z-30 w-72 bg-surface border-r border-border flex flex-col"
        >
          <div className="px-4 py-3 border-b border-border flex items-center justify-between">
            <span className="font-title text-card-title text-text-primary">Run History</span>
            <button
              type="button"
              onClick={onCloseHistory}
              className="text-text-secondary hover:text-text-primary p-1 rounded-sm"
            >
              <MsIcon name="close" className="text-[16px]" />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto divide-y divide-border p-1.5">
            {runs.length === 0 ? (
              <p className="px-3 py-6 text-center font-body text-body text-text-secondary">
                No recorded runs yet.
              </p>
            ) : (
              runs.map((r) => {
                const isActive = activeRun?.id === r.id;
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => {
                      onSelectRun(r.id);
                      onCloseHistory();
                    }}
                    className={`w-full px-3 py-2.5 rounded-sm text-left flex flex-col gap-1 transition-colors duration-state-change ${
                      isActive ? 'bg-accent-tint' : 'hover:bg-surface-subtle'
                    }`}
                  >
                    <span className="font-body text-body text-text-primary truncate">{r.goal}</span>
                    <div className="flex items-center justify-between font-mono text-mono text-text-secondary">
                      <span>{r.status}</span>
                      <span>{formatRelativeTime(r.created_at)}</span>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </aside>
      )}

      {/* Left Pane (42% — Chronological Agent Thread + Pinned Command Pill) */}
      <section
        aria-label="Agent execution thread"
        className="w-full lg:w-[42%] lg:h-full min-h-[420px] min-h-0 lg:border-r border-border flex flex-col justify-between p-6 gap-4 overflow-hidden"
      >
        <div className="flex-1 min-h-0 overflow-y-auto flex flex-col gap-2 pr-1">
          {!activeRun ? (
            <div className="my-auto py-12 px-4 flex flex-col items-center text-center gap-2">
              <span className="w-8 h-8 rounded-sm bg-surface border border-border flex items-center justify-center">
                <MsIcon name="terminal" className="text-[17px] text-text-secondary" />
              </span>
              <p className="font-title text-card-title text-text-primary">
                Dispatch an autonomous objective
              </p>
              <p className="font-body text-body text-text-secondary max-w-sm">
                Describe what Aiployee should inspect, extract, or reconcile—or type / below to pick
                a saved playbook.
              </p>
            </div>
          ) : (
            <>
              <div className="pb-2 mb-1 border-b border-border flex items-center justify-between gap-2">
                <span className="font-body text-body text-text-secondary truncate">
                  {activeRun.goal}
                </span>
                {activeRun.status === 'COMPLETED' && (
                  <button
                    type="button"
                    disabled={savingPb}
                    onClick={() => void handleSavePlaybook()}
                    className="shrink-0 font-label text-label-sm text-text-secondary hover:text-text-primary border border-border rounded-sm px-2 py-0.5 transition-colors"
                  >
                    {savedNotice ? 'Saved' : savingPb ? 'Saving...' : 'Save Playbook'}
                  </button>
                )}
              </div>

              {steps.length === 0 && isRunActive && (
                <div className="rounded-sm border border-border bg-surface px-3 py-2.5 flex items-center gap-2.5">
                  <span className="w-2 h-2 rounded-full bg-accent animate-pulse" />
                  <span className="font-body text-body text-text-secondary">
                    Planning steps &amp; initializing Playwright browser...
                  </span>
                </div>
              )}

              {steps.map((step) => {
                const isExpanded = Boolean(expandedSteps[step.step_index]);
                const isSelected = selectedStepIndex === step.step_index;
                const iconName = !step.success
                  ? 'error'
                  : step.state === 'RECOVERING'
                    ? 'autorenew'
                    : step.state === 'AWAITING_APPROVAL'
                      ? 'pause_circle'
                      : 'check_circle';
                const iconColor = !step.success
                  ? 'text-danger'
                  : step.state === 'AWAITING_APPROVAL'
                    ? 'text-warning'
                    : 'text-success';

                return (
                  <div
                    key={step.step_index}
                    className={`flex flex-col rounded-sm border transition-colors duration-state-change ${
                      isSelected
                        ? 'border-border-strong bg-surface'
                        : 'border-transparent hover:border-border hover:bg-surface'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        onSelectStep(step.step_index);
                        toggleStepJson(step.step_index);
                      }}
                      className="w-full flex items-center justify-between gap-3 px-3 py-2 text-left"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <MsIcon name={iconName} className={`text-[15px] ${iconColor}`} />
                        <span className="font-body text-body text-text-primary truncate">
                          {step.thought || step.tool_name || step.state}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className="font-mono text-mono tabular-nums text-text-secondary">
                          {formatLatency(step.latency_ms)}
                        </span>
                        <MsIcon
                          name={isExpanded ? 'expand_more' : 'chevron_right'}
                          className="text-[16px] text-text-secondary"
                        />
                      </div>
                    </button>
                    {isExpanded && (
                      <div className="px-9 pb-3 flex flex-col gap-1.5">
                        <div className="font-mono text-mono text-text-secondary">
                          {step.tool_name ?? 'step'} {JSON.stringify(step.tool_args)}
                        </div>
                        {step.observation_text && (
                          <pre className="rounded-sm bg-canvas border border-border p-2 font-mono text-mono text-text-secondary overflow-x-auto max-h-36 whitespace-pre-wrap">
                            {step.observation_text}
                          </pre>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}

              {/* Inline HITL Approval Card */}
              {pendingApproval && (
                <article
                  aria-label="Human approval required"
                  className="mt-2 bg-surface border border-warning/30 rounded-md p-4 flex flex-col gap-3"
                >
                  <header className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="w-1.5 h-1.5 rounded-full bg-warning shrink-0" />
                      <h2 className="font-title text-card-title text-text-primary">
                        {pendingApproval.title}
                      </h2>
                    </div>
                    <span className="font-mono text-mono text-warning">
                      {pendingApproval.risk_level}
                    </span>
                  </header>
                  <p className="font-body text-body text-text-secondary">{pendingApproval.reason}</p>
                  <input
                    type="text"
                    value={hitlNote}
                    onChange={(e) => setHitlNote(e.target.value)}
                    placeholder="Optional reviewer note..."
                    className="w-full rounded-sm bg-canvas border border-border px-2.5 py-1.5 font-body text-body text-text-primary placeholder:text-text-muted focus:border-border-strong focus:outline-none"
                  />
                  <footer className="pt-2 border-t border-border flex items-center justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => void onApprovalDecision(pendingApproval.id, 'rejected', hitlNote)}
                      className="inline-flex items-center justify-center rounded-sm bg-transparent hover:bg-surface-subtle border border-border hover:border-border-strong text-text-primary px-3 py-1.5 transition-colors duration-state-change"
                    >
                      <span className="font-label text-label-sm text-text-primary">Reject</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => void onApprovalDecision(pendingApproval.id, 'approved', hitlNote)}
                      className="inline-flex items-center justify-center rounded-sm bg-success/15 hover:bg-success/25 border border-success/40 text-success px-3 py-1.5 transition-colors duration-state-change"
                    >
                      <span className="font-label text-label-sm text-success">
                        Approve &amp; Resume
                      </span>
                    </button>
                  </footer>
                </article>
              )}

              {/* Final Settlement Banner */}
              {activeRun.status === 'COMPLETED' && activeRun.final_summary && (
                <div className="mt-2 rounded-md border border-success/30 bg-success/5 p-3.5 flex flex-col gap-1">
                  <span className="font-label text-label-sm text-success">
                    Verified Summary · {activeRun.step_count} steps · $
                    {(activeRun.cost_usd ?? 0).toFixed(4)}
                  </span>
                  <p className="font-body text-body text-text-primary">{activeRun.final_summary}</p>
                </div>
              )}
              {activeRun.status === 'FAILED' && activeRun.error_message && (
                <div className="mt-2 rounded-md border border-danger/30 bg-danger/5 p-3.5">
                  <p className="font-body text-body text-danger">{activeRun.error_message}</p>
                </div>
              )}
            </>
          )}
        </div>

        {/* Pinned Bottom Floating Command Pill */}
        <div className="relative shrink-0">
          {playbookMenuOpen && (
            <div className="absolute bottom-full left-0 right-0 mb-2 z-30 rounded-md border border-border-strong bg-surface p-2 max-h-64 overflow-y-auto divide-y divide-border">
              <div className="pb-1.5">
                <span className="px-2 font-label text-label-sm text-text-secondary">
                  Benchmark Presets &amp; Saved Playbooks
                </span>
              </div>
              <div className="pt-1 flex flex-col gap-0.5">
                {presets.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => {
                      onGoalChange(p.goal);
                      setPlaybookMenuOpen(false);
                    }}
                    className="w-full px-2.5 py-1.5 rounded-sm text-left hover:bg-surface-subtle flex items-center justify-between gap-2"
                  >
                    <span className="font-body text-body text-text-primary truncate">
                      {p.id} · {p.name}
                    </span>
                    <span className="font-mono text-mono text-text-secondary shrink-0">
                      {p.badge ?? 'PRESET'}
                    </span>
                  </button>
                ))}
                {playbooks.map((pb) => (
                  <button
                    key={pb.id}
                    type="button"
                    onClick={() => {
                      onGoalChange(pb.goal_template);
                      setPlaybookMenuOpen(false);
                    }}
                    className="w-full px-2.5 py-1.5 rounded-sm text-left hover:bg-surface-subtle flex items-center justify-between gap-2"
                  >
                    <span className="font-body text-body text-text-primary truncate">
                      {pb.name}
                    </span>
                    <span className="font-mono text-mono text-accent shrink-0">SOP</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {submitError && (
            <p className="mb-2 font-label text-label-sm text-danger">{submitError}</p>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (goal.trim() && !isSubmitting) void onSubmitTask();
            }}
            className="bg-surface border border-border focus-within:border-border-strong rounded-lg p-3 flex flex-col gap-2 transition-colors duration-state-change"
          >
            <textarea
              rows={2}
              value={goal}
              onChange={(e) => {
                onGoalChange(e.target.value);
                if (e.target.value === '/') setPlaybookMenuOpen(true);
              }}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === 'Enter' && goal.trim() && !isSubmitting) {
                  e.preventDefault();
                  void onSubmitTask();
                }
              }}
              placeholder="Describe a task or type / for playbooks..."
              className="w-full resize-none bg-transparent border-0 focus:outline-none p-0 font-body text-body text-text-primary placeholder:text-text-secondary"
            />

            <div className="flex items-center justify-between pt-1">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setPlaybookMenuOpen((v) => !v)}
                  className="inline-flex items-center gap-1 rounded-sm bg-surface-subtle border border-border hover:border-border-strong text-text-secondary hover:text-text-primary px-2 py-1 transition-colors duration-state-change"
                >
                  <span className="font-mono text-mono text-text-secondary">/ Playbook</span>
                </button>
                <button
                  type="button"
                  onClick={cycleMode}
                  className="inline-flex items-center gap-1 rounded-sm bg-transparent hover:bg-surface-subtle border border-transparent hover:border-border text-text-secondary hover:text-text-primary px-2 py-1 transition-colors duration-state-change"
                >
                  <span className="font-label text-label-sm text-text-secondary">
                    Mode: {mode === 'auto' ? 'Auto' : mode === 'llm' ? 'Gemini LLM' : 'Replay'}
                  </span>
                </button>
              </div>

              <button
                type="submit"
                disabled={isSubmitting || !goal.trim()}
                aria-label="Run task"
                className="w-7 h-7 rounded-full bg-accent hover:bg-accent-hover disabled:bg-surface-subtle disabled:text-text-muted text-on-accent flex items-center justify-center transition-colors duration-state-change"
              >
                <MsIcon name="arrow_upward" className="text-[16px]" />
              </button>
            </div>
          </form>
        </div>
      </section>

      {/* Right Pane (58% — Unified Live Stage) */}
      <section
        aria-label="Unified live stage"
        className="w-full lg:w-[58%] lg:h-full min-h-[480px] min-h-0 p-6 flex flex-col overflow-hidden"
      >
        <div className="flex-1 min-h-0 bg-surface border border-border rounded-md flex flex-col overflow-hidden">
          <header className="shrink-0 px-4 py-2.5 border-b border-border flex flex-wrap items-center justify-between gap-3">
            <div role="tablist" aria-label="Stage view" className="flex items-center gap-1">
              {(
                [
                  { id: 'browser', label: 'Browser View' },
                  { id: 'proof', label: 'Verification Proof' },
                  { id: 'memory', label: 'Memory' },
                ] as const
              ).map((tab) => {
                const active = stageTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setStageTab(tab.id)}
                    className={`px-3 py-1 rounded-sm border transition-colors duration-state-change ${
                      active
                        ? 'bg-surface-subtle text-text-primary border-border'
                        : 'bg-transparent text-text-secondary hover:text-text-primary border-transparent'
                    }`}
                  >
                    <span className="font-label text-label-sm">{tab.label}</span>
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-2 min-w-0">
              {stageTab === 'browser' && portalHref && (
                <div className="inline-flex items-center rounded-sm bg-canvas border border-border p-0.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => setBrowserStageMode('capture')}
                    className={`px-2 py-0.5 rounded-sm font-mono text-mono transition-colors ${
                      browserStageMode === 'capture'
                        ? 'bg-surface-subtle text-text-primary'
                        : 'text-text-secondary hover:text-text-primary'
                    }`}
                  >
                    Capture
                  </button>
                  <button
                    type="button"
                    onClick={() => setBrowserStageMode('portal')}
                    className={`px-2 py-0.5 rounded-sm font-mono text-mono transition-colors ${
                      browserStageMode === 'portal'
                        ? 'bg-surface-subtle text-text-primary'
                        : 'text-text-secondary hover:text-text-primary'
                    }`}
                  >
                    Live Portal
                  </button>
                </div>
              )}
              <div className="flex items-center gap-1.5 rounded-sm bg-canvas border border-border px-2.5 py-1 max-w-[280px]">
                <span className="w-1.5 h-1.5 rounded-full bg-success shrink-0" />
                <span className="font-mono text-mono text-text-secondary truncate">{displayUrl}</span>
              </div>
            </div>
          </header>

          {stageTab === 'browser' && (
            <div className="flex-1 min-h-0 flex flex-col justify-between bg-canvas p-5 gap-3 overflow-hidden">
              <div className="relative flex-1 min-h-[340px] w-full rounded-md border border-border bg-surface overflow-hidden">
                {browserStageMode === 'portal' && portalHref ? (
                  <iframe
                    title="Live Sandbox Portal"
                    src={portalHref}
                    className="absolute inset-0 w-full h-full border-0 bg-white"
                  />
                ) : activeFrameSrc && !imgBroken ? (
                  <img
                    src={activeFrameSrc}
                    onError={() => setImgBroken(true)}
                    alt={`Browser capture for step ${displayedStep?.step_index ?? 1}`}
                    className="absolute inset-0 w-full h-full object-contain p-1"
                  />
                ) : activeRun && displayedStep ? (
                  <div className="absolute inset-0 overflow-y-auto p-6 flex flex-col justify-between gap-4">
                    <div className="flex flex-col gap-3">
                      <div className="flex items-center justify-between gap-3 pb-3 border-b border-border">
                        <div className="flex items-center gap-2 min-w-0">
                          <MsIcon name="terminal" className="text-[18px] text-accent shrink-0" />
                          <span className="font-title text-card-title text-text-primary truncate">
                            {displayedStep.tool_name || displayedStep.state}
                          </span>
                          <span className="font-mono text-mono text-text-secondary shrink-0">
                            · Step {displayedStep.step_index}
                          </span>
                        </div>
                        <span className="font-mono text-mono text-text-secondary shrink-0">
                          {formatLatency(displayedStep.latency_ms)}
                        </span>
                      </div>
                      {displayedStep.thought && (
                        <p className="font-body text-body text-text-primary">
                          {displayedStep.thought}
                        </p>
                      )}
                      {Object.keys(displayedStep.tool_args ?? {}).length > 0 && (
                        <pre className="rounded-sm bg-canvas border border-border p-3 font-mono text-mono text-text-secondary overflow-x-auto max-h-28 whitespace-pre-wrap">
                          {JSON.stringify(displayedStep.tool_args, null, 2)}
                        </pre>
                      )}
                      {displayedStep.observation_text && (
                        <pre className="rounded-sm bg-canvas border border-border p-3 font-mono text-mono text-text-primary overflow-y-auto max-h-48 whitespace-pre-wrap">
                          {displayedStep.observation_text}
                        </pre>
                      )}
                    </div>
                    {portalHref && (
                      <div className="flex items-center justify-between pt-3 border-t border-border">
                        <span className="font-body text-body text-text-secondary">
                          REST/PDF step active — preview the live sandbox portal UI anytime.
                        </span>
                        <button
                          type="button"
                          onClick={() => setBrowserStageMode('portal')}
                          className="shrink-0 px-3 py-1.5 rounded-sm bg-surface-subtle hover:bg-canvas border border-border hover:border-border-strong font-label text-label-sm text-text-primary transition-colors"
                        >
                          Open Live Portal
                        </button>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="absolute inset-0 p-8 flex flex-col items-center justify-center text-center gap-2">
                    <MsIcon name={isRunActive ? 'sync' : 'web'} className={`text-[28px] ${isRunActive ? 'text-accent animate-spin' : 'text-text-muted'}`} />
                    <p className="font-title text-card-title text-text-primary max-w-md">
                      {isRunActive ? 'Executing Live Autonomous Run...' : 'Playwright Chromium Viewport Ready'}
                    </p>
                    <p className="font-body text-body text-text-secondary max-w-md">
                      {isRunActive
                        ? 'Live step observations and Chromium screenshots stream here automatically as steps finish.'
                        : 'Live DOM screenshots stream here automatically as Aiployee navigates CentrMail, LedgerOps, OpsDesk, or external HTTPS pages.'}
                    </p>
                  </div>
                )}
              </div>

              <div className="shrink-0 flex items-center justify-between pt-1">
                <span className="font-mono text-mono text-text-secondary">
                  Playwright Chromium · 1280×800
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={steps.length === 0 || stepScrubPos <= 0}
                    onClick={() => onSelectStep(steps[Math.max(0, stepScrubPos - 1)]?.step_index ?? null)}
                    className="px-2 py-0.5 rounded-sm border border-border text-mono font-mono text-text-secondary hover:text-text-primary disabled:opacity-40"
                  >
                    Prev
                  </button>
                  <span className="font-mono text-mono tabular-nums text-text-primary">
                    Step {steps.length > 0 ? stepScrubPos + 1 : 0} / {steps.length}
                  </span>
                  <button
                    type="button"
                    disabled={steps.length === 0 || stepScrubPos >= steps.length - 1}
                    onClick={() =>
                      onSelectStep(steps[Math.min(steps.length - 1, stepScrubPos + 1)]?.step_index ?? null)
                    }
                    className="px-2 py-0.5 rounded-sm border border-border text-mono font-mono text-text-secondary hover:text-text-primary disabled:opacity-40"
                  >
                    Next
                  </button>
                  <button
                    type="button"
                    onClick={() => onSelectStep(null)}
                    className={`px-2 py-0.5 rounded-sm border font-mono text-mono ${
                      selectedStepIndex === null
                        ? 'border-accent/40 bg-accent-tint text-text-primary'
                        : 'border-border text-text-secondary hover:text-text-primary'
                    }`}
                  >
                    Live
                  </button>
                </div>
              </div>
            </div>
          )}

          {stageTab === 'proof' && (
            <div className="flex-1 min-h-0 bg-canvas p-6 overflow-y-auto">
              {!activeRun?.verification ? (
                <p className="font-body text-body text-text-secondary">
                  Verification assertions appear automatically once execution finishes.
                </p>
              ) : (
                <div className="flex flex-col gap-4">
                  <div className="rounded-md border border-border bg-surface divide-y divide-border">
                    {activeRun.verification.checks.map((chk, i) => (
                      <div key={i} className="px-4 py-3 flex items-center justify-between gap-4">
                        <div className="flex items-center gap-2.5 min-w-0">
                          <MsIcon
                            name={chk.passed ? 'check_circle' : 'error'}
                            className={`text-[16px] ${chk.passed ? 'text-success' : 'text-danger'}`}
                          />
                          <div className="min-w-0">
                            <p className="font-body text-body text-text-primary">{chk.name}</p>
                            <p className="font-mono text-mono text-text-secondary truncate">
                              Expected: {chk.expected}
                            </p>
                          </div>
                        </div>
                        <span
                          className={`font-mono text-mono tabular-nums shrink-0 ${
                            chk.passed ? 'text-success' : 'text-danger'
                          }`}
                        >
                          {chk.actual}
                        </span>
                      </div>
                    ))}
                  </div>
                  {activeRun.verification.evidence.length > 0 && (
                    <div className="rounded-md border border-border bg-surface p-4 flex flex-col gap-1.5">
                      <span className="font-label text-label-sm text-text-secondary">
                        Verification Evidence
                      </span>
                      {activeRun.verification.evidence.map((ev, idx) => (
                        <span key={idx} className="font-mono text-mono text-text-primary">
                          {ev}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {stageTab === 'memory' && (
            <div className="flex-1 min-h-0 bg-canvas p-6 overflow-y-auto flex flex-col gap-5">
              <div className="rounded-md border border-border bg-surface divide-y divide-border">
                {Object.keys(activeRun?.working_memory ?? {}).length === 0 ? (
                  <p className="px-4 py-4 font-body text-body text-text-secondary">
                    No structured working memory captured for this run yet.
                  </p>
                ) : (
                  Object.entries(activeRun?.working_memory ?? {}).map(([k, v]) => (
                    <div key={k} className="px-4 py-3 flex items-center justify-between gap-4">
                      <span className="font-mono text-mono text-text-secondary">{k}</span>
                      <span className="font-mono text-mono text-text-primary truncate max-w-[65%]">
                        {typeof v === 'string' ? v : JSON.stringify(v)}
                      </span>
                    </div>
                  ))
                )}
              </div>

              {(activeRun?.episodic_lessons ?? []).length > 0 && (
                <div className="flex flex-col gap-2">
                  <span className="font-label text-label-sm text-text-secondary">
                    Active Episodic Lessons
                  </span>
                  <div className="rounded-md border border-border bg-surface divide-y divide-border">
                    {activeRun?.episodic_lessons?.map((ln, idx) => (
                      <div key={idx} className="px-4 py-2.5 font-mono text-mono text-text-primary">
                        {ln}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </section>
    </div>
  );
};
