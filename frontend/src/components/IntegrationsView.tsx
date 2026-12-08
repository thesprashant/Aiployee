import React, { useState } from 'react';
import {
  createIntegration,
  deleteIntegration,
  testIntegration,
} from '../api';
import type { McpToolInfo, VaultIntegration } from '../types';
import { MsIcon } from './BrandMark';

interface IntegrationsViewProps {
  integrations: VaultIntegration[];
  mcpTools: McpToolInfo[];
  connectModalOpen: boolean;
  onCloseConnectModal: () => void;
  onRefresh: () => Promise<void>;
}

const KIND_ICONS: Record<VaultIntegration['kind'], string> = {
  imap_smtp: 'mail',
  slack_webhook: 'tag',
  discord_webhook: 'forum',
  http_webhook: 'webhook',
  mcp_server: 'code',
  gemini_api: 'neurology',
};

export const IntegrationsView: React.FC<IntegrationsViewProps> = ({
  integrations,
  mcpTools,
  connectModalOpen,
  onCloseConnectModal,
  onRefresh,
}) => {
  const [mcpConfigOpen, setMcpConfigOpen] = useState(false);
  const [copiedEndpoint, setCopiedEndpoint] = useState(false);
  const [copiedJson, setCopiedJson] = useState(false);
  const [testResult, setTestResult] = useState<{ id: string; ok: boolean; msg: string } | null>(null);

  // Add Connector Form
  const [kind, setKind] = useState<VaultIntegration['kind']>('slack_webhook');
  const [name, setName] = useState('');
  const [endpointOrHost, setEndpointOrHost] = useState('');
  const [username, setUsername] = useState('');
  const [secret, setSecret] = useState('');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost:8000';
  const mcpConfigJson = JSON.stringify(
    {
      mcpServers: {
        aiployee: {
          transport: 'http',
          url: `${origin}/mcp`,
          headers: { Authorization: 'Bearer ${AIPLOYEE_VAULT_TOKEN}' },
        },
      },
    },
    null,
    2,
  );

  const handleTest = async (id: string) => {
    const res = await testIntegration(id);
    setTestResult({ id, ok: res.ok, msg: res.message });
    await onRefresh();
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setSaving(true);
    try {
      const config: Record<string, unknown> = {};
      if (kind === 'imap_smtp') {
        config.imap_host = endpointOrHost;
        config.smtp_host = endpointOrHost;
        config.username = username;
      } else if (kind === 'mcp_server') {
        config.server_url = endpointOrHost;
      } else if (kind === 'gemini_api') {
        config.model = endpointOrHost || 'gemini-2.5-flash';
      } else {
        config.webhook_url = endpointOrHost;
      }
      await createIntegration({ kind, name, config, secret });
      setName('');
      setEndpointOrHost('');
      setUsername('');
      setSecret('');
      onCloseConnectModal();
      await onRefresh();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to save integration.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-[1100px] w-full mx-auto p-page-pad flex flex-col gap-section-gap">
      {/* Section 1: Connected Services List */}
      <section aria-label="Connected services" className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h2 className="font-title text-card-title text-text-primary">Connected Services</h2>
          {testResult && (
            <span className={`font-mono text-mono ${testResult.ok ? 'text-success' : 'text-danger'}`}>
              {testResult.msg}
            </span>
          )}
        </div>

        <div className="bg-surface border border-border rounded-md divide-y divide-border">
          {integrations.length === 0 ? (
            <div className="px-5 py-6 flex flex-wrap items-center justify-between gap-4">
              <p className="font-body text-body text-text-secondary">
                No external credentials stored yet. Built-in Demo Sandbox portals and local Replay
                work immediately—or click + Connect Tool to encrypt IMAP, Slack, or MCP keys.
              </p>
            </div>
          ) : (
            integrations.map((item) => (
              <div
                key={item.id}
                className="px-4 py-3.5 flex flex-wrap items-center justify-between gap-4 hover:bg-surface-subtle transition-colors duration-state-change"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <span className="w-8 h-8 rounded-sm bg-surface-subtle border border-border flex items-center justify-center shrink-0">
                    <MsIcon name={KIND_ICONS[item.kind] ?? 'hub'} className="text-[17px] text-text-primary" />
                  </span>
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="font-body text-body text-text-primary">{item.name}</span>
                    <span className="text-text-secondary">·</span>
                    <span className="font-mono text-mono text-text-secondary">{item.kind}</span>
                  </div>
                </div>

                <div className="flex items-center gap-4 shrink-0">
                  <span className="font-mono text-mono tabular-nums text-text-secondary bg-canvas border border-border rounded-sm px-2 py-0.5">
                    {item.masked_preview}
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${
                        item.status === 'CONNECTED' ? 'bg-success' : 'bg-danger'
                      }`}
                    />
                    <span
                      className={`font-label text-label-sm ${
                        item.status === 'CONNECTED' ? 'text-success' : 'text-danger'
                      }`}
                    >
                      {item.status === 'CONNECTED' ? 'Connected' : item.status}
                    </span>
                  </span>
                  <button
                    type="button"
                    onClick={() => void handleTest(item.id)}
                    className="inline-flex items-center justify-center rounded-sm bg-transparent hover:bg-canvas border border-border hover:border-border-strong text-text-primary px-3 py-1 transition-colors duration-state-change"
                  >
                    <span className="font-label text-label-sm text-text-primary">Test</span>
                  </button>
                  <button
                    type="button"
                    aria-label="Remove integration"
                    onClick={() => void deleteIntegration(item.id).then(onRefresh)}
                    className="w-7 h-7 rounded-sm text-text-secondary hover:text-danger flex items-center justify-center"
                  >
                    <MsIcon name="delete_outline" className="text-[16px]" />
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      {/* Section 2: Built-In Aiployee MCP Endpoint */}
      <section aria-label="Built-in MCP endpoint" className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h2 className="font-title text-card-title text-text-primary">
            Built-In Aiployee MCP Endpoint
          </h2>
          <span className="font-mono text-mono text-text-secondary">
            {mcpTools.length} tools exposed
          </span>
        </div>

        <article className="bg-surface border border-border rounded-md p-card-pad flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex flex-col gap-1">
              <div className="flex items-center gap-2.5">
                <span className="font-mono text-mono text-text-primary bg-canvas border border-border rounded-sm px-2.5 py-1">
                  POST /mcp
                </span>
                <button
                  type="button"
                  onClick={() => {
                    void navigator.clipboard?.writeText(`${origin}/mcp`);
                    setCopiedEndpoint(true);
                    setTimeout(() => setCopiedEndpoint(false), 1500);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-sm bg-transparent hover:bg-surface-subtle border border-border hover:border-border-strong text-text-secondary hover:text-text-primary px-2.5 py-1 transition-colors duration-state-change"
                >
                  <MsIcon name="content_copy" className="text-[14px]" />
                  <span className="font-label text-label-sm">
                    {copiedEndpoint ? 'Copied' : 'Copy'}
                  </span>
                </button>
              </div>
              <p className="font-body text-body text-text-secondary mt-1">
                Expose Aiployee playbooks, knowledge search, and browser tools to external coding
                agents over JSON-RPC HTTP.
              </p>
            </div>

            <button
              type="button"
              aria-expanded={mcpConfigOpen}
              onClick={() => setMcpConfigOpen((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-sm bg-surface-subtle hover:bg-canvas border border-border hover:border-border-strong text-text-primary px-3 py-1.5 transition-colors duration-state-change shrink-0"
            >
              <span className="font-label text-label-sm text-text-primary">
                Copy Client Config
              </span>
              <MsIcon
                name={mcpConfigOpen ? 'expand_less' : 'expand_more'}
                className="text-[16px] text-text-secondary"
              />
            </button>
          </div>

          {mcpConfigOpen && (
            <div className="rounded-sm bg-surface-subtle border border-border p-4 flex flex-col gap-4">
              <div className="flex items-center justify-between">
                <span className="font-mono text-mono text-text-secondary">mcp_servers.json</span>
                <button
                  type="button"
                  onClick={() => {
                    void navigator.clipboard?.writeText(mcpConfigJson);
                    setCopiedJson(true);
                    setTimeout(() => setCopiedJson(false), 1500);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-sm bg-canvas border border-border hover:border-border-strong text-text-secondary hover:text-text-primary px-2.5 py-1 transition-colors duration-state-change"
                >
                  <MsIcon name="content_copy" className="text-[14px]" />
                  <span className="font-label text-label-sm">
                    {copiedJson ? 'Copied' : 'Copy JSON'}
                  </span>
                </button>
              </div>
              <pre className="font-mono text-mono text-text-primary overflow-x-auto leading-relaxed">
                {mcpConfigJson}
              </pre>
              <div className="pt-2 border-t border-border grid grid-cols-1 md:grid-cols-2 gap-2">
                {mcpTools.map((t) => (
                  <div
                    key={t.name}
                    className="rounded-sm bg-canvas border border-border px-2.5 py-1.5 flex items-center justify-between gap-2"
                  >
                    <span className="font-mono text-mono text-text-primary truncate">{t.name}</span>
                    <span className="font-mono text-mono text-text-secondary shrink-0">
                      {t.safety_tier}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </article>
      </section>

      {/* Connect Tool Modal */}
      {connectModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 px-4"
          onClick={onCloseConnectModal}
        >
          <form
            onSubmit={(e) => void handleCreate(e)}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md bg-surface border border-border-strong rounded-md p-6 flex flex-col gap-4"
          >
            <h2 className="font-title text-page-title text-text-primary">
              Add Encrypted Connector
            </h2>
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-sm text-text-secondary">Connector Type</span>
              <select
                value={kind}
                onChange={(e) => setKind(e.target.value as VaultIntegration['kind'])}
                className="rounded-sm bg-canvas border border-border px-3 py-2 font-body text-body text-text-primary focus:border-border-strong focus:outline-none"
              >
                <option value="slack_webhook">Slack Webhook</option>
                <option value="discord_webhook">Discord Webhook</option>
                <option value="http_webhook">Generic HTTPS Webhook</option>
                <option value="mcp_server">External MCP Server (HTTP JSON-RPC)</option>
                <option value="imap_smtp">IMAP / SMTP Mailbox</option>
                <option value="gemini_api">Gemini Model Credential</option>
              </select>
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-sm text-text-secondary">Display Name</span>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="#ops-approvals or Finance Gmail"
                className="rounded-sm bg-canvas border border-border px-3 py-2 font-body text-body text-text-primary focus:border-border-strong focus:outline-none"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-sm text-text-secondary">
                {kind === 'imap_smtp'
                  ? 'IMAP / SMTP Host'
                  : kind === 'gemini_api'
                    ? 'Model Name'
                    : 'HTTPS URL'}
              </span>
              <input
                type="text"
                required
                value={endpointOrHost}
                onChange={(e) => setEndpointOrHost(e.target.value)}
                placeholder={
                  kind === 'imap_smtp'
                    ? 'imap.gmail.com'
                    : kind === 'gemini_api'
                      ? 'gemini-2.5-flash'
                      : 'https://hooks.slack.com/services/...'
                }
                className="rounded-sm bg-canvas border border-border px-3 py-2 font-mono text-mono text-text-primary focus:border-border-strong focus:outline-none"
              />
            </label>
            {kind === 'imap_smtp' && (
              <label className="flex flex-col gap-1">
                <span className="font-label text-label-sm text-text-secondary">Email Username</span>
                <input
                  type="email"
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className="rounded-sm bg-canvas border border-border px-3 py-2 font-body text-body text-text-primary focus:border-border-strong focus:outline-none"
                />
              </label>
            )}
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-sm text-text-secondary">
                Secret / Bearer Token / App Password (Fernet Encrypted at Rest)
              </span>
              <input
                type="password"
                value={secret}
                onChange={(e) => setSecret(e.target.value)}
                placeholder="••••••••••••"
                className="rounded-sm bg-canvas border border-border px-3 py-2 font-body text-body text-text-primary focus:border-border-strong focus:outline-none"
              />
            </label>
            {formError && <p className="font-label text-label-sm text-danger">{formError}</p>}
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={onCloseConnectModal}
                className="rounded-sm border border-border px-3 py-1.5 font-label text-label-sm text-text-secondary hover:text-text-primary"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-sm bg-accent hover:bg-accent-hover px-4 py-1.5 font-label text-label-sm text-on-accent"
              >
                {saving ? 'Encrypting...' : 'Save to Vault'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
