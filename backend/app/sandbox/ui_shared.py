"""Shared UI shell, CSS/JS utilities, and audit logging for sandbox portals."""

from __future__ import annotations

import html
import json
from typing import Any

import aiosqlite

from backend.app.db.models import utc_now_iso
from backend.app.sandbox.chaos import get_chaos_state

PORTAL_BASE_CSS = """
:root {
  --bg: #f1f5f9;
  --surface: #ffffff;
  --surface-alt: #f8fafc;
  --border: #e2e8f0;
  --border-strong: #cbd5e1;
  --text: #0f172a;
  --muted: #475569;
  --subtle: #64748b;
  --primary: #2563eb;
  --primary-hover: #1d4ed8;
  --primary-soft: #eff6ff;
  --danger: #dc2626;
  --danger-soft: #fef2f2;
  --success: #16a34a;
  --success-soft: #f0fdf4;
  --warn: #d97706;
  --warn-soft: #fffbeb;
  --radius: 10px;
  --shadow: 0 1px 3px rgba(15, 23, 42, 0.08), 0 1px 2px rgba(15, 23, 42, 0.04);
  --shadow-lg: 0 20px 40px rgba(15, 23, 42, 0.16);
}
* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
  background: var(--bg);
  color: var(--text);
  font-size: 14px;
  line-height: 1.5;
}
a { color: var(--primary); text-decoration: none; }
a:hover { text-decoration: underline; }
.topbar {
  background: #0f172a;
  color: #f8fafc;
  padding: 0 24px;
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid #1e293b;
  position: sticky;
  top: 0;
  z-index: 30;
}
.topbar-left {
  display: flex;
  align-items: center;
  gap: 20px;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  font-weight: 700;
  font-size: 15px;
  letter-spacing: -0.01em;
}
.brand-badge {
  background: linear-gradient(135deg, #3b82f6, #6366f1);
  color: #ffffff;
  font-size: 11px;
  font-weight: 700;
  padding: 3px 8px;
  border-radius: 6px;
  text-transform: uppercase;
}
.nav-links {
  display: flex;
  align-items: center;
  gap: 6px;
}
.nav-link {
  color: #cbd5e1;
  padding: 6px 12px;
  border-radius: 7px;
  font-size: 13px;
  font-weight: 500;
  transition: background 0.15s, color 0.15s;
}
.nav-link:hover {
  background: rgba(255, 255, 255, 0.08);
  color: #ffffff;
  text-decoration: none;
}
.nav-link.active {
  background: #2563eb;
  color: #ffffff;
}
.topbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
}
.chaos-indicator {
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 999px;
  font-weight: 600;
  background: rgba(245, 158, 11, 0.16);
  color: #fbbf24;
  border: 1px solid rgba(245, 158, 11, 0.35);
}
.chaos-indicator.ok {
  background: rgba(34, 197, 94, 0.14);
  color: #86efac;
  border-color: rgba(34, 197, 94, 0.3);
}
.container {
  max-width: 1280px;
  margin: 0 auto;
  padding: 20px 24px 36px;
}
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
}
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--border);
  background: var(--surface);
  border-radius: var(--radius) var(--radius) 0 0;
}
.toolbar-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
input[type="text"],
input[type="email"],
input[type="password"],
input[type="number"],
input[type="date"],
select,
textarea {
  font: inherit;
  color: var(--text);
  background: #ffffff;
  border: 1px solid var(--border-strong);
  border-radius: 8px;
  padding: 8px 11px;
  outline: none;
  transition: border-color 0.15s, box-shadow 0.15s;
}
input:focus, select:focus, textarea:focus {
  border-color: var(--primary);
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.14);
}
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font: inherit;
  font-weight: 600;
  font-size: 13px;
  padding: 8px 14px;
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background: #ffffff;
  color: var(--text);
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s, transform 0.05s;
}
.btn:hover { background: var(--surface-alt); }
.btn:active { transform: translateY(1px); }
.btn-primary {
  background: var(--primary);
  border-color: var(--primary);
  color: #ffffff;
}
.btn-primary:hover {
  background: var(--primary-hover);
  border-color: var(--primary-hover);
}
.btn-success {
  background: var(--success);
  border-color: var(--success);
  color: #ffffff;
}
.btn-success:hover { background: #15803d; }
.btn-danger {
  background: #ffffff;
  border-color: #fecaca;
  color: var(--danger);
}
.btn-danger:hover { background: var(--danger-soft); }
.btn-sm {
  padding: 5px 10px;
  font-size: 12px;
  border-radius: 6px;
}
.badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.02em;
  border: 1px solid transparent;
}
.badge-pending, .badge-pending_review, .badge-open, .badge-medium {
  background: var(--warn-soft); color: #92400e; border-color: #fde68a;
}
.badge-approved, .badge-compliant, .badge-resolved, .badge-low {
  background: var(--success-soft); color: #166534; border-color: #bbf7d0;
}
.badge-rejected, .badge-non_compliant, .badge-urgent, .badge-on_hold {
  background: var(--danger-soft); color: #991b1b; border-color: #fecaca;
}
.badge-in_progress, .badge-escalated, .badge-high, .badge-info {
  background: var(--primary-soft); color: #1e40af; border-color: #bfdbfe;
}
table {
  width: 100%;
  border-collapse: collapse;
}
th, td {
  text-align: left;
  padding: 11px 14px;
  border-bottom: 1px solid var(--border);
  vertical-align: middle;
}
th {
  background: var(--surface-alt);
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--muted);
  font-weight: 700;
}
tr:hover td { background: #f8fafc; }
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.55);
  display: none;
  align-items: center;
  justify-content: center;
  padding: 20px;
  z-index: 60;
}
.modal-backdrop.open {
  display: flex;
}
.modal {
  background: #ffffff;
  border-radius: 12px;
  width: 100%;
  max-width: 580px;
  max-height: 92vh;
  overflow-y: auto;
  box-shadow: var(--shadow-lg);
  border: 1px solid var(--border);
}
.modal-header {
  padding: 16px 20px;
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.modal-header h3 { margin: 0; font-size: 16px; }
.modal-body { padding: 18px 20px; }
.modal-footer {
  padding: 14px 20px;
  border-top: 1px solid var(--border);
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  background: var(--surface-alt);
}
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.form-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-bottom: 12px;
}
.form-field.full { grid-column: 1 / -1; }
.form-field label {
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
}
.toast {
  position: fixed;
  right: 20px;
  bottom: 20px;
  background: #0f172a;
  color: #ffffff;
  padding: 10px 16px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 500;
  box-shadow: var(--shadow-lg);
  z-index: 80;
  display: none;
}
.toast.show { display: block; }
.toast.error { background: #991b1b; }
.empty-state {
  padding: 40px 20px;
  text-align: center;
  color: var(--subtle);
}
.banner {
  padding: 11px 16px;
  border-radius: 8px;
  margin-bottom: 16px;
  border: 1px solid var(--border);
  background: var(--surface);
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}
.banner-info {
  background: #eff6ff;
  border-color: #bfdbfe;
  color: #1e3a8a;
}
.banner-warn {
  background: #fffbeb;
  border-color: #fde68a;
  color: #92400e;
}
"""

SHARED_JS = """
function escapeHtml(val) {
  if (val === null || val === undefined) return "";
  return String(val)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(msg, isError = false) {
  const el = document.getElementById("portal-toast");
  if (!el) return;
  el.textContent = msg;
  el.className = isError ? "toast show error" : "toast show";
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => {
    el.className = "toast";
  }, 3600);
}

async function apiJson(url, options = {}) {
  const resp = await fetch(url, options);
  let data = null;
  const ct = resp.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    data = await resp.json();
  } else {
    data = { detail: await resp.text() };
  }
  if (!resp.ok) {
    const err = new Error((data && data.detail) || `HTTP ${resp.status}`);
    err.status = resp.status;
    err.data = data;
    throw err;
  }
  return data;
}
"""


def render_portal_header(active_portal: str, subtitle: str) -> str:
    """Render shared top navigation bar with active portal highlight and chaos badge."""
    chaos = get_chaos_state()
    active_flags = [
        name
        for name, enabled in chaos.model_dump().items()
        if enabled
    ]
    if active_flags:
        chaos_html = (
            f'<span class="chaos-indicator" id="chaos-status-badge" '
            f'data-testid="chaos-status-badge">Chaos Active: '
            f'{html.escape(", ".join(active_flags))}</span>'
        )
    else:
        chaos_html = (
            '<span class="chaos-indicator ok" id="chaos-status-badge" '
            'data-testid="chaos-status-badge">Sandbox Nominal</span>'
        )

    def _cls(key: str) -> str:
        return "nav-link active" if active_portal == key else "nav-link"

    return f"""
    <header class="topbar">
      <div class="topbar-left">
        <div class="brand">
          <span class="brand-badge">Sandbox</span>
          <span>{html.escape(subtitle)}</span>
        </div>
        <nav class="nav-links" aria-label="Portal Navigation">
          <a href="/" class="nav-link" data-testid="nav-studio">Control Studio</a>
          <a href="/sandbox/mail" class="{_cls('mail')}" data-testid="nav-mail">CentrMail</a>
          <a href="/sandbox/erp" class="{_cls('erp')}" data-testid="nav-erp">LedgerOps ERP</a>
          <a href="/sandbox/ops" class="{_cls('ops')}" data-testid="nav-ops">OpsDesk</a>
        </nav>
      </div>
      <div class="topbar-right">
        {chaos_html}
      </div>
    </header>
    """


async def log_sandbox_audit(
    db: aiosqlite.Connection,
    *,
    portal: str,
    action: str,
    entity_id: str | int | None = None,
    actor: str = "sandbox-user",
    details: dict[str, Any] | None = None,
) -> None:
    """Persist an audit entry into SQLite audit_logs."""
    await db.execute(
        """
        INSERT INTO audit_logs (actor, portal, action, entity_id, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            actor,
            portal,
            action,
            str(entity_id) if entity_id is not None else None,
            json.dumps(details or {}),
            utc_now_iso(),
        ),
    )
