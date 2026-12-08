import React, { useState } from 'react';
import { BrandMark, MsIcon } from './BrandMark';

interface HomepageViewProps {
  onGoLogin: () => void;
  onEnterDemo: () => Promise<void>;
  isAuthenticated: boolean;
  onGoOverview: () => void;
}

const MARQUEE_ITEMS = [
  { label: 'Playwright Chromium', dot: 'bg-accent' },
  { label: 'AES-GCM Vault', dot: 'bg-success' },
  { label: 'Prompt-Injection Guard', dot: 'bg-warning' },
  { label: 'Hybrid RRF Knowledge Base', dot: 'bg-accent' },
  { label: 'MCP Server /mcp', dot: 'bg-success' },
  { label: 'Cron Playbooks', dot: 'bg-accent' },
  { label: 'Chaos Recovery 100%', dot: 'bg-success' },
];

export const HomepageView: React.FC<HomepageViewProps> = ({
  onGoLogin,
  onEnterDemo,
  isAuthenticated,
  onGoOverview,
}) => {
  const [selectedTier, setSelectedTier] = useState<'AUTO' | 'CONFIRM' | 'BLOCK'>('CONFIRM');
  const [bootingDemo, setBootingDemo] = useState(false);

  const handleCardMouseMove = (e: React.MouseEvent<HTMLElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty('--mx', `${e.clientX - rect.left}px`);
    e.currentTarget.style.setProperty('--my', `${e.clientY - rect.top}px`);
  };

  const handleBootDemo = async () => {
    setBootingDemo(true);
    try {
      await onEnterDemo();
    } finally {
      setBootingDemo(false);
    }
  };

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-canvas text-text-primary flex flex-col">
      {/* 1. Sticky Translucent Glass Navbar (60px) */}
      <header className="sticky top-0 z-50 h-[60px] w-full bg-canvas/85 backdrop-blur-md border-b border-border">
        <div className="max-w-[1200px] h-full mx-auto px-4 sm:px-6 flex items-center justify-between gap-2 sm:gap-4">
          <a href="#top" className="flex items-center gap-2 sm:gap-2.5 shrink-0">
            <span className="w-7 h-7 rounded-sm bg-surface-subtle border border-border-strong flex items-center justify-center shrink-0">
              <BrandMark size={14} />
            </span>
            <span className="font-title text-card-title text-text-primary">Aiployee</span>
            <span className="hidden sm:inline-flex font-mono text-mono text-text-secondary bg-surface border border-border rounded-sm px-1.5 py-0.5">
              v2.0
            </span>
          </a>

          <nav aria-label="Homepage sections" className="hidden md:flex items-center gap-8">
            <a
              href="#workflow"
              className="font-body text-body text-text-secondary hover:text-text-primary transition-colors duration-state-change"
            >
              Workflow
            </a>
            <a
              href="#capabilities"
              className="font-body text-body text-text-secondary hover:text-text-primary transition-colors duration-state-change"
            >
              Capabilities
            </a>
            <a
              href="#security"
              className="font-body text-body text-text-secondary hover:text-text-primary transition-colors duration-state-change"
            >
              Security
            </a>
            <a
              href="#benchmarks"
              className="font-body text-body text-text-secondary hover:text-text-primary transition-colors duration-state-change"
            >
              Benchmarks
            </a>
          </nav>

          <div className="flex items-center gap-2 sm:gap-3 shrink-0">
            <button
              type="button"
              onClick={isAuthenticated ? onGoOverview : onGoLogin}
              className="inline-flex items-center justify-center rounded-sm bg-transparent hover:bg-surface-subtle border border-border hover:border-border-strong text-text-primary px-2.5 sm:px-3 py-1.5 transition-colors duration-state-change"
            >
              <span className="font-label text-label-sm text-text-primary">
                {isAuthenticated ? 'Overview' : 'Sign In'}
              </span>
            </button>
            <button
              type="button"
              disabled={bootingDemo}
              onClick={() => (isAuthenticated ? onGoOverview() : void handleBootDemo())}
              className="inline-flex items-center justify-center gap-1.5 rounded-sm bg-accent hover:bg-accent-hover border border-accent hover:border-border-strong text-on-accent px-3 sm:px-4 py-1.5 transition-colors duration-state-change"
            >
              <span className="font-label text-label-sm text-on-accent whitespace-nowrap">
                {bootingDemo ? 'Launching...' : 'Launch Workspace'}
              </span>
              <MsIcon name="arrow_forward" className="hidden sm:inline-block text-[15px]" />
            </button>
          </div>
        </div>
      </header>

      <main id="top" className="w-full overflow-x-hidden flex-1">
        {/* 2. Animated Hero Section */}
        <section className="relative min-h-[760px] w-full pt-16 pb-20 px-6 flex flex-col items-center justify-center overflow-hidden">
          <div className="hero-dot-grid absolute inset-0 pointer-events-none" aria-hidden="true" />
          <div className="hero-spotlight absolute inset-0 pointer-events-none" aria-hidden="true" />
          <div className="scan-beam absolute top-0 left-0 right-0 h-px pointer-events-none" aria-hidden="true" />

          <div className="relative z-10 max-w-[1100px] w-full mx-auto flex flex-col items-center text-center gap-6">
            <div className="inline-flex items-center gap-2 rounded-full bg-surface border border-border px-3.5 py-1.5">
              <span className="relative flex h-2 w-2" aria-hidden="true">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-success opacity-75" />
                <span className="relative inline-flex rounded-full h-2 w-2 bg-success" />
              </span>
              <span className="font-label text-label-sm text-text-secondary">
                Autonomous Browser · Guardrails · Human-on-the-Loop
              </span>
            </div>

            <h1 className="display-headline font-title text-text-primary max-w-4xl text-balance">
              An AI Employee That Actually Uses Your Software — With Proof.
            </h1>

            <p className="font-body text-body text-text-secondary max-w-2xl text-pretty">
              Reads invoices, navigates browsers via Playwright, passes strict prompt-injection &amp;
              numeric guardrails, pauses for your approval, and verifies every mutation.
            </p>

            <div className="flex flex-col items-center gap-3 pt-2">
              <div className="flex flex-wrap items-center justify-center gap-3">
                <button
                  type="button"
                  onClick={onGoLogin}
                  className="inline-flex items-center justify-center gap-2 rounded-sm bg-accent hover:bg-accent-hover text-on-accent px-5 py-2.5 transition-colors duration-state-change"
                >
                  <span className="font-label text-label-sm text-on-accent">
                    Get Started / Sign In
                  </span>
                  <MsIcon name="arrow_forward" className="text-[16px]" />
                </button>
                <button
                  type="button"
                  disabled={bootingDemo}
                  onClick={() => void handleBootDemo()}
                  className="inline-flex items-center justify-center rounded-sm bg-surface hover:bg-surface-subtle border border-border hover:border-border-strong text-text-primary px-5 py-2.5 transition-colors duration-state-change"
                >
                  <span className="font-label text-label-sm text-text-primary">
                    {bootingDemo ? 'Booting Workspace...' : 'Try Interactive Demo Workspace'}
                  </span>
                </button>
              </div>
              <span className="font-mono text-mono text-text-secondary">
                Includes Live Chromium Lab · Zero External Setup
              </span>
            </div>

            {/* Interactive Animated Hero Centerpiece (Split-Pane Live Simulation Card) */}
            <div className="w-full mt-8 text-left">
              <div className="beam-border-wrap">
                <div className="bg-surface rounded-lg overflow-hidden flex flex-col lg:flex-row min-h-[380px]">
                  {/* Left Mini-Pane (40%) */}
                  <div className="w-full lg:w-[40%] border-b lg:border-b-0 lg:border-r border-border p-5 flex flex-col justify-between gap-4 bg-surface">
                    <div className="flex items-center justify-between border-b border-border pb-3">
                      <span className="font-mono text-mono text-text-secondary">
                        RUN-8F2A · LIVE TRACE
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="w-1.5 h-1.5 rounded-full bg-warning" aria-hidden="true" />
                        <span className="font-mono text-mono text-warning">HITL PAUSE</span>
                      </span>
                    </div>

                    <div className="flex flex-col gap-3">
                      <div className="rounded-sm bg-canvas border border-border px-3 py-2.5 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <MsIcon name="check_circle" className="text-[15px] text-success" />
                          <span className="font-label text-label-sm text-text-primary truncate">
                            Step 1: Parsed CentrMail PDF · $1,250.00
                          </span>
                        </div>
                        <span className="font-mono text-mono text-success shrink-0">[Done]</span>
                      </div>

                      <div className="rounded-sm bg-canvas border border-border px-3 py-2.5 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <MsIcon name="shield" className="text-[15px] text-success" />
                          <span className="font-label text-label-sm text-text-primary truncate">
                            Step 2: Prompt-Injection Scan Passed
                          </span>
                        </div>
                        <span className="font-mono text-mono text-success shrink-0">[Verified]</span>
                      </div>

                      <div className="rounded-sm bg-warning/5 border border-warning/40 px-3 py-2.5 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="w-2 h-2 rounded-full bg-warning animate-pulse shrink-0" />
                          <span className="font-label text-label-sm text-text-primary truncate">
                            Step 3: Paused at LedgerOps Payment
                          </span>
                        </div>
                        <span className="font-mono text-mono text-warning shrink-0">[HITL]</span>
                      </div>

                      <div className="rounded-sm bg-canvas border border-border px-3 py-2.5 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <MsIcon name="fact_check" className="text-[15px] text-success" />
                          <span className="font-label text-label-sm text-text-primary truncate">
                            Step 4: Independent SQLite + PDF Verification
                          </span>
                        </div>
                        <span className="font-mono text-mono text-success shrink-0">[Verified]</span>
                      </div>
                    </div>
                  </div>

                  {/* Right Mini-Pane (60%) */}
                  <div className="w-full lg:w-[60%] bg-canvas p-5 flex flex-col justify-between gap-4 min-w-0">
                    <div className="flex items-center justify-between gap-3 border-b border-border pb-3 min-w-0">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="w-2 h-2 rounded-full bg-border-strong shrink-0" />
                        <span className="w-2 h-2 rounded-full bg-border-strong shrink-0" />
                        <span className="w-2 h-2 rounded-full bg-border-strong shrink-0" />
                        <span className="font-mono text-mono text-text-secondary ml-1 truncate">
                          http://localhost:8000/sandbox/erp
                        </span>
                      </div>
                      <span className="font-mono text-mono tabular-nums text-success bg-success/10 border border-success/30 rounded-sm px-2 py-0.5 shrink-0">
                        142ms · 0 Errors
                      </span>
                    </div>

                    <div className="flex-1 rounded-md border border-border bg-surface p-5 flex flex-col justify-between gap-4 relative">
                      <div className="flex items-center justify-between">
                        <span className="font-title text-card-title text-text-primary">
                          LedgerOps · Disbursement #PAY-4091
                        </span>
                        <span className="font-mono text-mono tabular-nums text-text-secondary">
                          INV-2026-088
                        </span>
                      </div>

                      <div className="grid grid-cols-2 gap-4 py-2 border-y border-border">
                        <div className="flex flex-col gap-1">
                          <span className="font-label text-label-sm text-text-secondary">Payee</span>
                          <span className="font-body text-body text-text-primary">
                            Northstar Cloud Inc.
                          </span>
                        </div>
                        <div className="flex flex-col gap-1 text-right">
                          <span className="font-label text-label-sm text-text-secondary">Amount</span>
                          <span className="font-mono text-mono tabular-nums text-text-primary">
                            $1,250.00
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center justify-between gap-4 pt-1">
                        <span className="inline-flex items-center gap-1.5 rounded-sm bg-success/10 border border-success/30 px-2.5 py-1">
                          <MsIcon name="check_circle" className="text-[14px] text-success" />
                          <span className="font-label text-label-sm text-success">
                            PDF Match Verified
                          </span>
                        </span>

                        <div className="relative inline-flex items-center">
                          <div className="rounded-sm bg-accent border border-accent px-3.5 py-1.5 text-on-accent flex items-center gap-1.5">
                            <span className="font-label text-label-sm text-on-accent">
                              Invoice Submit
                            </span>
                          </div>
                          <span
                            className="demo-cursor material-symbols-outlined text-[20px] text-text-primary absolute -bottom-3 -right-3 pointer-events-none"
                            aria-hidden="true"
                          >
                            near_me
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 3. Animated Capability Strip / Infinite Marquee */}
        <section
          aria-label="Core capabilities"
          className="w-full border-y border-border bg-surface/50 py-4 overflow-hidden"
        >
          <div className="marquee-track flex items-center gap-10">
            {[0, 1].map((dup) => (
              <div
                key={dup}
                className="flex items-center gap-10 shrink-0"
                aria-hidden={dup === 1 ? true : undefined}
              >
                {MARQUEE_ITEMS.map((item) => (
                  <span
                    key={`${dup}-${item.label}`}
                    className="inline-flex items-center gap-2 font-mono text-mono text-text-secondary"
                  >
                    <span className={`w-1.5 h-1.5 rounded-full ${item.dot}`} />
                    {item.label}
                  </span>
                ))}
              </div>
            ))}
          </div>
        </section>

        {/* 4. Interactive Bento Feature Grid (6 Clean Hairline Cards) */}
        <section id="capabilities" className="max-w-[1100px] mx-auto px-6 py-20 flex flex-col gap-10">
          <div className="flex flex-col gap-2 max-w-2xl">
            <span className="font-mono text-mono text-text-primary">CAPABILITIES</span>
            <h2 className="font-title text-page-title text-text-primary">
              Engineered for deterministic execution and auditability.
            </h2>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-card-pad items-stretch">
            <article
              onMouseMove={handleCardMouseMove}
              className="bento-card bg-surface border border-border hover:border-border-strong rounded-md p-card-pad flex flex-col justify-between gap-5 transition-colors duration-state-change"
            >
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <MsIcon name="web" className="text-[18px] text-text-primary" />
                  <span className="font-mono text-mono text-text-secondary">DOM + Vision</span>
                </div>
                <h3 className="font-title text-card-title text-text-primary">
                  Real Chromium Computer Use
                </h3>
                <p className="font-body text-body text-text-secondary">
                  Navigates live web apps with semantic selector recovery when DOM IDs drift.
                </p>
              </div>
              <div className="rounded-sm bg-canvas border border-dashed border-accent/60 px-3 py-2 flex items-center justify-between">
                <span className="font-mono text-mono text-text-primary">
                  [data-testid=&quot;submit&quot;]
                </span>
                <span className="font-mono text-mono text-success">99.8%</span>
              </div>
            </article>

            <article
              id="security"
              onMouseMove={handleCardMouseMove}
              className="bento-card bg-surface border border-border hover:border-border-strong rounded-md p-card-pad flex flex-col justify-between gap-5 transition-colors duration-state-change"
            >
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <MsIcon name="shield" className="text-[18px] text-warning" />
                  <span className="font-mono text-mono text-text-secondary">Policy Engine</span>
                </div>
                <h3 className="font-title text-card-title text-text-primary">
                  3-Tier Safety &amp; HITL Gate
                </h3>
                <p className="font-body text-body text-text-secondary">
                  Classify every tool call into autonomous, human-confirmed, or blocked tiers.
                </p>
              </div>
              <div className="rounded-sm bg-canvas border border-border p-1 grid grid-cols-3 gap-1">
                {(['AUTO', 'CONFIRM', 'BLOCK'] as const).map((tier) => {
                  const active = selectedTier === tier;
                  const activeStyle =
                    tier === 'CONFIRM'
                      ? 'bg-warning/15 text-warning border border-warning/30'
                      : tier === 'BLOCK'
                        ? 'bg-danger/15 text-danger border border-danger/30'
                        : 'bg-success/15 text-success border border-success/30';
                  return (
                    <button
                      key={tier}
                      type="button"
                      onClick={() => setSelectedTier(tier)}
                      className={`rounded-sm py-1 font-mono text-mono transition-colors ${
                        active ? activeStyle : 'text-text-secondary hover:text-text-primary'
                      }`}
                    >
                      {tier}
                    </button>
                  );
                })}
              </div>
            </article>

            <article
              onMouseMove={handleCardMouseMove}
              className="bento-card bg-surface border border-border hover:border-border-strong rounded-md p-card-pad flex flex-col justify-between gap-5 transition-colors duration-state-change"
            >
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <MsIcon name="lock" className="text-[18px] text-success" />
                  <span className="font-mono text-mono text-text-secondary bg-canvas border border-border rounded-sm px-1.5 py-0.5">
                    /mcp
                  </span>
                </div>
                <h3 className="font-title text-card-title text-text-primary">
                  Encrypted Vault &amp; MCP Hub
                </h3>
                <p className="font-body text-body text-text-secondary">
                  AES-GCM secret storage with built-in MCP server for external coding agents.
                </p>
              </div>
              <div className="rounded-sm bg-canvas border border-border px-3 py-2 flex items-center justify-between">
                <span className="font-mono text-mono text-text-secondary">sk-vault-••••-3k9z</span>
                <span className="font-mono text-mono text-success">AES-256</span>
              </div>
            </article>

            <article
              onMouseMove={handleCardMouseMove}
              className="bento-card bg-surface border border-border hover:border-border-strong rounded-md p-card-pad flex flex-col justify-between gap-5 transition-colors duration-state-change"
            >
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <MsIcon name="menu_book" className="text-[18px] text-text-primary" />
                  <span className="font-mono text-mono text-text-secondary">Hybrid RRF</span>
                </div>
                <h3 className="font-title text-card-title text-text-primary">
                  Multi-Format Hybrid Knowledge
                </h3>
                <p className="font-body text-body text-text-secondary">
                  Index .pdf, .docx, .xlsx, and scanned .png documents with Vision OCR.
                </p>
              </div>
              <div className="rounded-sm bg-canvas border border-border px-3 py-2 flex items-center justify-between">
                <span className="font-mono text-mono text-text-secondary">Policy_2026.pdf</span>
                <span className="font-mono text-mono tabular-nums text-success">RRF 0.94</span>
              </div>
            </article>

            <article
              onMouseMove={handleCardMouseMove}
              className="bento-card bg-surface border border-border hover:border-border-strong rounded-md p-card-pad flex flex-col justify-between gap-5 transition-colors duration-state-change"
            >
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <MsIcon name="schedule" className="text-[18px] text-text-primary" />
                  <span className="font-mono text-mono text-text-secondary">Cron + Hooks</span>
                </div>
                <h3 className="font-title text-card-title text-text-primary">
                  Scheduled SOP Playbooks
                </h3>
                <p className="font-body text-body text-text-secondary">
                  Run parameterized workflows on weekday schedules or instant webhook events.
                </p>
              </div>
              <div className="rounded-sm bg-canvas border border-border px-3 py-2 flex items-center justify-between">
                <span className="font-mono text-mono tabular-nums text-text-secondary">
                  0 9 * * 1-5
                </span>
                <span className="font-mono text-mono text-text-primary">Triggered</span>
              </div>
            </article>

            <article
              id="benchmarks"
              onMouseMove={handleCardMouseMove}
              className="bento-card bg-surface border border-border hover:border-border-strong rounded-md p-card-pad flex flex-col justify-between gap-5 transition-colors duration-state-change"
            >
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <MsIcon name="verified_user" className="text-[18px] text-success" />
                  <span className="font-mono text-mono text-text-secondary">8-Task Suite</span>
                </div>
                <h3 className="font-title text-card-title text-text-primary">
                  Chaos-Tested Reliability
                </h3>
                <p className="font-body text-body text-text-secondary">
                  Benchmarked against HTTP 503s, 409 conflicts, and indirect prompt injections.
                </p>
              </div>
              <div className="rounded-sm bg-canvas border border-border px-3 py-2 flex items-center justify-between">
                <span className="font-mono text-mono tabular-nums text-text-primary">
                  8/8 Evals Passed
                </span>
                <span className="font-mono text-mono tabular-nums text-success">
                  100% Recovery
                </span>
              </div>
            </article>
          </div>
        </section>

        {/* 5. 3-Step Flow */}
        <section id="workflow" className="max-w-[1100px] mx-auto px-6 py-16 flex flex-col gap-10">
          <div className="flex flex-col gap-2 max-w-2xl">
            <span className="font-mono text-mono text-text-primary">WORKFLOW</span>
            <h2 className="font-title text-page-title text-text-primary">
              From natural language goal to verified execution.
            </h2>
          </div>

          <div className="relative grid grid-cols-1 md:grid-cols-3 gap-6">
            <div
              className="hidden md:block absolute top-6 left-[12%] right-[12%] h-px bg-border"
              aria-hidden="true"
            >
              <div className="timeline-progress h-full w-full" />
            </div>

            <div className="relative bg-surface border border-border rounded-md p-card-pad flex flex-col gap-3">
              <span className="font-mono text-mono text-text-primary bg-canvas border border-border rounded-sm px-2 py-0.5 w-fit">
                01
              </span>
              <h3 className="font-title text-card-title text-text-primary">
                Connect or Launch Demo
              </h3>
              <p className="font-body text-body text-text-secondary">
                Link your mailbox, Slack, or MCP tools—or boot the built-in Sandbox Lab immediately.
              </p>
            </div>

            <div className="relative bg-surface border border-border rounded-md p-card-pad flex flex-col gap-3">
              <span className="font-mono text-mono text-text-primary bg-canvas border border-border rounded-sm px-2 py-0.5 w-fit">
                02
              </span>
              <h3 className="font-title text-card-title text-text-primary">
                Dispatch Goal or Schedule SOP
              </h3>
              <p className="font-body text-body text-text-secondary">
                Run ad-hoc tasks in Task Studio or trigger parameterized playbooks on a cron
                schedule.
              </p>
            </div>

            <div className="relative bg-surface border border-border rounded-md p-card-pad flex flex-col gap-3">
              <span className="font-mono text-mono text-success bg-canvas border border-border rounded-sm px-2 py-0.5 w-fit">
                03
              </span>
              <h3 className="font-title text-card-title text-text-primary">
                Approve Critical Actions &amp; Audit Proof
              </h3>
              <p className="font-body text-body text-text-secondary">
                Review matched PDFs before payouts settle and inspect deterministic verification
                logs.
              </p>
            </div>
          </div>
        </section>

        {/* Bottom Sign-In CTA Band */}
        <section className="max-w-[1100px] mx-auto px-6 py-20 flex flex-col items-center">
          <div className="w-full max-w-md bg-surface border border-border rounded-md p-8 flex flex-col items-center text-center gap-5">
            <div className="flex flex-col gap-2">
              <h2 className="font-title text-page-title text-text-primary">
                Ready to put Aiployee to work?
              </h2>
              <p className="font-body text-body text-text-secondary">
                Start in your own workspace or explore the live sandbox.
              </p>
            </div>

            <div className="w-full flex flex-col gap-3">
              <button
                type="button"
                onClick={onGoLogin}
                className="w-full inline-flex items-center justify-center rounded-sm bg-accent hover:bg-accent-hover text-on-accent px-4 py-2.5 transition-colors duration-state-change"
              >
                <span className="font-label text-label-sm text-on-accent">Sign In with Email</span>
              </button>
              <button
                type="button"
                disabled={bootingDemo}
                onClick={() => void handleBootDemo()}
                className="w-full inline-flex items-center justify-center gap-2 rounded-sm bg-transparent hover:bg-surface-subtle border border-border hover:border-border-strong text-text-primary px-4 py-2.5 transition-colors duration-state-change"
              >
                <span className="font-label text-label-sm text-text-primary">
                  {bootingDemo ? 'Booting Demo Workspace...' : 'Boot Instant Demo Workspace'}
                </span>
                <MsIcon name="arrow_forward" className="text-[16px] text-text-secondary" />
              </button>
            </div>
          </div>
        </section>
      </main>

      <footer className="w-full border-t border-border bg-canvas py-6 px-6">
        <div className="max-w-[1100px] mx-auto flex flex-wrap items-center justify-between gap-4">
          <span className="font-mono text-mono text-text-secondary">
            Aiployee · Autonomous AI Employee · FastAPI, Playwright &amp; React · /mcp
          </span>
          <span className="font-mono text-mono text-text-secondary">Clean Obsidian v2.0</span>
        </div>
      </footer>
    </div>
  );
};
