import React, { useEffect, useMemo, useState } from 'react';
import type { AppRoute, Playbook, RunSummary } from '../types';
import { MsIcon } from './BrandMark';

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onNavigate: (route: AppRoute, runId?: string) => void;
  runs: RunSummary[];
  playbooks: Playbook[];
}

interface PaletteItem {
  id: string;
  label: string;
  meta: string;
  icon: string;
  action: () => void;
}

export const CommandPalette: React.FC<CommandPaletteProps> = ({
  open,
  onClose,
  onNavigate,
  runs,
  playbooks,
}) => {
  const [query, setQuery] = useState('');

  useEffect(() => {
    if (!open) setQuery('');
  }, [open]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (open) onClose();
      } else if (e.key === 'Escape' && open) {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  const items = useMemo<PaletteItem[]>(() => {
    const routes: PaletteItem[] = [
      { id: 'r-overview', label: 'Overview', meta: '/overview', icon: 'grid_view', action: () => onNavigate('/overview') },
      { id: 'r-studio', label: 'Task Studio', meta: '/studio', icon: 'terminal', action: () => onNavigate('/studio') },
      { id: 'r-playbooks', label: 'Playbooks & Schedules', meta: '/playbooks', icon: 'account_tree', action: () => onNavigate('/playbooks') },
      { id: 'r-integrations', label: 'Integrations & MCP', meta: '/integrations', icon: 'hub', action: () => onNavigate('/integrations') },
      { id: 'r-kb', label: 'Knowledge Base', meta: '/knowledge', icon: 'menu_book', action: () => onNavigate('/knowledge') },
      { id: 'r-lab', label: 'Training & Chaos Lab', meta: '/lab', icon: 'science', action: () => onNavigate('/lab') },
      { id: 'r-evals', label: 'Audit & Evaluations', meta: '/audit-evals', icon: 'verified_user', action: () => onNavigate('/audit-evals') },
      { id: 'r-home', label: 'Public Homepage', meta: '/', icon: 'home', action: () => onNavigate('/') },
      { id: 'p-mail', label: 'Open CentrMail Portal', meta: '/sandbox/mail', icon: 'mail', action: () => window.open('/sandbox/mail', '_blank', 'noopener') },
      { id: 'p-erp', label: 'Open LedgerOps ERP', meta: '/sandbox/erp', icon: 'receipt_long', action: () => window.open('/sandbox/erp', '_blank', 'noopener') },
      { id: 'p-ops', label: 'Open OpsDesk CRM', meta: '/sandbox/ops', icon: 'confirmation_number', action: () => window.open('/sandbox/ops', '_blank', 'noopener') },
    ];
    const pbItems: PaletteItem[] = playbooks.slice(0, 5).map((pb) => ({
      id: `pb-${pb.id}`,
      label: `Playbook: ${pb.name}`,
      meta: pb.cron_expr || 'manual',
      icon: 'play_arrow',
      action: () => onNavigate('/playbooks'),
    }));
    const runItems: PaletteItem[] = runs.slice(0, 6).map((r) => ({
      id: `run-${r.id}`,
      label: r.goal.slice(0, 56),
      meta: `${r.status} · ${r.id.slice(0, 8)}`,
      icon: 'history',
      action: () => onNavigate('/studio', r.id),
    }));
    const all = [...routes, ...pbItems, ...runItems];
    const q = query.trim().toLowerCase();
    if (!q) return all;
    return all.filter(
      (i) => i.label.toLowerCase().includes(q) || i.meta.toLowerCase().includes(q),
    );
  }, [onNavigate, playbooks, query, runs]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/65 pt-24 px-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
    >
      <div
        className="w-full max-w-[520px] rounded-md border border-border-strong bg-surface overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-border px-4 py-3">
          <MsIcon name="search" className="text-[17px] text-text-secondary" />
          <input
            type="text"
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to view, run ID, playbook, or sandbox portal..."
            className="w-full bg-transparent text-body text-text-primary placeholder:text-text-muted focus:outline-none"
          />
          <kbd className="rounded-sm border border-border bg-canvas px-1.5 py-0.5 font-mono text-mono text-text-secondary">
            ESC
          </kbd>
        </div>
        <div className="max-h-80 overflow-y-auto divide-y divide-border p-1.5">
          {items.length === 0 ? (
            <p className="px-3 py-6 text-center text-body text-text-secondary">No matches.</p>
          ) : (
            items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  item.action();
                  onClose();
                }}
                className="w-full flex items-center justify-between gap-3 rounded-sm px-3 py-2 text-left hover:bg-surface-subtle transition-colors duration-state-change"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <MsIcon name={item.icon} className="text-[16px] text-text-secondary" />
                  <span className="truncate font-body text-body text-text-primary">{item.label}</span>
                </div>
                <span className="font-mono text-mono text-text-secondary shrink-0">{item.meta}</span>
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
