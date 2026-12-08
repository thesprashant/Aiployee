import type { ChaosConfig, ChaosFlagKey, EvalSummary, RunStep } from './types';

export interface ChaosFlagMeta {
  key: ChaosFlagKey;
  label: string;
  shortLabel: string;
  description: string;
}

export const DEFAULT_CHAOS_CONFIG: ChaosConfig = {
  flaky_erp_503: false,
  dom_selector_drift: false,
  slow_network_delay: false,
  duplicate_invoice_conflict: false,
};

export const CHAOS_FLAGS: ChaosFlagMeta[] = [
  {
    key: 'flaky_erp_503',
    label: 'Flaky ERP 503',
    shortLabel: 'flaky_erp_503',
    description: 'Injects transient HTTP 503 on first LedgerOps invoice submission.',
  },
  {
    key: 'dom_selector_drift',
    label: 'DOM Selector Drift',
    shortLabel: 'dom_selector_drift',
    description: 'Shifts LedgerOps submit button selector to test DOM recovery.',
  },
  {
    key: 'slow_network_delay',
    label: 'Slow Network Delay',
    shortLabel: 'slow_network_delay',
    description: 'Adds latency jitter to portal responses.',
  },
  {
    key: 'duplicate_invoice_conflict',
    label: 'Duplicate Invoice 409',
    shortLabel: 'duplicate_invoice_conflict',
    description: 'Pre-seeds conflicting invoice to test 409 detection & HITL.',
  },
];

export interface StatusBadgeMeta {
  label: string;
  badgeClass: string;
  dotClass: string;
  isActive: boolean;
}

const STATUS_META_MAP: Record<string, StatusBadgeMeta> = {
  QUEUED: {
    label: 'QUEUED',
    badgeClass: 'border-slate-700 bg-slate-800/80 text-slate-300',
    dotClass: 'bg-slate-400',
    isActive: true,
  },
  PLANNING: {
    label: 'PLANNING',
    badgeClass: 'border-indigo-500/40 bg-indigo-500/15 text-indigo-300',
    dotClass: 'bg-indigo-400 animate-pulse',
    isActive: true,
  },
  EXECUTING: {
    label: 'EXECUTING',
    badgeClass: 'border-sky-500/40 bg-sky-500/15 text-sky-300',
    dotClass: 'bg-sky-400 animate-pulse',
    isActive: true,
  },
  OBSERVING: {
    label: 'OBSERVING',
    badgeClass: 'border-cyan-500/40 bg-cyan-500/15 text-cyan-300',
    dotClass: 'bg-cyan-400 animate-pulse',
    isActive: true,
  },
  RECOVERING: {
    label: 'RECOVERING',
    badgeClass: 'border-amber-500/50 bg-amber-500/15 text-amber-300',
    dotClass: 'bg-amber-400 animate-pulse',
    isActive: true,
  },
  AWAITING_APPROVAL: {
    label: 'AWAITING APPROVAL',
    badgeClass: 'border-amber-400/60 bg-amber-500/20 text-amber-200',
    dotClass: 'bg-amber-400 animate-ping',
    isActive: true,
  },
  VERIFYING: {
    label: 'VERIFYING',
    badgeClass: 'border-violet-500/40 bg-violet-500/15 text-violet-300',
    dotClass: 'bg-violet-400 animate-pulse',
    isActive: true,
  },
  COMPLETED: {
    label: 'COMPLETED',
    badgeClass: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
    dotClass: 'bg-emerald-400',
    isActive: false,
  },
  FAILED: {
    label: 'FAILED',
    badgeClass: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
    dotClass: 'bg-rose-400',
    isActive: false,
  },
  CANCELLED: {
    label: 'CANCELLED',
    badgeClass: 'border-slate-600 bg-slate-800/90 text-slate-400',
    dotClass: 'bg-slate-500',
    isActive: false,
  },
};

export function getStatusBadgeMeta(status?: string | null): StatusBadgeMeta {
  const key = (status ?? 'QUEUED').toUpperCase();
  return (
    STATUS_META_MAP[key] ?? {
      label: key,
      badgeClass: 'border-slate-700 bg-slate-800 text-slate-300',
      dotClass: 'bg-slate-400',
      isActive: false,
    }
  );
}

export function resolveScreenshotUrl(
  step?: Pick<RunStep, 'screenshot_url' | 'screenshot_path'> | null,
): string | null {
  if (!step) return null;
  const raw = step.screenshot_url || step.screenshot_path;
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (trimmed.startsWith('http://') || trimmed.startsWith('https://') || trimmed.startsWith('/')) {
    return trimmed;
  }
  const normalized = trimmed.replace(/\\/g, '/');
  const filename = normalized.split('/').pop() ?? normalized;
  return `/api/artifacts/screenshots/${encodeURIComponent(filename)}`;
}

export function formatDurationMs(ms?: number | null): string {
  if (ms === undefined || ms === null || Number.isNaN(ms)) return '0ms';
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

export const formatLatency = formatDurationMs;

export function formatRelativeTime(iso?: string | null): string {
  if (!iso) return '—';
  const ts = new Date(iso).getTime();
  if (Number.isNaN(ts)) return iso;
  const diffSec = Math.max(0, Math.round((Date.now() - ts) / 1000));
  if (diffSec < 60) return `${diffSec}s ago`;
  const diffMin = Math.round(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return `${Math.round(diffHr / 24)}d ago`;
}

export function formatTimestamp(iso?: string | null): string {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function safeJsonPretty(value: unknown): string {
  if (value === undefined || value === null) return '{}';
  if (typeof value === 'string') {
    try {
      const parsed = JSON.parse(value);
      return JSON.stringify(parsed, null, 2);
    } catch {
      return value;
    }
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export function normalizePercent(value?: number | null): number {
  if (value === undefined || value === null || Number.isNaN(value)) return 0;
  // Support both 0..1 ratios and 0..100 percentages
  const pct = value > 0 && value <= 1 ? value * 100 : value;
  return Math.max(0, Math.min(100, Math.round(pct * 10) / 10));
}

export function getCompletionRate(summary: EvalSummary): number {
  if (typeof summary.task_completion_rate === 'number') {
    return normalizePercent(summary.task_completion_rate);
  }
  if (typeof summary.completion_rate === 'number') {
    return normalizePercent(summary.completion_rate);
  }
  if (summary.total_tasks > 0) {
    return normalizePercent((summary.passed_tasks / summary.total_tasks) * 100);
  }
  return 0;
}
