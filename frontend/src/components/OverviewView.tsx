import React from 'react';
import type { AppRoute, MetricsSummary, RunSummary } from '../types';
import { formatRelativeTime } from '../utils';
import { MsIcon } from './BrandMark';

interface OverviewViewProps {
  metrics: MetricsSummary;
  runs: RunSummary[];
  onOpenRun: (runId: string) => void;
  onApprovePending: (runId: string, approvalId: string) => Promise<void>;
  onNavigate: (route: AppRoute) => void;
}

function getStatusDisplay(status: RunSummary['status']): {
  dotClass: string;
  textClass: string;
  label: string;
} {
  switch (status) {
    case 'COMPLETED':
      return { dotClass: 'bg-success', textClass: 'text-success', label: 'Verified' };
    case 'AWAITING_APPROVAL':
      return { dotClass: 'bg-warning', textClass: 'text-warning', label: 'Awaiting Approval' };
    case 'FAILED':
    case 'CANCELLED':
      return { dotClass: 'bg-danger', textClass: 'text-danger', label: status === 'CANCELLED' ? 'Cancelled' : 'Failed' };
    default:
      return { dotClass: 'bg-accent', textClass: 'text-text-primary', label: 'Running' };
  }
}

export const OverviewView: React.FC<OverviewViewProps> = ({
  metrics,
  runs,
  onOpenRun,
  onApprovePending,
}) => {
  const firstPending = metrics.pending_approvals[0] ?? null;

  return (
    <div className="max-w-[1100px] w-full mx-auto p-page-pad flex flex-col gap-section-gap">
      {/* Block 1: Quiet Attention Banner (only when an HITL gate is paused) */}
      {firstPending && (
        <section
          aria-label="Pending approval"
          className="rounded-md border border-warning/30 bg-warning/5 px-4 py-2.5 flex flex-wrap items-center justify-between gap-4"
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="w-1.5 h-1.5 rounded-full bg-warning shrink-0" aria-hidden="true" />
            <p className="font-body text-body text-text-primary truncate">
              Approval Required · {firstPending.title}{' '}
              <span className="text-text-secondary">({firstPending.reason.slice(0, 72)})</span>
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => onOpenRun(firstPending.run_id)}
              className="inline-flex items-center justify-center rounded-sm bg-transparent hover:bg-surface-subtle border border-border hover:border-border-strong text-text-primary px-3 py-1 transition-colors duration-state-change"
            >
              <span className="font-label text-label-sm text-text-primary">Review</span>
            </button>
            <button
              type="button"
              onClick={() => void onApprovePending(firstPending.run_id, firstPending.approval_id)}
              className="inline-flex items-center justify-center rounded-sm bg-surface-subtle hover:bg-surface border border-warning/40 hover:border-warning text-warning px-3 py-1 transition-colors duration-state-change"
            >
              <span className="font-label text-label-sm text-warning">Approve</span>
            </button>
          </div>
        </section>
      )}

      {/* Block 2: 3-Column Minimal KPI Row */}
      <section aria-label="Key metrics" className="grid grid-cols-1 md:grid-cols-3 gap-lg items-stretch">
        <article className="bg-surface border border-border rounded-md p-card-pad flex flex-col justify-between gap-3 h-full">
          <span className="font-label text-label-sm text-text-secondary">Runs Completed</span>
          <p className="font-mono kpi-figure tabular-nums text-text-primary">
            {metrics.runs_completed}
          </p>
        </article>

        <article className="bg-surface border border-border rounded-md p-card-pad flex flex-col justify-between gap-3 h-full">
          <span className="font-label text-label-sm text-text-secondary">Verified Accuracy</span>
          <p className="font-mono kpi-figure tabular-nums text-text-primary">
            {metrics.verified_accuracy_pct}%
          </p>
        </article>

        <article className="bg-surface border border-border rounded-md p-card-pad flex flex-col justify-between gap-3 h-full">
          <span className="font-label text-label-sm text-text-secondary">Daily Token Cost</span>
          <p className="font-mono kpi-figure tabular-nums text-text-primary">
            ${metrics.daily_cost_usd.toFixed(2)}
          </p>
        </article>
      </section>

      {/* Block 3: Clean Recent Tasks Table (5 columns max) */}
      <section aria-label="Recent tasks" className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h2 className="font-title text-card-title text-text-primary">Recent Tasks</h2>
          <span className="font-mono text-mono tabular-nums text-text-secondary">
            {metrics.active_schedules} active schedules
          </span>
        </div>

        <div className="w-full bg-surface border border-border rounded-md overflow-hidden">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-border bg-surface-subtle/50">
                <th scope="col" className="px-4 py-2.5">
                  <span className="font-label text-label-sm text-text-secondary">Task</span>
                </th>
                <th scope="col" className="px-4 py-2.5">
                  <span className="font-label text-label-sm text-text-secondary">Run ID</span>
                </th>
                <th scope="col" className="px-4 py-2.5">
                  <span className="font-label text-label-sm text-text-secondary">Status</span>
                </th>
                <th scope="col" className="px-4 py-2.5 text-right">
                  <span className="font-label text-label-sm text-text-secondary">Cost</span>
                </th>
                <th scope="col" className="px-4 py-2.5 text-right">
                  <span className="font-label text-label-sm text-text-secondary">When</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {runs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center font-body text-body text-text-secondary">
                    No tasks recorded yet. Click + New Task to launch an autonomous workflow.
                  </td>
                </tr>
              ) : (
                runs.slice(0, 10).map((run) => {
                  const st = getStatusDisplay(run.status);
                  return (
                    <tr
                      key={run.id}
                      onClick={() => onOpenRun(run.id)}
                      className="group h-12 cursor-pointer hover:bg-surface-subtle transition-colors duration-state-change"
                    >
                      <td className="px-4 py-3 max-w-[360px]">
                        <span className="font-body text-body text-text-primary truncate block">
                          {run.goal}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span className="font-mono text-mono tabular-nums text-text-secondary">
                          {run.id.slice(0, 10)}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span className="inline-flex items-center gap-2">
                          <span className={`w-1.5 h-1.5 rounded-full ${st.dotClass} shrink-0`} aria-hidden="true" />
                          <span className={`font-label text-label-sm ${st.textClass}`}>{st.label}</span>
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <span className="font-mono text-mono tabular-nums text-text-primary">
                          ${(run.cost_usd ?? 0).toFixed(4)}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center justify-end gap-3">
                          <span className="font-mono text-mono tabular-nums text-text-secondary group-hover:hidden">
                            {formatRelativeTime(run.created_at)}
                          </span>
                          <span className="hidden group-hover:inline-flex items-center gap-1 font-label text-label-sm text-text-primary hover:text-accent">
                            <span>Open</span>
                            <MsIcon name="arrow_forward" className="text-[14px]" />
                          </span>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
