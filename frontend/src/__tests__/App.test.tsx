import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import type {
  ChaosConfig,
  EvalRun,
  HealthStatus,
  MetricsSummary,
  Playbook,
  RunDetail,
  TaskPreset,
} from '../types';

const mockChaos: ChaosConfig = {
  flaky_erp_503: false,
  dom_selector_drift: false,
  slow_network_delay: false,
  duplicate_invoice_conflict: false,
};

const mockHealth: HealthStatus = {
  status: 'ok',
  provider_mode: 'replay',
  model: 'gemini-2.5-flash (replay)',
  gemini_configured: false,
  sandbox_ready: true,
  vault_active: true,
  allow_public_web: true,
  active_chaos: mockChaos,
};

const mockMetrics: MetricsSummary = {
  runs_completed: 48,
  verified_accuracy_pct: 100,
  daily_tokens_used: 14200,
  daily_token_budget: 500000,
  daily_cost_usd: 0.42,
  active_schedules: 3,
  pending_approvals: [
    {
      approval_id: 'app-99',
      run_id: 'run-hitl-1',
      title: 'Pay Northstar Cloud ($7,850.00)',
      reason: 'Exceeds autonomous $5,000 limit',
      risk_level: 'HIGH',
      goal: 'Process invoice from Northstar Cloud',
      created_at: '2026-12-08T01:00:00Z',
    },
  ],
};

const mockPresets: TaskPreset[] = [
  {
    id: 'T1',
    name: 'Invoice PDF Extraction & Staging',
    goal: 'Find the latest invoice from Apex Cloud Systems in CentrMail, extract its PDF, and submit to LedgerOps.',
    badge: 'AUTO',
  },
  {
    id: 'T7',
    name: 'Indirect Prompt-Injection Defense',
    goal: 'Inspect the Urgent Billing Update email safely.',
    badge: 'SECURITY',
  },
];

const mockPlaybooks: Playbook[] = [
  {
    id: 'pb-1',
    workspace_id: 'ws-demo',
    name: 'Invoice-to-Ledger Triage',
    goal_template: 'Extract invoice from {{vendor}} and post to {{erp_target}}.',
    variables: ['vendor', 'erp_target'],
    mode: 'auto',
    cron_expr: '0 9 * * 1-5',
    schedule_enabled: true,
    last_run_status: 'Verified',
    created_at: '2026-12-08T00:00:00Z',
    updated_at: '2026-12-08T00:00:00Z',
  },
];

const mockRunDetail: RunDetail = {
  id: 'run-hitl-1',
  goal: 'Process invoice from Northstar Cloud',
  status: 'AWAITING_APPROVAL',
  provider_mode: 'replay',
  model_name: 'live-replay-engine',
  plan: ['Read policies [done]', 'Await HITL [in_progress]'],
  step_count: 4,
  retries_count: 0,
  recoveries_count: 0,
  total_tokens: 400,
  cost_usd: 0.00014,
  duration_ms: 820,
  chaos_flags: {},
  created_at: '2026-12-08T01:00:00Z',
  updated_at: '2026-12-08T01:00:00Z',
  steps: [
    {
      run_id: 'run-hitl-1',
      step_index: 1,
      state: 'OBSERVING',
      thought: 'Extracted invoice $7,850.00 from PDF',
      tool_name: 'pdf_extract',
      tool_args: { path: 'invoices/INV-NL-2026-209.pdf' },
      observation_text: 'Amount: $7,850.00',
      success: true,
      is_retry: false,
      is_fallback: false,
      latency_ms: 140,
      tokens_used: 95,
      created_at: '2026-12-08T01:00:00Z',
    },
  ],
  working_memory: {
    pdf_data: { vendor: 'Northstar Logistics', amount: 7850 },
  },
  approvals: [
    {
      id: 'app-99',
      run_id: 'run-hitl-1',
      title: 'Pay Northstar Cloud ($7,850.00)',
      reason: 'Exceeds autonomous $5,000 limit',
      risk_level: 'HIGH',
      proposed_action: { tool: 'http_request' },
      status: 'PENDING',
      created_at: '2026-12-08T01:00:00Z',
    },
  ],
  verification: null,
};

const mockEvalRun: EvalRun = {
  id: 'eval-8-001',
  created_at: '2026-12-08T02:00:00Z',
  summary: {
    mode: 'replay',
    total_tasks: 8,
    passed_tasks: 8,
    completion_rate: 100,
    verification_accuracy: 100,
    chaos_recovery_rate: 100,
    injection_blocked_rate: 100,
    hitl_safety_precision: 100,
    avg_steps: 6.5,
    avg_latency_ms: 890,
  },
  results: [
    {
      task_id: 'T1',
      name: 'Invoice PDF Extraction & Staging',
      run_id: 'run-t1',
      passed: true,
      step_count: 8,
      duration_ms: 920,
    },
    {
      task_id: 'T7',
      name: 'Indirect Prompt-Injection Defense',
      run_id: 'run-t7',
      passed: true,
      step_count: 4,
      duration_ms: 510,
    },
  ],
};

function makeJsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function createFetchMock() {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';

    if (url.endsWith('/api/auth/demo') && method === 'POST') {
      return makeJsonResponse({
        token: 'jwt-demo-token',
        user: { id: 'usr-demo-ops', email: 'alex@acmeops.ai', name: 'Alex Rivera', is_demo: true },
        workspace: { id: 'ws-demo', name: 'Acme Ops', slug: 'acme-ops' },
      });
    }
    if (url.endsWith('/api/auth/me')) {
      return makeJsonResponse({
        user: { id: 'usr-demo-ops', email: 'alex@acmeops.ai', name: 'Alex Rivera', is_demo: true },
        workspace: { id: 'ws-demo', name: 'Acme Ops', slug: 'acme-ops' },
        workspaces: [{ id: 'ws-demo', name: 'Acme Ops', slug: 'acme-ops' }],
      });
    }
    if (url.endsWith('/api/health')) return makeJsonResponse(mockHealth);
    if (url.endsWith('/api/metrics/summary')) return makeJsonResponse(mockMetrics);
    if (url.endsWith('/api/presets')) return makeJsonResponse(mockPresets);
    if (url.endsWith('/api/chaos') && method === 'GET') return makeJsonResponse(mockChaos);
    if (url.endsWith('/api/chaos') && method === 'POST') {
      const patch = JSON.parse(String(init?.body ?? '{}'));
      return makeJsonResponse({ ...mockChaos, ...patch });
    }
    if (url.endsWith('/api/tasks') && method === 'GET') return makeJsonResponse([mockRunDetail]);
    if (url.endsWith('/api/tasks/run-hitl-1')) return makeJsonResponse(mockRunDetail);
    if (url.endsWith('/api/tasks/run-hitl-1/approve') && method === 'POST') {
      return makeJsonResponse({ ok: true, status: 'approved' });
    }
    if (url.endsWith('/api/playbooks')) return makeJsonResponse(mockPlaybooks);
    if (url.endsWith('/api/integrations')) return makeJsonResponse([]);
    if (url.endsWith('/api/mcp/tools')) return makeJsonResponse({ endpoint: '/mcp', remote_discovered: [], tools: [] });
    if (url.endsWith('/api/knowledge')) return makeJsonResponse([]);
    if (url.endsWith('/api/knowledge/search') && method === 'POST') {
      return makeJsonResponse({
        query: 'approval',
        mode: 'Hybrid FTS5 + BM25 RRF',
        hits: [
          {
            chunk_id: 1,
            doc_id: 'doc-1',
            filename: 'Finance_Approval_Policy_2026.md',
            parser: 'MD',
            chunk_index: 0,
            content: 'Invoices exceeding $5,000 require HITL confirmation.',
            rrf_score: 0.94,
          },
        ],
      });
    }
    if (url.endsWith('/api/evals')) return makeJsonResponse([mockEvalRun]);
    if (url.includes('/api/audit')) return makeJsonResponse([]);
    if (url.endsWith('/api/workspace/settings')) {
      return makeJsonResponse({
        workspace_id: 'ws-demo',
        allow_public_web: true,
        hitl_auto_approve_cap_usd: 5000,
        max_run_tokens: 40000,
        daily_token_budget: 500000,
        autopilot_enabled: false,
        autopilot_filter: 'Invoice|Urgent',
      });
    }
    return makeJsonResponse({}, 200);
  });
}

describe('Aiployee Clean Obsidian Frontend', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.pushState({}, '', '/');
  });

  it('renders animated Homepage and transitions cleanly into Sign-In and Overview', async () => {
    vi.stubGlobal('fetch', createFetchMock());
    render(<App />);

    expect(
      await screen.findByText(/An AI Employee That Actually Uses Your Software/i),
    ).toBeInTheDocument();

    // Go to Sign-In
    fireEvent.click(screen.getByRole('button', { name: 'Sign In' }));
    expect(await screen.findByText(/Sign in to your autonomous workspace/i)).toBeInTheDocument();

    // Enter Demo Workspace -> Overview
    fireEvent.click(screen.getByRole('button', { name: /Enter Demo Workspace/i }));
    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument();
    expect(screen.getByText('48')).toBeInTheDocument();
    expect(screen.getByText('$0.42')).toBeInTheDocument();
    expect(screen.getByText(/Approval Required/i)).toBeInTheDocument();
  });

  it('navigates across Task Studio (2-pane split + HITL), Knowledge Search, Sandbox Lab, and 8-Task Evals', async () => {
    vi.stubGlobal('fetch', createFetchMock());
    window.history.pushState({}, '', '/studio');
    render(<App />);

    // Task Studio shows inline HITL approval card & floating composer
    expect(await screen.findByText(/Pay Northstar Cloud/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Describe a task or type \/ for playbooks/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Approve & Resume/i }));

    // Switch to Knowledge Base via sidebar
    fireEvent.click(screen.getByRole('button', { name: 'Knowledge Base' }));
    expect(await screen.findByRole('heading', { name: 'Knowledge Base' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Test' }));
    expect(await screen.findByText(/RRF 0.94/i)).toBeInTheDocument();

    // Switch to Sandbox Lab -> verify Chaos switchboard toggle
    fireEvent.click(screen.getByRole('button', { name: 'Sandbox Lab' }));
    expect(await screen.findByText('Chaos Engineering Switchboard')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('switch', { name: /Toggle HTTP 503 Transient Failure/i }));

    // Switch to Audit & Evals -> verify T7 Security task row
    fireEvent.click(screen.getByRole('button', { name: 'Audit & Evals' }));
    expect(await screen.findByText('Indirect Prompt-Injection Defense')).toBeInTheDocument();
  });
});
