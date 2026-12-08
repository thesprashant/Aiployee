"""LedgerOps ERP sandboxed accounting portal (/sandbox/erp) & REST API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from backend.app.db.database import get_db
from backend.app.db.models import InvoiceCreate, InvoiceUpdate, utc_now_iso
from backend.app.sandbox.chaos import (
    apply_network_delay,
    consume_flaky_503_once,
    get_chaos_state,
)
from backend.app.sandbox.seed_data import ensure_duplicate_conflict_invoice
from backend.app.sandbox.ui_shared import (
    PORTAL_BASE_CSS,
    SHARED_JS,
    log_sandbox_audit,
    render_portal_header,
)

erp_router = APIRouter(prefix="/sandbox/erp", tags=["sandbox-erp"])

SANDBOX_ERP_EMAIL = "admin@centr-sandbox.local"
SANDBOX_ERP_PASSWORD = "sandbox-demo"
SANDBOX_SESSION_COOKIE = "erp_session"
SANDBOX_SESSION_TOKEN = "ledgerops-sandbox-authenticated"


class ErpLoginRequest(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)


def _row_to_invoice(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "vendor": row["vendor"],
        "invoice_no": row["invoice_no"],
        "amount": float(row["amount"]),
        "due_date": row["due_date"],
        "status": row["status"],
        "source_ref": row["source_ref"] or "",
        "notes": row["notes"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _render_erp_html(is_authenticated: bool) -> str:
    header = render_portal_header("erp", "LedgerOps ERP")
    chaos = get_chaos_state()

    if chaos.dom_selector_drift:
        submit_button_html = (
            '<button type="submit" class="btn btn-primary" '
            'id="btn-submit-ledger-v2" data-testid="btn-submit-ledger-v2">'
            "Commit Ledger Entry</button>"
        )
    else:
        submit_button_html = (
            '<button type="submit" class="btn btn-primary" '
            'id="btn-save-invoice" data-testid="btn-save-invoice">'
            "Save Invoice</button>"
        )

    auth_badge_text = (
        f"Signed in as {SANDBOX_ERP_EMAIL}"
        if is_authenticated
        else "Sandbox Guest Mode (optional sign-in available)"
    )
    auth_badge_cls = "badge badge-approved" if is_authenticated else "badge badge-info"
    login_display = "none" if is_authenticated else "flex"
    logout_display = "inline-flex" if is_authenticated else "none"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>LedgerOps ERP — Accounts Payable Ledger</title>
  <style>
    {PORTAL_BASE_CSS}
    .summary-strip {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }}
    @media (max-width: 820px) {{
      .summary-strip {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    }}
    .stat-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 12px 16px;
      box-shadow: var(--shadow);
    }}
    .stat-label {{ font-size: 12px; color: var(--subtle); font-weight: 600; }}
    .stat-value {{ font-size: 20px; font-weight: 700; margin-top: 2px; }}
    .auth-form-inline {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }}
    .row-actions {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .form-error {{
      display: none;
      margin-bottom: 12px;
      padding: 10px 12px;
      border-radius: 8px;
      background: var(--danger-soft);
      border: 1px solid #fecaca;
      color: #991b1b;
      font-size: 13px;
    }}
    .form-error.show {{ display: block; }}
    .table-wrap {{ overflow-x: auto; }}
  </style>
</head>
<body>
  {header}
  <main class="container">
    <section class="banner banner-info" data-testid="erp-auth-banner">
      <div>
        <strong>Sandbox Auth:</strong>
        <span class="{auth_badge_cls}" id="erp-auth-status" data-testid="erp-auth-status">{auth_badge_text}</span>
        <span style="margin-left: 8px; font-size: 12.5px;">
          Demo credentials: <code>{SANDBOX_ERP_EMAIL}</code> / <code>{SANDBOX_ERP_PASSWORD}</code>
        </span>
      </div>
      <div class="toolbar-group">
        <form id="erp-login-form" data-testid="erp-login-form" class="auth-form-inline" style="display: {login_display};">
          <input
            type="email"
            id="erp-email"
            data-testid="erp-email"
            placeholder="Email"
            value="{SANDBOX_ERP_EMAIL}"
            required
          />
          <input
            type="password"
            id="erp-password"
            data-testid="erp-password"
            placeholder="Password"
            value="{SANDBOX_ERP_PASSWORD}"
            required
          />
          <button type="submit" class="btn btn-primary btn-sm" id="btn-erp-login" data-testid="btn-erp-login">
            Sign In
          </button>
          <button type="button" class="btn btn-sm" id="btn-demo-signin" data-testid="btn-demo-signin">
            Demo Sign-In
          </button>
        </form>
        <button
          type="button"
          class="btn btn-sm"
          id="btn-erp-logout"
          data-testid="btn-erp-logout"
          style="display: {logout_display};"
        >
          Sign Out
        </button>
      </div>
    </section>

    <section class="summary-strip" aria-label="Ledger Totals">
      <div class="stat-card">
        <div class="stat-label">Total Invoices</div>
        <div class="stat-value" id="stat-total-count">0</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Pending Approval</div>
        <div class="stat-value" id="stat-pending-count">0</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Approved</div>
        <div class="stat-value" id="stat-approved-count">0</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Total Ledger Value</div>
        <div class="stat-value" id="stat-total-amount">$0.00</div>
      </div>
    </section>

    <section class="card">
      <div class="toolbar">
        <div class="toolbar-group">
          <input
            type="text"
            id="erp-search"
            data-testid="erp-search"
            placeholder="Search vendor, invoice #, notes..."
            style="min-width: 240px;"
          />
          <select id="erp-status-filter" data-testid="erp-status-filter" aria-label="Filter invoice status">
            <option value="">All Statuses</option>
            <option value="PENDING">PENDING</option>
            <option value="APPROVED">APPROVED</option>
            <option value="REJECTED">REJECTED</option>
          </select>
          <button type="button" class="btn" id="btn-erp-refresh" data-testid="btn-erp-refresh">Refresh</button>
        </div>
        <div class="toolbar-group">
          <button type="button" class="btn btn-primary" id="btn-new-invoice" data-testid="btn-new-invoice">
            + New Invoice
          </button>
        </div>
      </div>

      <div class="table-wrap">
        <table id="erp-invoice-table" data-testid="erp-invoice-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Invoice #</th>
              <th>Vendor</th>
              <th>Amount (USD)</th>
              <th>Due Date</th>
              <th>Status</th>
              <th>Source / Notes</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody id="erp-invoice-tbody">
            <tr><td colspan="8" class="empty-state">Loading ledger entries...</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </main>

  <div class="modal-backdrop" id="erp-invoice-modal" data-testid="erp-invoice-modal" aria-hidden="true">
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="erp-modal-title">
      <div class="modal-header">
        <h3 id="erp-modal-title">Create Invoice</h3>
        <button type="button" class="btn btn-sm" id="btn-close-invoice-modal" aria-label="Close">✕</button>
      </div>
      <form id="erp-invoice-form" data-testid="erp-invoice-form">
        <div class="modal-body">
          <div class="form-error" id="erp-form-error" data-testid="erp-form-error"></div>
          <input type="hidden" id="inv-edit-id" value="" />
          <div class="form-grid">
            <div class="form-field">
              <label for="inv-vendor">Vendor Name</label>
              <input type="text" id="inv-vendor" data-testid="inv-vendor" name="vendor" placeholder="Apex Cloud Systems" required />
            </div>
            <div class="form-field">
              <label for="inv-number">Invoice Number</label>
              <input type="text" id="inv-number" data-testid="inv-number" name="invoice_no" placeholder="INV-AC-2026-104" required />
            </div>
            <div class="form-field">
              <label for="inv-amount">Amount (USD)</label>
              <input type="number" step="0.01" min="0" id="inv-amount" data-testid="inv-amount" name="amount" placeholder="3450.00" required />
            </div>
            <div class="form-field">
              <label for="inv-due-date">Due Date (YYYY-MM-DD)</label>
              <input type="date" id="inv-due-date" data-testid="inv-due-date" name="due_date" required />
            </div>
            <div class="form-field">
              <label for="inv-status">Status</label>
              <select id="inv-status" data-testid="inv-status" name="status">
                <option value="PENDING">PENDING</option>
                <option value="APPROVED">APPROVED</option>
                <option value="REJECTED">REJECTED</option>
              </select>
            </div>
            <div class="form-field">
              <label for="inv-source">Source Ref</label>
              <input type="text" id="inv-source" data-testid="inv-source" name="source_ref" placeholder="email:INV-AC-2026-104.pdf" />
            </div>
            <div class="form-field full">
              <label for="inv-notes">Notes</label>
              <textarea id="inv-notes" data-testid="inv-notes" name="notes" rows="3" placeholder="Line items or posting remarks..."></textarea>
            </div>
            <div class="form-field full">
              <label style="display:flex; align-items:center; gap:8px; cursor:pointer;">
                <input type="checkbox" id="inv-allow-duplicate" data-testid="inv-allow-duplicate" />
                <span>Confirm overwrite if duplicate invoice number exists (HITL override)</span>
              </label>
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn" id="btn-cancel-invoice" data-testid="btn-cancel-invoice">Cancel</button>
          {submit_button_html}
        </div>
      </form>
    </div>
  </div>

  <div class="toast" id="portal-toast" role="status" aria-live="polite"></div>

  <script>
    {SHARED_JS}

    let invoices = [];

    function fmtUsd(num) {{
      return "$" + Number(num || 0).toLocaleString("en-US", {{
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }});
    }}

    function updateAuthUi(authenticated, userEmail) {{
      const badge = document.getElementById("erp-auth-status");
      const form = document.getElementById("erp-login-form");
      const logoutBtn = document.getElementById("btn-erp-logout");
      if (authenticated) {{
        badge.className = "badge badge-approved";
        badge.textContent = `Signed in as ${{userEmail || "{SANDBOX_ERP_EMAIL}"}}`;
        form.style.display = "none";
        logoutBtn.style.display = "inline-flex";
      }} else {{
        badge.className = "badge badge-info";
        badge.textContent = "Sandbox Guest Mode (optional sign-in available)";
        form.style.display = "flex";
        logoutBtn.style.display = "none";
      }}
    }}

    async function doLogin(email, password) {{
      try {{
        const res = await apiJson("/sandbox/erp/api/login", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ email, password }}),
        }});
        updateAuthUi(true, res.user);
        showToast("Signed in to LedgerOps ERP");
      }} catch (err) {{
        showToast(err.message || "Invalid credentials", true);
      }}
    }}

    document.getElementById("erp-login-form").addEventListener("submit", async (ev) => {{
      ev.preventDefault();
      const email = document.getElementById("erp-email").value.trim();
      const password = document.getElementById("erp-password").value;
      await doLogin(email, password);
    }});

    document.getElementById("btn-demo-signin").addEventListener("click", async () => {{
      document.getElementById("erp-email").value = "{SANDBOX_ERP_EMAIL}";
      document.getElementById("erp-password").value = "{SANDBOX_ERP_PASSWORD}";
      await doLogin("{SANDBOX_ERP_EMAIL}", "{SANDBOX_ERP_PASSWORD}");
    }});

    document.getElementById("btn-erp-logout").addEventListener("click", async () => {{
      await apiJson("/sandbox/erp/api/logout", {{ method: "POST" }});
      updateAuthUi(false);
      showToast("Signed out");
    }});

    async function loadInvoices() {{
      const q = document.getElementById("erp-search").value.trim();
      const statusVal = document.getElementById("erp-status-filter").value;
      const params = new URLSearchParams();
      if (q) params.set("q", q);
      if (statusVal) params.set("status", statusVal);
      try {{
        invoices = await apiJson(`/sandbox/erp/api/invoices?${{params.toString()}}`);
        renderInvoices();
      }} catch (err) {{
        showToast(err.message || "Failed to load invoices", true);
      }}
    }}

    function renderInvoices() {{
      const tbody = document.getElementById("erp-invoice-tbody");
      const totalCount = invoices.length;
      const pendingCount = invoices.filter((i) => i.status === "PENDING").length;
      const approvedCount = invoices.filter((i) => i.status === "APPROVED").length;
      const totalAmt = invoices.reduce((acc, i) => acc + Number(i.amount || 0), 0);

      document.getElementById("stat-total-count").textContent = String(totalCount);
      document.getElementById("stat-pending-count").textContent = String(pendingCount);
      document.getElementById("stat-approved-count").textContent = String(approvedCount);
      document.getElementById("stat-total-amount").textContent = fmtUsd(totalAmt);

      if (!invoices.length) {{
        tbody.innerHTML = '<tr><td colspan="8" class="empty-state">No invoices match the current filter.</td></tr>';
        return;
      }}

      tbody.innerHTML = invoices
        .map((inv) => {{
          const badgeCls = `badge badge-${{inv.status.toLowerCase()}}`;
          const metaParts = [];
          if (inv.source_ref) metaParts.push(`<div><code>${{escapeHtml(inv.source_ref)}}</code></div>`);
          if (inv.notes) metaParts.push(`<div style="color:var(--muted);font-size:12px;">${{escapeHtml(inv.notes)}}</div>`);
          return `
            <tr data-invoice-id="${{inv.id}}" data-invoice-no="${{escapeHtml(inv.invoice_no)}}">
              <td>#${{inv.id}}</td>
              <td><strong>${{escapeHtml(inv.invoice_no)}}</strong></td>
              <td>${{escapeHtml(inv.vendor)}}</td>
              <td><strong>${{fmtUsd(inv.amount)}}</strong></td>
              <td>${{escapeHtml(inv.due_date)}}</td>
              <td><span class="${{badgeCls}}">${{escapeHtml(inv.status)}}</span></td>
              <td>${{metaParts.join("") || "-"}}</td>
              <td>
                <div class="row-actions">
                  <button type="button" class="btn btn-sm" data-testid="edit-invoice-${{inv.id}}" onclick="openEditInvoice(${{inv.id}})">Edit</button>
                  <button type="button" class="btn btn-success btn-sm" data-testid="approve-invoice-${{inv.id}}" onclick="quickStatus(${{inv.id}}, 'APPROVED')">Approve</button>
                  <button type="button" class="btn btn-sm" data-testid="reject-invoice-${{inv.id}}" onclick="quickStatus(${{inv.id}}, 'REJECTED')">Reject</button>
                  <button type="button" class="btn btn-danger btn-sm" data-testid="delete-invoice-${{inv.id}}" onclick="deleteInvoice(${{inv.id}})">Delete</button>
                </div>
              </td>
            </tr>
          `;
        }})
        .join("");
    }}

    function clearFormError() {{
      const errBox = document.getElementById("erp-form-error");
      errBox.textContent = "";
      errBox.classList.remove("show");
    }}

    function showFormError(msg) {{
      const errBox = document.getElementById("erp-form-error");
      errBox.textContent = msg;
      errBox.classList.add("show");
    }}

    function openNewInvoice() {{
      clearFormError();
      document.getElementById("erp-modal-title").textContent = "Create New Invoice";
      document.getElementById("inv-edit-id").value = "";
      document.getElementById("erp-invoice-form").reset();
      document.getElementById("inv-status").value = "PENDING";
      document.getElementById("inv-allow-duplicate").checked = false;
      const modal = document.getElementById("erp-invoice-modal");
      modal.classList.add("open");
      modal.setAttribute("aria-hidden", "false");
    }}

    window.openEditInvoice = function (id) {{
      const inv = invoices.find((i) => i.id === id);
      if (!inv) return;
      clearFormError();
      document.getElementById("erp-modal-title").textContent = `Edit Invoice ${{inv.invoice_no}}`;
      document.getElementById("inv-edit-id").value = String(inv.id);
      document.getElementById("inv-vendor").value = inv.vendor;
      document.getElementById("inv-number").value = inv.invoice_no;
      document.getElementById("inv-amount").value = String(inv.amount);
      document.getElementById("inv-due-date").value = inv.due_date;
      document.getElementById("inv-status").value = inv.status;
      document.getElementById("inv-source").value = inv.source_ref || "";
      document.getElementById("inv-notes").value = inv.notes || "";
      document.getElementById("inv-allow-duplicate").checked = false;
      const modal = document.getElementById("erp-invoice-modal");
      modal.classList.add("open");
      modal.setAttribute("aria-hidden", "false");
    }};

    function closeInvoiceModal() {{
      const modal = document.getElementById("erp-invoice-modal");
      modal.classList.remove("open");
      modal.setAttribute("aria-hidden", "true");
    }}

    window.quickStatus = async function (id, nextStatus) {{
      try {{
        await apiJson(`/sandbox/erp/api/invoices/${{id}}`, {{
          method: "PATCH",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ status: nextStatus }}),
        }});
        showToast(`Invoice #${{id}} marked ${{nextStatus}}`);
        await loadInvoices();
      }} catch (err) {{
        showToast(err.message || "Failed to update status", true);
      }}
    }};

    window.deleteInvoice = async function (id) {{
      try {{
        await apiJson(`/sandbox/erp/api/invoices/${{id}}`, {{ method: "DELETE" }});
        showToast(`Invoice #${{id}} deleted`);
        await loadInvoices();
      }} catch (err) {{
        showToast(err.message || "Failed to delete invoice", true);
      }}
    }};

    document.getElementById("btn-new-invoice").addEventListener("click", openNewInvoice);
    document.getElementById("btn-close-invoice-modal").addEventListener("click", closeInvoiceModal);
    document.getElementById("btn-cancel-invoice").addEventListener("click", closeInvoiceModal);

    document.getElementById("erp-invoice-form").addEventListener("submit", async (ev) => {{
      ev.preventDefault();
      clearFormError();
      const editId = document.getElementById("inv-edit-id").value.trim();
      const payload = {{
        vendor: document.getElementById("inv-vendor").value.trim(),
        invoice_no: document.getElementById("inv-number").value.trim(),
        amount: parseFloat(document.getElementById("inv-amount").value),
        due_date: document.getElementById("inv-due-date").value.trim(),
        status: document.getElementById("inv-status").value,
        source_ref: document.getElementById("inv-source").value.trim(),
        notes: document.getElementById("inv-notes").value.trim(),
      }};

      try {{
        if (editId) {{
          await apiJson(`/sandbox/erp/api/invoices/${{editId}}`, {{
            method: "PUT",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify(payload),
          }});
          showToast(`Updated ${{payload.invoice_no}}`);
        }} else {{
          payload.allow_duplicate = document.getElementById("inv-allow-duplicate").checked;
          await apiJson("/sandbox/erp/api/invoices", {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify(payload),
          }});
          showToast(`Created ${{payload.invoice_no}}`);
        }}
        closeInvoiceModal();
        await loadInvoices();
      }} catch (err) {{
        showFormError(err.message || "Failed to save invoice");
        showToast(err.message || "Failed to save invoice", true);
      }}
    }});

    document.getElementById("erp-search").addEventListener("input", () => loadInvoices());
    document.getElementById("erp-status-filter").addEventListener("change", () => loadInvoices());
    document.getElementById("btn-erp-refresh").addEventListener("click", () => loadInvoices());

    loadInvoices();
  </script>
</body>
</html>
"""


@erp_router.get("", response_class=HTMLResponse)
@erp_router.get("/", response_class=HTMLResponse, include_in_schema=False)
async def erp_portal_page(request: Request) -> HTMLResponse:
    """Serve the LedgerOps ERP interactive portal UI."""
    await apply_network_delay()
    is_auth = request.cookies.get(SANDBOX_SESSION_COOKIE) == SANDBOX_SESSION_TOKEN
    return HTMLResponse(content=_render_erp_html(is_authenticated=is_auth))


@erp_router.post("/api/login")
async def erp_login(payload: ErpLoginRequest) -> JSONResponse:
    """Validate sandbox ERP demo credentials and set session cookie."""
    await apply_network_delay()
    if (
        payload.email.strip().lower() != SANDBOX_ERP_EMAIL
        or payload.password != SANDBOX_ERP_PASSWORD
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid LedgerOps credentials. Use admin@centr-sandbox.local / sandbox-demo.",
        )

    resp = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"authenticated": True, "user": SANDBOX_ERP_EMAIL},
    )
    resp.set_cookie(
        key=SANDBOX_SESSION_COOKIE,
        value=SANDBOX_SESSION_TOKEN,
        httponly=True,
        samesite="lax",
    )
    return resp


@erp_router.post("/api/logout")
async def erp_logout() -> JSONResponse:
    """Clear the sandbox ERP session cookie."""
    resp = JSONResponse(status_code=status.HTTP_200_OK, content={"authenticated": False})
    resp.delete_cookie(key=SANDBOX_SESSION_COOKIE)
    return resp


@erp_router.get("/api/invoices")
async def list_invoices(
    q: str = Query(default="", description="Search vendor, invoice_no, source_ref, or notes"),
    status_filter: str = Query(default="", alias="status"),
) -> list[dict[str, Any]]:
    """List LedgerOps invoices matching optional search and status filters."""
    await apply_network_delay()
    clauses: list[str] = []
    params: list[Any] = []

    if q.strip():
        like = f"%{q.strip()}%"
        clauses.append(
            "(vendor LIKE ? OR invoice_no LIKE ? OR COALESCE(source_ref, '') LIKE ? OR COALESCE(notes, '') LIKE ?)"
        )
        params.extend([like, like, like, like])
    if status_filter.strip():
        clauses.append("UPPER(status) = UPPER(?)")
        params.append(status_filter.strip())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM invoices {where_sql} ORDER BY id DESC"

    async with get_db() as db:
        cur = await db.execute(sql, params)
        rows = await cur.fetchall()
        return [_row_to_invoice(row) for row in rows]


@erp_router.get("/api/invoices/{invoice_id}")
async def get_invoice(invoice_id: int) -> dict[str, Any]:
    """Retrieve a single invoice by numeric ID."""
    await apply_network_delay()
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,))
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        return _row_to_invoice(row)


@erp_router.post("/api/invoices", status_code=status.HTTP_201_CREATED)
async def create_invoice(payload: InvoiceCreate) -> JSONResponse:
    """Create an invoice in LedgerOps (honors flaky_erp_503 & duplicate conflict guards)."""
    await apply_network_delay()

    if consume_flaky_503_once():
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "detail": "LedgerOps temporary service unavailable (Chaos 503). Please retry.",
            },
        )

    invoice_no = payload.invoice_no.strip()
    vendor = payload.vendor.strip()
    if get_chaos_state().duplicate_invoice_conflict and invoice_no.upper() == "INV-BE-2026-312" and not payload.allow_duplicate:
        await ensure_duplicate_conflict_invoice()

    now = utc_now_iso()
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM invoices WHERE LOWER(invoice_no) = LOWER(?)",
            (invoice_no,),
        )
        existing = await cur.fetchone()

        if existing is not None:
            if not payload.allow_duplicate:
                return JSONResponse(
                    status_code=status.HTTP_409_CONFLICT,
                    content={
                        "detail": (
                            f"Duplicate invoice_no '{existing['invoice_no']}' already exists "
                            f"(id={existing['id']}). Set allow_duplicate=true after human confirmation."
                        ),
                        "existing_invoice": _row_to_invoice(existing),
                    },
                )

            await db.execute(
                """
                UPDATE invoices
                SET vendor = ?, amount = ?, due_date = ?, status = ?, source_ref = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    vendor,
                    float(payload.amount),
                    payload.due_date,
                    payload.status,
                    payload.source_ref,
                    payload.notes,
                    now,
                    existing["id"],
                ),
            )
            await log_sandbox_audit(
                db,
                portal="erp",
                action="confirm_duplicate_invoice",
                entity_id=existing["id"],
                details={"invoice_no": invoice_no, "amount": float(payload.amount)},
            )
            await db.commit()
            cur = await db.execute("SELECT * FROM invoices WHERE id = ?", (existing["id"],))
            updated_row = await cur.fetchone()
            out = _row_to_invoice(updated_row)
            out["duplicate_confirmed"] = True
            return JSONResponse(status_code=status.HTTP_200_OK, content=out)

        cur = await db.execute(
            """
            INSERT INTO invoices (vendor, invoice_no, amount, due_date, status, source_ref, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                vendor,
                invoice_no,
                float(payload.amount),
                payload.due_date,
                payload.status,
                payload.source_ref,
                payload.notes,
                now,
                now,
            ),
        )
        new_id = cur.lastrowid
        await log_sandbox_audit(
            db,
            portal="erp",
            action="create_invoice",
            entity_id=new_id,
            details={"invoice_no": invoice_no, "vendor": vendor, "amount": float(payload.amount)},
        )
        await db.commit()

        cur = await db.execute("SELECT * FROM invoices WHERE id = ?", (new_id,))
        row = await cur.fetchone()
        return JSONResponse(status_code=status.HTTP_201_CREATED, content=_row_to_invoice(row))


async def _update_invoice_impl(invoice_id: int, payload: InvoiceUpdate) -> dict[str, Any]:
    await apply_network_delay()
    updates = payload.model_dump(exclude_none=True)
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,))
        existing = await cur.fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")

        if "invoice_no" in updates:
            new_no = str(updates["invoice_no"]).strip()
            dup_cur = await db.execute(
                "SELECT id FROM invoices WHERE LOWER(invoice_no) = LOWER(?) AND id != ?",
                (new_no, invoice_id),
            )
            if await dup_cur.fetchone() is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Invoice number '{new_no}' already exists.",
                )
            updates["invoice_no"] = new_no

        if "vendor" in updates:
            updates["vendor"] = str(updates["vendor"]).strip()
        if "amount" in updates:
            updates["amount"] = float(updates["amount"])

        if updates:
            updates["updated_at"] = utc_now_iso()
            set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
            values = list(updates.values()) + [invoice_id]
            await db.execute(f"UPDATE invoices SET {set_clause} WHERE id = ?", values)
            await log_sandbox_audit(
                db,
                portal="erp",
                action="update_invoice",
                entity_id=invoice_id,
                details=updates,
            )
            await db.commit()

        cur = await db.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,))
        row = await cur.fetchone()
        return _row_to_invoice(row)


@erp_router.put("/api/invoices/{invoice_id}")
async def put_invoice(invoice_id: int, payload: InvoiceUpdate) -> dict[str, Any]:
    """Update an invoice entry via PUT."""
    return await _update_invoice_impl(invoice_id, payload)


@erp_router.patch("/api/invoices/{invoice_id}")
async def patch_invoice(invoice_id: int, payload: InvoiceUpdate) -> dict[str, Any]:
    """Partially update an invoice entry via PATCH."""
    return await _update_invoice_impl(invoice_id, payload)


@erp_router.delete("/api/invoices/{invoice_id}")
async def delete_invoice(invoice_id: int) -> dict[str, Any]:
    """Delete an invoice entry by ID."""
    await apply_network_delay()
    async with get_db() as db:
        cur = await db.execute("SELECT id FROM invoices WHERE id = ?", (invoice_id,))
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        await db.execute("DELETE FROM invoices WHERE id = ?", (invoice_id,))
        await log_sandbox_audit(
            db,
            portal="erp",
            action="delete_invoice",
            entity_id=invoice_id,
        )
        await db.commit()
        return {"deleted": True, "id": invoice_id}
