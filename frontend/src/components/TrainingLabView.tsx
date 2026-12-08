import React from 'react';
import type { ChaosConfig, ChaosFlagKey } from '../types';
import { MsIcon } from './BrandMark';

interface TrainingLabViewProps {
  chaosConfig: ChaosConfig;
  onToggleChaos: (flag: ChaosFlagKey) => Promise<void>;
  resetMessage: string | null;
}

const PORTALS = [
  {
    name: 'CentrMail',
    path: '/sandbox/mail',
    subtitle: 'Webmail & PDFs',
    icon: 'mail',
  },
  {
    name: 'LedgerOps',
    path: '/sandbox/erp',
    subtitle: 'ERP Accounting',
    icon: 'receipt_long',
  },
  {
    name: 'OpsDesk',
    path: '/sandbox/ops',
    subtitle: 'Vendors & Tickets',
    icon: 'confirmation_number',
  },
] as const;

const CHAOS_SWITCHES: Array<{
  key: ChaosFlagKey;
  title: string;
  description: string;
}> = [
  {
    key: 'flaky_erp_503',
    title: 'HTTP 503 Transient Failure',
    description: 'Triggers automated exponential backoff & retry',
  },
  {
    key: 'dom_selector_drift',
    title: 'DOM Selector Drift',
    description: 'Mutates form IDs to verify semantic recovery',
  },
  {
    key: 'slow_network_delay',
    title: 'Slow Network Latency',
    description: 'Injects 1500ms response delay',
  },
  {
    key: 'duplicate_invoice_conflict',
    title: '409 Concurrency Conflict',
    description: 'Tests optimistic version-lock retry & HITL guard',
  },
];

export const TrainingLabView: React.FC<TrainingLabViewProps> = ({
  chaosConfig,
  onToggleChaos,
  resetMessage,
}) => {
  return (
    <div className="max-w-[1100px] w-full mx-auto p-page-pad flex flex-col gap-section-gap">
      {resetMessage && (
        <div className="rounded-md border border-success/30 bg-success/5 px-4 py-2.5 font-label text-label-sm text-success">
          {resetMessage}
        </div>
      )}

      {/* Section 1: Sandbox Enterprise Portals (3 Equal Crisp Cards) */}
      <section aria-label="Sandbox Enterprise Portals" className="flex flex-col gap-3">
        <h2 className="font-title text-card-title text-text-primary">
          Sandbox Enterprise Portals
        </h2>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-lg items-stretch">
          {PORTALS.map((portal) => (
            <article
              key={portal.path}
              className="bg-surface border border-border hover:border-border-strong rounded-md p-card-pad flex flex-col justify-between gap-4 h-full transition-colors duration-state-change"
            >
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className="w-7 h-7 rounded-sm bg-surface-subtle border border-border flex items-center justify-center shrink-0">
                      <MsIcon name={portal.icon} className="text-[16px] text-text-primary" />
                    </span>
                    <h3 className="font-title text-card-title text-text-primary">{portal.name}</h3>
                  </div>
                  <span className="font-mono text-mono text-text-secondary">{portal.path}</span>
                </div>
                <p className="font-body text-body text-text-secondary">{portal.subtitle}</p>
              </div>

              <a
                href={portal.path}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-label text-label-sm text-text-primary hover:text-accent transition-colors duration-state-change w-fit"
              >
                <span>Open Portal</span>
                <MsIcon name="arrow_forward" className="text-[14px]" />
              </a>
            </article>
          ))}
        </div>
      </section>

      {/* Section 2: Chaos Engineering Switchboard */}
      <section aria-label="Chaos Engineering Switchboard" className="flex flex-col gap-3">
        <h2 className="font-title text-card-title text-text-primary">
          Chaos Engineering Switchboard
        </h2>

        <div className="bg-surface border border-border rounded-md divide-y divide-border">
          {CHAOS_SWITCHES.map((sw) => {
            const active = Boolean(chaosConfig[sw.key]);
            return (
              <div key={sw.key} className="px-5 py-4 flex items-center justify-between gap-4">
                <div className="flex flex-col gap-0.5 min-w-0">
                  <span className="font-title text-card-title text-text-primary">{sw.title}</span>
                  <span className="font-body text-body text-text-secondary">{sw.description}</span>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={active}
                  aria-label={`Toggle ${sw.title}`}
                  onClick={() => void onToggleChaos(sw.key)}
                  className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-border-strong ${
                    active ? 'border-accent bg-accent' : 'border-border-strong bg-canvas'
                  }`}
                >
                  <span
                    className={`pointer-events-none inline-block h-4 w-4 rounded-full transition-transform duration-state-change ${
                      active
                        ? 'translate-x-4 translate-y-[1px] bg-on-accent'
                        : 'translate-x-0.5 translate-y-[1px] bg-text-secondary'
                    }`}
                  />
                </button>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
};
