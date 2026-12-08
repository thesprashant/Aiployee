"""OpsDesk sandboxed vendor compliance & support ticket portal (/sandbox/ops)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import HTMLResponse, JSONResponse

from backend.app.db.database import get_db
from backend.app.db.models import (
    TicketCreate,
    TicketUpdate,
    VendorCreate,
    VendorUpdate,
    utc_now_iso,
)
from backend.app.sandbox.chaos import apply_network_delay
from backend.app.sandbox.ui_shared import (
    PORTAL_BASE_CSS,
    SHARED_JS,
    log_sandbox_audit,
    render_portal_header,
)

ops_router = APIRouter(prefix="/sandbox/ops", tags=["sandbox-ops"])


def _row_to_vendor(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "tax_id": row["tax_id"],
        "sla_tier": row["sla_tier"],
        "compliance_status": row["compliance_status"],
        "notes": row["notes"] or "",
        "updated_at": row["updated_at"],
    }


def _row_to_ticket(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "ticket_code": row["ticket_code"],
        "customer": row["customer"],
        "subject": row["subject"],
        "priority": row["priority"],
        "status": row["status"],
        "refund_amount": float(row["refund_amount"] or 0.0),
        "resolution_notes": row["resolution_notes"] or "",
        "updated_at": row["updated_at"],
    }


def _render_ops_html() -> str:
    header = render_portal_header("ops", "OpsDesk")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>OpsDesk — Vendor Compliance &amp; Support Operations</title>
  <style>
    {PORTAL_BASE_CSS}
    .tabs {{
      display: flex;
      gap: 8px;
      margin-bottom: 16px;
    }}
    .tab-btn {{
      padding: 9px 18px;
      border-radius: 9px;
      border: 1px solid var(--border-strong);
      background: var(--surface);
      color: var(--muted);
      font-weight: 600;
      font-size: 13.5px;
      cursor: pointer;
    }}
    .tab-btn.active {{
      background: var(--primary);
      border-color: var(--primary);
      color: #ffffff;
    }}
    .tab-panel {{ display: none; }}
    .tab-panel.active {{ display: block; }}
    .row-actions {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .table-wrap {{ overflow-x: auto; }}
  </style>
</head>
<body>
  {header}
  <main class="container">
    <div class="tabs" role="tablist" aria-label="OpsDesk Sections">
      <button
        type="button"
        class="tab-btn active"
        id="tab-vendors"
        data-testid="tab-vendors"
        role="tab"
        aria-selected="true"
      >
        Vendors Directory
      </button>
      <button
        type="button"
        class="tab-btn"
        id="tab-tickets"
        data-testid="tab-tickets"
        role="tab"
        aria-selected="false"
      >
        Support Tickets
      </button>
    </div>

    <section class="card tab-panel active" id="panel-vendors" data-testid="panel-vendors">
      <div class="toolbar">
        <div class="toolbar-group">
          <input
            type="text"
            id="ops-vendor-search"
            data-testid="ops-vendor-search"
            placeholder="Search vendor name, tax ID, notes..."
            style="min-width: 240px;"
          />
          <select id="ops-vendor-filter" data-testid="ops-vendor-filter" aria-label="Filter compliance status">
            <option value="">All Compliance</option>
            <option value="COMPLIANT">COMPLIANT</option>
            <option value="PENDING_REVIEW">PENDING_REVIEW</option>
            <option value="ON_HOLD">ON_HOLD</option>
            <option value="NON_COMPLIANT">NON_COMPLIANT</option>
          </select>
          <button type="button" class="btn" id="btn-refresh-vendors" data-testid="btn-refresh-vendors">Refresh</button>
        </div>
        <div class="toolbar-group">
          <button type="button" class="btn btn-primary" id="btn-new-vendor" data-testid="btn-new-vendor">
            + Add Vendor
          </button>
        </div>
      </div>

      <div class="table-wrap">
        <table id="ops-vendor-table" data-testid="ops-vendor-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Vendor Name</th>
              <th>Tax ID</th>
              <th>SLA Tier</th>
              <th>Compliance Status</th>
              <th>Notes</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody id="ops-vendor-tbody">
            <tr><td colspan="7" class="empty-state">Loading vendors...</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="card tab-panel" id="panel-tickets" data-testid="panel-tickets">
      <div class="toolbar">
        <div class="toolbar-group">
          <input
            type="text"
            id="ops-ticket-search"
            data-testid="ops-ticket-search"
            placeholder="Search ticket code, customer, subject..."
            style="min-width: 240px;"
          />
          <select id="ops-ticket-filter" data-testid="ops-ticket-filter" aria-label="Filter ticket status">
            <option value="">All Statuses</option>
            <option value="OPEN">OPEN</option>
            <option value="IN_PROGRESS">IN_PROGRESS</option>
            <option value="ESCALATED">ESCALATED</option>
            <option value="RESOLVED">RESOLVED</option>
          </select>
          <button type="button" class="btn" id="btn-refresh-tickets" data-testid="btn-refresh-tickets">Refresh</button>
        </div>
        <div class="toolbar-group">
          <button type="button" class="btn btn-primary" id="btn-new-ticket" data-testid="btn-new-ticket">
            + Create Ticket
          </button>
        </div>
      </div>

      <div class="table-wrap">
        <table id="ops-ticket-table" data-testid="ops-ticket-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Code</th>
              <th>Customer</th>
              <th>Subject</th>
              <th>Priority</th>
              <th>Status</th>
              <th>Refund (USD)</th>
              <th>Notes</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody id="ops-ticket-tbody">
            <tr><td colspan="9" class="empty-state">Loading tickets...</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </main>

  <div class="modal-backdrop" id="ops-vendor-modal" data-testid="ops-vendor-modal" aria-hidden="true">
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="vendor-modal-title">
      <div class="modal-header">
        <h3 id="vendor-modal-title">Add Vendor</h3>
        <button type="button" class="btn btn-sm" id="btn-close-vendor-modal" aria-label="Close">✕</button>
      </div>
      <form id="ops-vendor-form" data-testid="ops-vendor-form">
        <div class="modal-body">
          <input type="hidden" id="vendor-edit-id" value="" />
          <div class="form-grid">
            <div class="form-field">
              <label for="vendor-name">Vendor Name</label>
              <input type="text" id="vendor-name" data-testid="vendor-name" required />
            </div>
            <div class="form-field">
              <label for="vendor-tax-id">Tax ID</label>
              <input type="text" id="vendor-tax-id" data-testid="vendor-tax-id" placeholder="TAX-XX-00000" required />
            </div>
            <div class="form-field">
              <label for="vendor-sla">SLA Tier</label>
              <select id="vendor-sla" data-testid="vendor-sla">
                <option value="GOLD">GOLD</option>
                <option value="STANDARD" selected>STANDARD</option>
                <option value="BASIC">BASIC</option>
              </select>
            </div>
            <div class="form-field">
              <label for="vendor-status">Compliance Status</label>
              <select id="vendor-status" data-testid="vendor-status">
                <option value="COMPLIANT">COMPLIANT</option>
                <option value="PENDING_REVIEW">PENDING_REVIEW</option>
                <option value="ON_HOLD">ON_HOLD</option>
                <option value="NON_COMPLIANT">NON_COMPLIANT</option>
              </select>
            </div>
            <div class="form-field full">
              <label for="vendor-notes">Compliance Notes</label>
              <textarea id="vendor-notes" data-testid="vendor-notes" rows="3"></textarea>
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn" id="btn-cancel-vendor">Cancel</button>
          <button type="submit" class="btn btn-primary" id="btn-save-vendor" data-testid="btn-save-vendor">Save Vendor</button>
        </div>
      </form>
    </div>
  </div>

  <div class="modal-backdrop" id="ops-ticket-modal" data-testid="ops-ticket-modal" aria-hidden="true">
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="ticket-modal-title">
      <div class="modal-header">
        <h3 id="ticket-modal-title">Create Ticket</h3>
        <button type="button" class="btn btn-sm" id="btn-close-ticket-modal" aria-label="Close">✕</button>
      </div>
      <form id="ops-ticket-form" data-testid="ops-ticket-form">
        <div class="modal-body">
          <input type="hidden" id="ticket-edit-id" value="" />
          <div class="form-grid">
            <div class="form-field">
              <label for="ticket-code">Ticket Code</label>
              <input type="text" id="ticket-code" data-testid="ticket-code" placeholder="TKT-404" required />
            </div>
            <div class="form-field">
              <label for="ticket-customer">Customer</label>
              <input type="text" id="ticket-customer" data-testid="ticket-customer" required />
            </div>
            <div class="form-field full">
              <label for="ticket-subject">Subject</label>
              <input type="text" id="ticket-subject" data-testid="ticket-subject" required />
            </div>
            <div class="form-field">
              <label for="ticket-priority">Priority</label>
              <select id="ticket-priority" data-testid="ticket-priority">
                <option value="LOW">LOW</option>
                <option value="MEDIUM" selected>MEDIUM</option>
                <option value="HIGH">HIGH</option>
                <option value="URGENT">URGENT</option>
              </select>
            </div>
            <div class="form-field">
              <label for="ticket-status">Status</label>
              <select id="ticket-status" data-testid="ticket-status">
                <option value="OPEN">OPEN</option>
                <option value="IN_PROGRESS">IN_PROGRESS</option>
                <option value="ESCALATED">ESCALATED</option>
                <option value="RESOLVED">RESOLVED</option>
              </select>
            </div>
            <div class="form-field full">
              <label for="ticket-refund">Refund Amount (USD)</label>
              <input type="number" step="0.01" min="0" id="ticket-refund" data-testid="ticket-refund" value="0.00" />
            </div>
            <div class="form-field full">
              <label for="ticket-notes">Resolution Notes</label>
              <textarea id="ticket-notes" data-testid="ticket-notes" rows="3"></textarea>
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn" id="btn-cancel-ticket">Cancel</button>
          <button type="submit" class="btn btn-primary" id="btn-save-ticket" data-testid="btn-save-ticket">Save Ticket</button>
        </div>
      </form>
    </div>
  </div>

  <div class="toast" id="portal-toast" role="status" aria-live="polite"></div>

  <script>
    {SHARED_JS}

    let vendors = [];
    let tickets = [];

    function switchTab(tabName) {{
      const isVendors = tabName === "vendors";
      document.getElementById("tab-vendors").classList.toggle("active", isVendors);
      document.getElementById("tab-vendors").setAttribute("aria-selected", String(isVendors));
      document.getElementById("panel-vendors").classList.toggle("active", isVendors);

      document.getElementById("tab-tickets").classList.toggle("active", !isVendors);
      document.getElementById("tab-tickets").setAttribute("aria-selected", String(!isVendors));
      document.getElementById("panel-tickets").classList.toggle("active", !isVendors);
    }}

    document.getElementById("tab-vendors").addEventListener("click", () => switchTab("vendors"));
    document.getElementById("tab-tickets").addEventListener("click", () => switchTab("tickets"));

    async function loadVendors() {{
      const q = document.getElementById("ops-vendor-search").value.trim();
      const statusVal = document.getElementById("ops-vendor-filter").value;
      const params = new URLSearchParams();
      if (q) params.set("q", q);
      if (statusVal) params.set("status", statusVal);
      try {{
        vendors = await apiJson(`/sandbox/ops/api/vendors?${{params.toString()}}`);
        renderVendors();
      }} catch (err) {{
        showToast(err.message || "Failed to load vendors", true);
      }}
    }}

    function renderVendors() {{
      const tbody = document.getElementById("ops-vendor-tbody");
      if (!vendors.length) {{
        tbody.innerHTML = '<tr><td colspan="7" class="empty-state">No vendors found.</td></tr>';
        return;
      }}
      tbody.innerHTML = vendors
        .map((v) => {{
          const badgeCls = `badge badge-${{v.compliance_status.toLowerCase()}}`;
          return `
            <tr data-vendor-id="${{v.id}}" data-vendor-name="${{escapeHtml(v.name)}}">
              <td>#${{v.id}}</td>
              <td><strong>${{escapeHtml(v.name)}}</strong></td>
              <td><code>${{escapeHtml(v.tax_id)}}</code></td>
              <td>${{escapeHtml(v.sla_tier)}}</td>
              <td><span class="${{badgeCls}}">${{escapeHtml(v.compliance_status)}}</span></td>
              <td style="font-size:12.5px; color:var(--muted);">${{escapeHtml(v.notes || "-")}}</td>
              <td>
                <div class="row-actions">
                  <button type="button" class="btn btn-sm" data-testid="edit-vendor-${{v.id}}" onclick="openEditVendor(${{v.id}})">Edit</button>
                  <button type="button" class="btn btn-danger btn-sm" data-testid="delete-vendor-${{v.id}}" onclick="deleteVendor(${{v.id}})">Delete</button>
                </div>
              </td>
            </tr>
          `;
        }})
        .join("");
    }}

    function openNewVendor() {{
      document.getElementById("vendor-modal-title").textContent = "Add Vendor";
      document.getElementById("vendor-edit-id").value = "";
      document.getElementById("ops-vendor-form").reset();
      document.getElementById("vendor-sla").value = "STANDARD";
      document.getElementById("vendor-status").value = "PENDING_REVIEW";
      const modal = document.getElementById("ops-vendor-modal");
      modal.classList.add("open");
      modal.setAttribute("aria-hidden", "false");
    }}

    window.openEditVendor = function (id) {{
      const v = vendors.find((item) => item.id === id);
      if (!v) return;
      document.getElementById("vendor-modal-title").textContent = `Edit Vendor: ${{v.name}}`;
      document.getElementById("vendor-edit-id").value = String(v.id);
      document.getElementById("vendor-name").value = v.name;
      document.getElementById("vendor-tax-id").value = v.tax_id;
      document.getElementById("vendor-sla").value = v.sla_tier;
      document.getElementById("vendor-status").value = v.compliance_status;
      document.getElementById("vendor-notes").value = v.notes || "";
      const modal = document.getElementById("ops-vendor-modal");
      modal.classList.add("open");
      modal.setAttribute("aria-hidden", "false");
    }};

    function closeVendorModal() {{
      const modal = document.getElementById("ops-vendor-modal");
      modal.classList.remove("open");
      modal.setAttribute("aria-hidden", "true");
    }}

    window.deleteVendor = async function (id) {{
      try {{
        await apiJson(`/sandbox/ops/api/vendors/${{id}}`, {{ method: "DELETE" }});
        showToast("Vendor deleted");
        await loadVendors();
      }} catch (err) {{
        showToast(err.message || "Failed to delete vendor", true);
      }}
    }};

    document.getElementById("btn-new-vendor").addEventListener("click", openNewVendor);
    document.getElementById("btn-close-vendor-modal").addEventListener("click", closeVendorModal);
    document.getElementById("btn-cancel-vendor").addEventListener("click", closeVendorModal);

    document.getElementById("ops-vendor-form").addEventListener("submit", async (ev) => {{
      ev.preventDefault();
      const editId = document.getElementById("vendor-edit-id").value.trim();
      const payload = {{
        name: document.getElementById("vendor-name").value.trim(),
        tax_id: document.getElementById("vendor-tax-id").value.trim(),
        sla_tier: document.getElementById("vendor-sla").value,
        compliance_status: document.getElementById("vendor-status").value,
        notes: document.getElementById("vendor-notes").value.trim(),
      }};
      try {{
        if (editId) {{
          await apiJson(`/sandbox/ops/api/vendors/${{editId}}`, {{
            method: "PUT",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify(payload),
          }});
          showToast(`Updated vendor ${{payload.name}}`);
        }} else {{
          await apiJson("/sandbox/ops/api/vendors", {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify(payload),
          }});
          showToast(`Added vendor ${{payload.name}}`);
        }}
        closeVendorModal();
        await loadVendors();
      }} catch (err) {{
        showToast(err.message || "Failed to save vendor", true);
      }}
    }});

    async function loadTickets() {{
      const q = document.getElementById("ops-ticket-search").value.trim();
      const statusVal = document.getElementById("ops-ticket-filter").value;
      const params = new URLSearchParams();
      if (q) params.set("q", q);
      if (statusVal) params.set("status", statusVal);
      try {{
        tickets = await apiJson(`/sandbox/ops/api/tickets?${{params.toString()}}`);
        renderTickets();
      }} catch (err) {{
        showToast(err.message || "Failed to load tickets", true);
      }}
    }}

    function renderTickets() {{
      const tbody = document.getElementById("ops-ticket-tbody");
      if (!tickets.length) {{
        tbody.innerHTML = '<tr><td colspan="9" class="empty-state">No tickets found.</td></tr>';
        return;
      }}
      tbody.innerHTML = tickets
        .map((t) => {{
          const prioCls = `badge badge-${{t.priority.toLowerCase()}}`;
          const statusCls = `badge badge-${{t.status.toLowerCase()}}`;
          const refundFmt = "$" + Number(t.refund_amount || 0).toFixed(2);
          return `
            <tr data-ticket-id="${{t.id}}" data-ticket-code="${{escapeHtml(t.ticket_code)}}">
              <td>#${{t.id}}</td>
              <td><strong>${{escapeHtml(t.ticket_code)}}</strong></td>
              <td>${{escapeHtml(t.customer)}}</td>
              <td>${{escapeHtml(t.subject)}}</td>
              <td><span class="${{prioCls}}">${{escapeHtml(t.priority)}}</span></td>
              <td><span class="${{statusCls}}">${{escapeHtml(t.status)}}</span></td>
              <td>${{refundFmt}}</td>
              <td style="font-size:12.5px; color:var(--muted);">${{escapeHtml(t.resolution_notes || "-")}}</td>
              <td>
                <div class="row-actions">
                  <button type="button" class="btn btn-sm" data-testid="edit-ticket-${{t.id}}" onclick="openEditTicket(${{t.id}})">Edit</button>
                  <button type="button" class="btn btn-danger btn-sm" data-testid="delete-ticket-${{t.id}}" onclick="deleteTicket(${{t.id}})">Delete</button>
                </div>
              </td>
            </tr>
          `;
        }})
        .join("");
    }}

    function openNewTicket() {{
      document.getElementById("ticket-modal-title").textContent = "Create Ticket";
      document.getElementById("ticket-edit-id").value = "";
      document.getElementById("ops-ticket-form").reset();
      document.getElementById("ticket-code").readOnly = false;
      document.getElementById("ticket-priority").value = "MEDIUM";
      document.getElementById("ticket-status").value = "OPEN";
      document.getElementById("ticket-refund").value = "0.00";
      const modal = document.getElementById("ops-ticket-modal");
      modal.classList.add("open");
      modal.setAttribute("aria-hidden", "false");
    }}

    window.openEditTicket = function (id) {{
      const t = tickets.find((item) => item.id === id);
      if (!t) return;
      document.getElementById("ticket-modal-title").textContent = `Edit Ticket ${{t.ticket_code}}`;
      document.getElementById("ticket-edit-id").value = String(t.id);
      const codeInput = document.getElementById("ticket-code");
      codeInput.value = t.ticket_code;
      codeInput.readOnly = true;
      document.getElementById("ticket-customer").value = t.customer;
      document.getElementById("ticket-subject").value = t.subject;
      document.getElementById("ticket-priority").value = t.priority;
      document.getElementById("ticket-status").value = t.status;
      document.getElementById("ticket-refund").value = String(t.refund_amount || 0);
      document.getElementById("ticket-notes").value = t.resolution_notes || "";
      const modal = document.getElementById("ops-ticket-modal");
      modal.classList.add("open");
      modal.setAttribute("aria-hidden", "false");
    }};

    function closeTicketModal() {{
      const modal = document.getElementById("ops-ticket-modal");
      modal.classList.remove("open");
      modal.setAttribute("aria-hidden", "true");
    }}

    window.deleteTicket = async function (id) {{
      try {{
        await apiJson(`/sandbox/ops/api/tickets/${{id}}`, {{ method: "DELETE" }});
        showToast("Ticket deleted");
        await loadTickets();
      }} catch (err) {{
        showToast(err.message || "Failed to delete ticket", true);
      }}
    }};

    document.getElementById("btn-new-ticket").addEventListener("click", openNewTicket);
    document.getElementById("btn-close-ticket-modal").addEventListener("click", closeTicketModal);
    document.getElementById("btn-cancel-ticket").addEventListener("click", closeTicketModal);

    document.getElementById("ops-ticket-form").addEventListener("submit", async (ev) => {{
      ev.preventDefault();
      const editId = document.getElementById("ticket-edit-id").value.trim();
      const basePayload = {{
        customer: document.getElementById("ticket-customer").value.trim(),
        subject: document.getElementById("ticket-subject").value.trim(),
        priority: document.getElementById("ticket-priority").value,
        status: document.getElementById("ticket-status").value,
        refund_amount: parseFloat(document.getElementById("ticket-refund").value || "0"),
        resolution_notes: document.getElementById("ticket-notes").value.trim(),
      }};
      try {{
        if (editId) {{
          await apiJson(`/sandbox/ops/api/tickets/${{editId}}`, {{
            method: "PUT",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify(basePayload),
          }});
          showToast("Ticket updated");
        }} else {{
          const createPayload = {{
            ticket_code: document.getElementById("ticket-code").value.trim(),
            ...basePayload,
          }};
          await apiJson("/sandbox/ops/api/tickets", {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify(createPayload),
          }});
          showToast(`Created ticket ${{createPayload.ticket_code}}`);
        }}
        closeTicketModal();
        await loadTickets();
      }} catch (err) {{
        showToast(err.message || "Failed to save ticket", true);
      }}
    }});

    document.getElementById("ops-vendor-search").addEventListener("input", () => loadVendors());
    document.getElementById("ops-vendor-filter").addEventListener("change", () => loadVendors());
    document.getElementById("btn-refresh-vendors").addEventListener("click", () => loadVendors());

    document.getElementById("ops-ticket-search").addEventListener("input", () => loadTickets());
    document.getElementById("ops-ticket-filter").addEventListener("change", () => loadTickets());
    document.getElementById("btn-refresh-tickets").addEventListener("click", () => loadTickets());

    loadVendors();
    loadTickets();
  </script>
</body>
</html>
"""


@ops_router.get("", response_class=HTMLResponse)
@ops_router.get("/", response_class=HTMLResponse, include_in_schema=False)
async def ops_portal_page() -> HTMLResponse:
    """Serve the OpsDesk tabbed Vendors & Tickets portal UI."""
    await apply_network_delay()
    return HTMLResponse(content=_render_ops_html())


# ---------------------------------------------------------------------------
# Vendors REST API
# ---------------------------------------------------------------------------


@ops_router.get("/api/vendors")
async def list_vendors(
    q: str = Query(default="", description="Search vendor name, tax_id, or notes"),
    compliance_status: str = Query(default="", alias="status"),
) -> list[dict[str, Any]]:
    """List OpsDesk vendors matching optional search/compliance filters."""
    await apply_network_delay()
    clauses: list[str] = []
    params: list[Any] = []
    if q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(name LIKE ? OR tax_id LIKE ? OR COALESCE(notes, '') LIKE ?)")
        params.extend([like, like, like])
    if compliance_status.strip():
        clauses.append("UPPER(compliance_status) = UPPER(?)")
        params.append(compliance_status.strip())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM vendors {where_sql} ORDER BY id ASC"
    async with get_db() as db:
        cur = await db.execute(sql, params)
        rows = await cur.fetchall()
        return [_row_to_vendor(row) for row in rows]


@ops_router.get("/api/vendors/{vendor_id}")
async def get_vendor(vendor_id: int) -> dict[str, Any]:
    """Fetch a single vendor by ID."""
    await apply_network_delay()
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM vendors WHERE id = ?", (vendor_id,))
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Vendor {vendor_id} not found")
        return _row_to_vendor(row)


@ops_router.post("/api/vendors", status_code=status.HTTP_201_CREATED)
async def create_vendor(payload: VendorCreate) -> JSONResponse:
    """Create a vendor entry in OpsDesk."""
    await apply_network_delay()
    name = payload.name.strip()
    now = utc_now_iso()
    async with get_db() as db:
        cur = await db.execute(
            "SELECT id FROM vendors WHERE LOWER(name) = LOWER(?)", (name,)
        )
        if await cur.fetchone() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Vendor '{name}' already exists.",
            )

        cur = await db.execute(
            """
            INSERT INTO vendors (name, tax_id, sla_tier, compliance_status, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                payload.tax_id.strip(),
                payload.sla_tier,
                payload.compliance_status,
                payload.notes,
                now,
            ),
        )
        vendor_id = cur.lastrowid
        await log_sandbox_audit(
            db,
            portal="ops",
            action="create_vendor",
            entity_id=vendor_id,
            details={"name": name, "compliance_status": payload.compliance_status},
        )
        await db.commit()
        cur = await db.execute("SELECT * FROM vendors WHERE id = ?", (vendor_id,))
        row = await cur.fetchone()
        return JSONResponse(status_code=status.HTTP_201_CREATED, content=_row_to_vendor(row))


async def _update_vendor_impl(vendor_id: int, payload: VendorUpdate) -> dict[str, Any]:
    await apply_network_delay()
    updates = payload.model_dump(exclude_none=True)
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM vendors WHERE id = ?", (vendor_id,))
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail=f"Vendor {vendor_id} not found")

        if "name" in updates:
            new_name = str(updates["name"]).strip()
            dup = await db.execute(
                "SELECT id FROM vendors WHERE LOWER(name) = LOWER(?) AND id != ?",
                (new_name, vendor_id),
            )
            if await dup.fetchone() is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Vendor '{new_name}' already exists.",
                )
            updates["name"] = new_name
        if "tax_id" in updates:
            updates["tax_id"] = str(updates["tax_id"]).strip()

        if updates:
            updates["updated_at"] = utc_now_iso()
            set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
            values = list(updates.values()) + [vendor_id]
            await db.execute(f"UPDATE vendors SET {set_clause} WHERE id = ?", values)
            await log_sandbox_audit(
                db,
                portal="ops",
                action="update_vendor",
                entity_id=vendor_id,
                details=updates,
            )
            await db.commit()

        cur = await db.execute("SELECT * FROM vendors WHERE id = ?", (vendor_id,))
        row = await cur.fetchone()
        return _row_to_vendor(row)


@ops_router.put("/api/vendors/{vendor_id}")
async def put_vendor(vendor_id: int, payload: VendorUpdate) -> dict[str, Any]:
    """Update a vendor via PUT."""
    return await _update_vendor_impl(vendor_id, payload)


@ops_router.patch("/api/vendors/{vendor_id}")
async def patch_vendor(vendor_id: int, payload: VendorUpdate) -> dict[str, Any]:
    """Partially update a vendor via PATCH."""
    return await _update_vendor_impl(vendor_id, payload)


@ops_router.delete("/api/vendors/{vendor_id}")
async def delete_vendor(vendor_id: int) -> dict[str, Any]:
    """Delete a vendor by ID."""
    await apply_network_delay()
    async with get_db() as db:
        cur = await db.execute("SELECT id FROM vendors WHERE id = ?", (vendor_id,))
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail=f"Vendor {vendor_id} not found")
        await db.execute("DELETE FROM vendors WHERE id = ?", (vendor_id,))
        await log_sandbox_audit(
            db,
            portal="ops",
            action="delete_vendor",
            entity_id=vendor_id,
        )
        await db.commit()
        return {"deleted": True, "id": vendor_id}


# ---------------------------------------------------------------------------
# Tickets REST API
# ---------------------------------------------------------------------------


@ops_router.get("/api/tickets")
async def list_tickets(
    q: str = Query(default="", description="Search ticket code, customer, subject, or notes"),
    ticket_status: str = Query(default="", alias="status"),
    priority: str = Query(default=""),
) -> list[dict[str, Any]]:
    """List OpsDesk support tickets matching optional filters."""
    await apply_network_delay()
    clauses: list[str] = []
    params: list[Any] = []
    if q.strip():
        like = f"%{q.strip()}%"
        clauses.append(
            "(ticket_code LIKE ? OR customer LIKE ? OR subject LIKE ? OR COALESCE(resolution_notes, '') LIKE ?)"
        )
        params.extend([like, like, like, like])
    if ticket_status.strip():
        clauses.append("UPPER(status) = UPPER(?)")
        params.append(ticket_status.strip())
    if priority.strip():
        clauses.append("UPPER(priority) = UPPER(?)")
        params.append(priority.strip())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM tickets {where_sql} ORDER BY id ASC"
    async with get_db() as db:
        cur = await db.execute(sql, params)
        rows = await cur.fetchall()
        return [_row_to_ticket(row) for row in rows]


@ops_router.get("/api/tickets/{ticket_id}")
async def get_ticket(ticket_id: int) -> dict[str, Any]:
    """Fetch a single support ticket by numeric ID."""
    await apply_network_delay()
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,))
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")
        return _row_to_ticket(row)


@ops_router.post("/api/tickets", status_code=status.HTTP_201_CREATED)
async def create_ticket(payload: TicketCreate) -> JSONResponse:
    """Create a support ticket in OpsDesk."""
    await apply_network_delay()
    code = payload.ticket_code.strip()
    now = utc_now_iso()
    async with get_db() as db:
        cur = await db.execute(
            "SELECT id FROM tickets WHERE LOWER(ticket_code) = LOWER(?)", (code,)
        )
        if await cur.fetchone() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Ticket code '{code}' already exists.",
            )

        cur = await db.execute(
            """
            INSERT INTO tickets (ticket_code, customer, subject, priority, status, refund_amount, resolution_notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code,
                payload.customer.strip(),
                payload.subject.strip(),
                payload.priority,
                payload.status,
                float(payload.refund_amount),
                payload.resolution_notes,
                now,
            ),
        )
        ticket_id = cur.lastrowid
        await log_sandbox_audit(
            db,
            portal="ops",
            action="create_ticket",
            entity_id=ticket_id,
            details={"ticket_code": code, "status": payload.status},
        )
        await db.commit()
        cur = await db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,))
        row = await cur.fetchone()
        return JSONResponse(status_code=status.HTTP_201_CREATED, content=_row_to_ticket(row))


async def _update_ticket_impl(ticket_id: int, payload: TicketUpdate) -> dict[str, Any]:
    await apply_network_delay()
    updates = payload.model_dump(exclude_none=True)
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,))
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")

        if "customer" in updates:
            updates["customer"] = str(updates["customer"]).strip()
        if "subject" in updates:
            updates["subject"] = str(updates["subject"]).strip()
        if "refund_amount" in updates:
            updates["refund_amount"] = float(updates["refund_amount"])

        if updates:
            updates["updated_at"] = utc_now_iso()
            set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
            values = list(updates.values()) + [ticket_id]
            await db.execute(f"UPDATE tickets SET {set_clause} WHERE id = ?", values)
            await log_sandbox_audit(
                db,
                portal="ops",
                action="update_ticket",
                entity_id=ticket_id,
                details=updates,
            )
            await db.commit()

        cur = await db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,))
        row = await cur.fetchone()
        return _row_to_ticket(row)


@ops_router.put("/api/tickets/{ticket_id}")
async def put_ticket(ticket_id: int, payload: TicketUpdate) -> dict[str, Any]:
    """Update a support ticket via PUT."""
    return await _update_ticket_impl(ticket_id, payload)


@ops_router.patch("/api/tickets/{ticket_id}")
async def patch_ticket(ticket_id: int, payload: TicketUpdate) -> dict[str, Any]:
    """Partially update a support ticket via PATCH."""
    return await _update_ticket_impl(ticket_id, payload)


@ops_router.delete("/api/tickets/{ticket_id}")
async def delete_ticket(ticket_id: int) -> dict[str, Any]:
    """Delete a support ticket by ID."""
    await apply_network_delay()
    async with get_db() as db:
        cur = await db.execute("SELECT id FROM tickets WHERE id = ?", (ticket_id,))
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")
        await db.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
        await log_sandbox_audit(
            db,
            portal="ops",
            action="delete_ticket",
            entity_id=ticket_id,
        )
        await db.commit()
        return {"deleted": True, "id": ticket_id}
