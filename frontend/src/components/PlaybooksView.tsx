import React, { useState } from 'react';
import {
  createPlaybook,
  deletePlaybook,
  runPlaybook,
  updatePlaybook,
} from '../api';
import type { Playbook, TaskExecutionMode } from '../types';
import { MsIcon } from './BrandMark';

interface PlaybooksViewProps {
  playbooks: Playbook[];
  activeTab: 'playbooks' | 'schedules' | 'webhooks';
  createModalOpen: boolean;
  onCloseCreateModal: () => void;
  onRefresh: () => Promise<void>;
  onDispatchedRun: (runId: string) => void;
}

function renderGoalTokens(template: string) {
  const parts = template.split(/(\{\{[a-zA-Z0-9_]+\}\})/g);
  return parts.map((part, idx) =>
    part.startsWith('{{') && part.endsWith('}}') ? (
      <span
        key={idx}
        className="font-mono text-mono text-text-primary bg-canvas border border-border rounded-sm px-1.5 py-0.5 mx-0.5"
      >
        {part}
      </span>
    ) : (
      <React.Fragment key={idx}>{part}</React.Fragment>
    ),
  );
}

export const PlaybooksView: React.FC<PlaybooksViewProps> = ({
  playbooks,
  activeTab,
  createModalOpen,
  onCloseCreateModal,
  onRefresh,
  onDispatchedRun,
}) => {
  const [runTarget, setRunTarget] = useState<Playbook | null>(null);
  const [varValues, setVarValues] = useState<Record<string, string>>({});
  const [dispatchingId, setDispatchingId] = useState<string | null>(null);

  // Create form state
  const [newName, setNewName] = useState('');
  const [newGoal, setNewGoal] = useState(
    'Find the latest invoice from {{vendor}} in CentrMail, extract its PDF, and submit to {{erp_target}}.',
  );
  const [newMode, setNewMode] = useState<TaskExecutionMode>('auto');
  const [newCron, setNewCron] = useState('0 9 * * 1-5');
  const [newSchedEnabled, setNewSchedEnabled] = useState(true);
  const [newWebhookEnabled, setNewWebhookEnabled] = useState(true);
  const [saving, setSaving] = useState(false);

  const handleOpenRun = (pb: Playbook) => {
    const defaults: Record<string, string> = {};
    pb.variables.forEach((v) => {
      defaults[v] =
        v === 'vendor'
          ? 'Apex Cloud Systems'
          : v === 'erp_target'
            ? 'LedgerOps'
            : v === 'ticket_id'
              ? 'TKT-401'
              : '';
    });
    setVarValues(defaults);
    setRunTarget(pb);
  };

  const handleConfirmRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!runTarget) return;
    setDispatchingId(runTarget.id);
    try {
      const res = await runPlaybook(runTarget.id, varValues);
      setRunTarget(null);
      await onRefresh();
      onDispatchedRun(res.run_id);
    } finally {
      setDispatchingId(null);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || !newGoal.trim()) return;
    setSaving(true);
    try {
      await createPlaybook({
        name: newName,
        goal_template: newGoal,
        mode: newMode,
        cron_expr: newCron.trim() || null,
        schedule_enabled: newSchedEnabled,
        enable_webhook: newWebhookEnabled,
      });
      setNewName('');
      onCloseCreateModal();
      await onRefresh();
    } finally {
      setSaving(false);
    }
  };

  const handleToggleSchedule = async (pb: Playbook) => {
    await updatePlaybook(pb.id, { schedule_enabled: !pb.schedule_enabled });
    await onRefresh();
  };

  const handleDelete = async (pbId: string) => {
    await deletePlaybook(pbId);
    await onRefresh();
  };

  return (
    <div className="max-w-[1100px] w-full mx-auto p-page-pad flex flex-col gap-6">
      {activeTab === 'playbooks' && (
        <section aria-label="Playbooks" className="grid grid-cols-1 md:grid-cols-2 gap-card-pad items-stretch">
          {playbooks.map((pb) => (
            <article
              key={pb.id}
              className="bg-surface border border-border hover:border-border-strong rounded-md p-card-pad flex flex-col justify-between gap-5 h-full transition-colors duration-state-change"
            >
              <div className="flex flex-col gap-2.5">
                <h2 className="font-title text-card-title text-text-primary">{pb.name}</h2>
                <p className="font-body text-body text-text-secondary leading-relaxed">
                  {renderGoalTokens(pb.goal_template)}
                </p>
              </div>

              <footer className="pt-3 border-t border-border flex items-center justify-between gap-3">
                <span className="font-label text-label-sm text-text-secondary">
                  {pb.cron_expr ? (
                    <>
                      Cron <span className="font-mono text-mono tabular-nums">{pb.cron_expr}</span>
                    </>
                  ) : pb.webhook_trigger_id ? (
                    'On webhook'
                  ) : (
                    'Manual trigger'
                  )}{' '}
                  · <span className="text-success">{pb.last_run_status || 'Ready'}</span>
                </span>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    disabled={dispatchingId === pb.id}
                    onClick={() => handleOpenRun(pb)}
                    className="inline-flex items-center justify-center rounded-sm bg-transparent hover:bg-surface-subtle border border-transparent hover:border-border text-text-primary px-3 py-1 transition-colors duration-state-change"
                  >
                    <span className="font-label text-label-sm text-text-primary">Run</span>
                  </button>
                  <button
                    type="button"
                    aria-label="Delete playbook"
                    title="Delete playbook"
                    onClick={() => void handleDelete(pb.id)}
                    className="w-7 h-7 rounded-sm bg-transparent hover:bg-surface-subtle text-text-secondary hover:text-danger flex items-center justify-center transition-colors duration-state-change"
                  >
                    <MsIcon name="delete_outline" className="text-[16px]" />
                  </button>
                </div>
              </footer>
            </article>
          ))}
        </section>
      )}

      {activeTab === 'schedules' && (
        <section aria-label="Schedules" className="bg-surface border border-border rounded-md divide-y divide-border">
          {playbooks.filter((p) => p.cron_expr).length === 0 ? (
            <p className="px-4 py-6 text-center font-body text-body text-text-secondary">
              No cron-scheduled playbooks configured.
            </p>
          ) : (
            playbooks
              .filter((p) => p.cron_expr)
              .map((pb) => (
                <div key={pb.id} className="px-5 py-3.5 flex items-center justify-between gap-4">
                  <div className="flex flex-col gap-0.5">
                    <span className="font-body text-body text-text-primary">{pb.name}</span>
                    <span className="font-mono text-mono tabular-nums text-text-secondary">
                      {pb.cron_expr} · Next: {pb.next_run_at ? pb.next_run_at.slice(0, 16).replace('T', ' ') : 'Paused'}
                    </span>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={pb.schedule_enabled}
                    onClick={() => void handleToggleSchedule(pb)}
                    className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border transition-colors duration-state-change ${
                      pb.schedule_enabled
                        ? 'border-accent bg-accent'
                        : 'border-border-strong bg-canvas'
                    }`}
                  >
                    <span
                      className={`pointer-events-none inline-block h-4 w-4 rounded-full transition-transform duration-state-change ${
                        pb.schedule_enabled
                          ? 'translate-x-4 translate-y-[1px] bg-on-accent'
                          : 'translate-x-0.5 translate-y-[1px] bg-text-secondary'
                      }`}
                    />
                  </button>
                </div>
              ))
          )}
        </section>
      )}

      {activeTab === 'webhooks' && (
        <section aria-label="Webhooks" className="bg-surface border border-border rounded-md divide-y divide-border">
          {playbooks.filter((p) => p.webhook_url).length === 0 ? (
            <p className="px-4 py-6 text-center font-body text-body text-text-secondary">
              Enable webhook ingress on any playbook to generate a signed trigger URL.
            </p>
          ) : (
            playbooks
              .filter((p) => p.webhook_url)
              .map((pb) => (
                <div key={pb.id} className="px-5 py-3.5 flex flex-wrap items-center justify-between gap-4">
                  <div className="flex flex-col gap-0.5">
                    <span className="font-body text-body text-text-primary">{pb.name}</span>
                    <span className="font-mono text-mono text-text-secondary">
                      POST {pb.webhook_url} · {pb.webhook_secret_preview}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      if (pb.webhook_url) {
                        void navigator.clipboard?.writeText(window.location.origin + pb.webhook_url);
                      }
                    }}
                    className="rounded-sm border border-border hover:border-border-strong px-3 py-1 font-label text-label-sm text-text-primary"
                  >
                    Copy URL
                  </button>
                </div>
              ))
          )}
        </section>
      )}

      {/* Variable Run Modal */}
      {runTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 px-4"
          onClick={() => setRunTarget(null)}
        >
          <form
            onSubmit={(e) => void handleConfirmRun(e)}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md bg-surface border border-border-strong rounded-md p-6 flex flex-col gap-4"
          >
            <h2 className="font-title text-card-title text-text-primary">
              Run Playbook · {runTarget.name}
            </h2>
            {runTarget.variables.length === 0 ? (
              <p className="font-body text-body text-text-secondary">
                Dispatch this playbook immediately into Task Studio.
              </p>
            ) : (
              runTarget.variables.map((v) => (
                <label key={v} className="flex flex-col gap-1">
                  <span className="font-mono text-mono text-text-secondary">{`{{${v}}}`}</span>
                  <input
                    type="text"
                    value={varValues[v] ?? ''}
                    onChange={(e) => setVarValues((prev) => ({ ...prev, [v]: e.target.value }))}
                    className="rounded-sm bg-canvas border border-border px-3 py-2 font-body text-body text-text-primary focus:border-border-strong focus:outline-none"
                  />
                </label>
              ))
            )}
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setRunTarget(null)}
                className="rounded-sm border border-border px-3 py-1.5 font-label text-label-sm text-text-secondary hover:text-text-primary"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={dispatchingId !== null}
                className="rounded-sm bg-accent hover:bg-accent-hover px-4 py-1.5 font-label text-label-sm text-on-accent"
              >
                Dispatch Run
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Create Playbook Modal */}
      {createModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 px-4"
          onClick={onCloseCreateModal}
        >
          <form
            onSubmit={(e) => void handleCreate(e)}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-lg bg-surface border border-border-strong rounded-md p-6 flex flex-col gap-4"
          >
            <h2 className="font-title text-page-title text-text-primary">New Playbook SOP</h2>
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-sm text-text-secondary">Name</span>
              <input
                type="text"
                required
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Weekly Vendor Settlement Audit"
                className="rounded-sm bg-canvas border border-border px-3 py-2 font-body text-body text-text-primary focus:border-border-strong focus:outline-none"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-sm text-text-secondary">
                Goal Template (use {`{{var}}`} for dynamic parameters)
              </span>
              <textarea
                rows={3}
                required
                value={newGoal}
                onChange={(e) => setNewGoal(e.target.value)}
                className="rounded-sm bg-canvas border border-border px-3 py-2 font-body text-body text-text-primary focus:border-border-strong focus:outline-none"
              />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="flex flex-col gap-1">
                <span className="font-label text-label-sm text-text-secondary">Cron Schedule</span>
                <input
                  type="text"
                  value={newCron}
                  onChange={(e) => setNewCron(e.target.value)}
                  placeholder="0 9 * * 1-5"
                  className="rounded-sm bg-canvas border border-border px-3 py-2 font-mono text-mono text-text-primary focus:border-border-strong focus:outline-none"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="font-label text-label-sm text-text-secondary">Mode</span>
                <select
                  value={newMode}
                  onChange={(e) => setNewMode(e.target.value as TaskExecutionMode)}
                  className="rounded-sm bg-canvas border border-border px-3 py-2 font-body text-body text-text-primary focus:border-border-strong focus:outline-none"
                >
                  <option value="auto">Auto</option>
                  <option value="llm">Gemini LLM</option>
                  <option value="replay">Replay</option>
                </select>
              </label>
            </div>
            <div className="flex items-center gap-6">
              <label className="flex items-center gap-2 font-label text-label-sm text-text-secondary">
                <input
                  type="checkbox"
                  checked={newSchedEnabled}
                  onChange={(e) => setNewSchedEnabled(e.target.checked)}
                />
                Enable Cron Schedule
              </label>
              <label className="flex items-center gap-2 font-label text-label-sm text-text-secondary">
                <input
                  type="checkbox"
                  checked={newWebhookEnabled}
                  onChange={(e) => setNewWebhookEnabled(e.target.checked)}
                />
                Create Signed Webhook URL
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={onCloseCreateModal}
                className="rounded-sm border border-border px-3 py-1.5 font-label text-label-sm text-text-secondary hover:text-text-primary"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-sm bg-accent hover:bg-accent-hover px-4 py-1.5 font-label text-label-sm text-on-accent"
              >
                {saving ? 'Saving...' : 'Create Playbook'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
