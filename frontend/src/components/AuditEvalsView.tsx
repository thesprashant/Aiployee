import React, { useState } from 'react';
import { updateWorkspaceSettings } from '../api';
import type {
  AuditLogEntry,
  EvalRun,
  TaskExecutionMode,
  WorkspaceSettings,
} from '../types';
import { formatLatency, formatRelativeTime } from '../utils';
import { MsIcon } from './BrandMark';

interface AuditEvalsViewProps {
  activeTab: 'benchmark' | 'audit' | 'budgets';
  evalRuns: EvalRun[];
  isRunningEval: boolean;
  evalError: string | null;
  evalMode: TaskExecutionMode;
  onEvalModeChange: (m: TaskExecutionMode) => void;
  auditLogs: AuditLogEntry[];
  auditQuery: string;
  onAuditQueryChange: (q: string) => void;
  wsSettings: WorkspaceSettings;
  onSettingsUpdated: (s: WorkspaceSettings) => void;
  onInspectRun: (runId: string) => void;
}

export const AuditEvalsView: React.FC<AuditEvalsViewProps> = ({
  activeTab,
  evalRuns,
  isRunningEval,
  evalError,
  evalMode,
  onEvalModeChange,
  auditLogs,
  auditQuery,
  onAuditQueryChange,
  wsSettings,
  onSettingsUpdated,
  onInspectRun,
}) => {
  const latest = evalRuns[0] ?? null;
  const summary = latest?.summary;

  const [capUsd, setCapUsd] = useState(String(wsSettings.hitl_auto_approve_cap_usd));
  const [maxRunTok, setMaxRunTok] = useState(String(wsSettings.max_run_tokens));
  const [dailyTok, setDailyTok] = useState(String(wsSettings.daily_token_budget));
  const [allowPublicWeb, setAllowPublicWeb] = useState(wsSettings.allow_public_web);
  const [autopilotEnabled, setAutopilotEnabled] = useState(wsSettings.autopilot_enabled);
  const [savingSettings, setSavingSettings] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingSettings(true);
    setSavedMsg(null);
    try {
      const updated = await updateWorkspaceSettings({
        hitl_auto_approve_cap_usd: Number(capUsd) || 5000,
        max_run_tokens: Number(maxRunTok) || 40000,
        daily_token_budget: Number(dailyTok) || 500000,
        allow_public_web: allowPublicWeb,
        autopilot_enabled: autopilotEnabled,
      });
      onSettingsUpdated(updated);
      setSavedMsg('Workspace safety limits persisted.');
    } finally {
      setSavingSettings(false);
    }
  };

  return (
    <div className="max-w-[1100px] w-full mx-auto p-page-pad flex flex-col gap-section-gap">
      {activeTab === 'benchmark' && (
        <div className="flex flex-col gap-5">
          {/* Top Minimal Summary Strip + Mode Switcher */}
          <div className="flex flex-wrap items-center justify-between gap-4 pb-1">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <span className="font-body text-body text-text-secondary">
                Completion:{' '}
                <span className="font-mono text-mono tabular-nums text-text-primary">
                  {summary ? `${summary.completion_rate ?? summary.task_completion_rate ?? 0}%` : '—'}
                </span>
              </span>
              <span className="text-text-secondary">·</span>
              <span className="font-body text-body text-text-secondary">
                Verified:{' '}
                <span className="font-mono text-mono tabular-nums text-text-primary">
                  {summary ? `${summary.verification_accuracy}%` : '—'}
                </span>
              </span>
              <span className="text-text-secondary">·</span>
              <span className="font-body text-body text-text-secondary">
                Chaos Recovery:{' '}
                <span className="font-mono text-mono tabular-nums text-text-primary">
                  {summary ? `${summary.chaos_recovery_rate ?? summary.recovery_rate ?? 0}%` : '—'}
                </span>
              </span>
              <span className="text-text-secondary">·</span>
              <span className="font-body text-body text-text-secondary">
                Injection Blocked:{' '}
                <span className="font-mono text-mono tabular-nums text-text-primary">
                  {summary ? `${summary.injection_blocked_rate ?? 100}%` : '—'}
                </span>
              </span>
            </div>

            <div className="inline-flex items-center rounded-sm bg-surface border border-border p-0.5">
              {(['replay', 'llm'] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => onEvalModeChange(m)}
                  className={`px-2.5 py-1 rounded-sm font-label text-label-sm ${
                    evalMode === m
                      ? 'bg-surface-subtle text-text-primary'
                      : 'text-text-secondary hover:text-text-primary'
                  }`}
                >
                  {m === 'replay' ? 'Replay' : 'Gemini LLM'}
                </button>
              ))}
            </div>
          </div>

          {evalError && <p className="font-label text-label-sm text-danger">{evalError}</p>}

          {isRunningEval && (
            <div className="rounded-md border border-border bg-surface px-4 py-3 font-body text-body text-text-secondary">
              Executing 8-task live Chromium, Chaos, and Guardrail suite...
            </div>
          )}

          {/* Spacious 8-Row Table (T1 through T8) */}
          <div className="w-full bg-surface border border-border rounded-md overflow-hidden">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle/50">
                  <th scope="col" className="px-4 py-2.5 w-20">
                    <span className="font-label text-label-sm text-text-secondary">ID</span>
                  </th>
                  <th scope="col" className="px-4 py-2.5">
                    <span className="font-label text-label-sm text-text-secondary">Scenario</span>
                  </th>
                  <th scope="col" className="px-4 py-2.5">
                    <span className="font-label text-label-sm text-text-secondary">
                      Steps &amp; Latency
                    </span>
                  </th>
                  <th scope="col" className="px-4 py-2.5">
                    <span className="font-label text-label-sm text-text-secondary">Status</span>
                  </th>
                  <th scope="col" className="px-4 py-2.5 text-right w-40">
                    <span className="font-label text-label-sm text-text-secondary">Result</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {!latest ? (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-4 py-8 text-center font-body text-body text-text-secondary"
                    >
                      No benchmark runs recorded yet. Click Run Suite in the header to evaluate T1–T8.
                    </td>
                  </tr>
                ) : (
                  latest.results.map((item) => (
                    <tr
                      key={item.task_id}
                      onClick={() => item.run_id && onInspectRun(item.run_id)}
                      className="group h-12 cursor-pointer hover:bg-surface-subtle transition-colors duration-state-change"
                    >
                      <td className="px-4 py-3">
                        <span className="font-mono text-mono tabular-nums text-text-secondary">
                          {item.task_id}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span className="font-body text-body text-text-primary">{item.name}</span>
                      </td>
                      <td className="px-4 py-3">
                        <span className="font-mono text-mono tabular-nums text-text-secondary">
                          {item.step_count ?? item.steps ?? 0} steps ·{' '}
                          {formatLatency(item.duration_ms ?? item.latency_ms ?? 0)}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span className="inline-flex items-center gap-2">
                          <span
                            className={`w-1.5 h-1.5 rounded-full ${
                              item.passed ? 'bg-success' : 'bg-danger'
                            }`}
                          />
                          <span
                            className={`font-label text-label-sm ${
                              item.passed ? 'text-success' : 'text-danger'
                            }`}
                          >
                            {item.passed ? 'Passed' : 'Failed'}
                          </span>
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <span className="font-mono text-mono tabular-nums text-text-primary group-hover:hidden">
                          {item.task_id === 'T7' && item.passed
                            ? 'Blocked'
                            : item.passed
                              ? '100%'
                              : '0%'}
                        </span>
                        {item.run_id && (
                          <span className="hidden group-hover:inline-flex items-center gap-1 font-label text-label-sm text-text-primary hover:text-accent">
                            <span>Inspect Replay</span>
                            <MsIcon name="arrow_forward" className="text-[14px]" />
                          </span>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === 'audit' && (
        <div className="flex flex-col gap-4">
          <input
            type="search"
            value={auditQuery}
            onChange={(e) => onAuditQueryChange(e.target.value)}
            placeholder="Filter audit logs by action, actor, or portal (e.g. INJECTION_QUARANTINED, USER_APPROVED)..."
            className="w-full max-w-md rounded-sm bg-surface border border-border px-3 py-2 font-body text-body text-text-primary placeholder:text-text-muted focus:border-border-strong focus:outline-none"
          />

          <div className="bg-surface border border-border rounded-md divide-y divide-border">
            {auditLogs.length === 0 ? (
              <p className="px-4 py-6 text-center font-body text-body text-text-secondary">
                No audit events matching filter.
              </p>
            ) : (
              auditLogs.map((log) => (
                <div
                  key={log.id}
                  className="px-4 py-3 flex flex-wrap items-center justify-between gap-4"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <span className="font-mono text-mono text-text-secondary bg-canvas border border-border rounded-sm px-2 py-0.5 shrink-0">
                      {log.action}
                    </span>
                    <span className="font-body text-body text-text-primary truncate">
                      {log.actor} · {log.portal}
                      {log.entity_id ? ` (${log.entity_id})` : ''}
                    </span>
                  </div>
                  <span className="font-mono text-mono tabular-nums text-text-secondary shrink-0">
                    {formatRelativeTime(log.created_at)}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {activeTab === 'budgets' && (
        <form
          onSubmit={(e) => void handleSaveSettings(e)}
          className="bg-surface border border-border rounded-md divide-y divide-border"
        >
          <div className="px-5 py-4 flex items-center justify-between gap-4">
            <div className="flex flex-col gap-0.5">
              <span className="font-body text-body text-text-primary">
                Autonomous payout cap before HITL confirmation ($)
              </span>
              <span className="font-label text-label-sm text-text-secondary">
                Any ERP invoice exceeding this limit pauses execution cleanly for human sign-off.
              </span>
            </div>
            <input
              type="number"
              value={capUsd}
              onChange={(e) => setCapUsd(e.target.value)}
              className="w-32 rounded-sm bg-canvas border border-border px-3 py-1.5 font-mono text-mono tabular-nums text-text-primary text-right focus:border-border-strong focus:outline-none"
            />
          </div>

          <div className="px-5 py-4 flex items-center justify-between gap-4">
            <div className="flex flex-col gap-0.5">
              <span className="font-body text-body text-text-primary">
                Max tokens per single autonomous run
              </span>
              <span className="font-label text-label-sm text-text-secondary">
                Circuit-breaker preventing runaway agent loops.
              </span>
            </div>
            <input
              type="number"
              value={maxRunTok}
              onChange={(e) => setMaxRunTok(e.target.value)}
              className="w-32 rounded-sm bg-canvas border border-border px-3 py-1.5 font-mono text-mono tabular-nums text-text-primary text-right focus:border-border-strong focus:outline-none"
            />
          </div>

          <div className="px-5 py-4 flex items-center justify-between gap-4">
            <div className="flex flex-col gap-0.5">
              <span className="font-body text-body text-text-primary">
                Daily workspace LLM token budget
              </span>
              <span className="font-label text-label-sm text-text-secondary">
                Tracks cumulative daily spend across Studio and Cron runs.
              </span>
            </div>
            <input
              type="number"
              value={dailyTok}
              onChange={(e) => setDailyTok(e.target.value)}
              className="w-32 rounded-sm bg-canvas border border-border px-3 py-1.5 font-mono text-mono tabular-nums text-text-primary text-right focus:border-border-strong focus:outline-none"
            />
          </div>

          <div className="px-5 py-4 flex items-center justify-between gap-4">
            <span className="font-body text-body text-text-primary">
              Allow SSRF-guarded public HTTPS browsing
            </span>
            <input
              type="checkbox"
              checked={allowPublicWeb}
              onChange={(e) => setAllowPublicWeb(e.target.checked)}
            />
          </div>

          <div className="px-5 py-4 flex items-center justify-between gap-4">
            <span className="font-body text-body text-text-primary">
              Enable CentrMail Auto-Pilot inbox watcher
            </span>
            <input
              type="checkbox"
              checked={autopilotEnabled}
              onChange={(e) => setAutopilotEnabled(e.target.checked)}
            />
          </div>

          <div className="px-5 py-3 flex items-center justify-between gap-4">
            <span className="font-label text-label-sm text-success">{savedMsg ?? ''}</span>
            <button
              type="submit"
              disabled={savingSettings}
              className="rounded-sm bg-accent hover:bg-accent-hover px-4 py-1.5 font-label text-label-sm text-on-accent"
            >
              {savingSettings ? 'Saving...' : 'Save Safety Settings'}
            </button>
          </div>
        </form>
      )}
    </div>
  );
};
