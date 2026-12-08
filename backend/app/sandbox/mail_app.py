"""CentrMail sandboxed webmail portal (/sandbox/mail) & REST API."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from backend.app.config import get_settings
from backend.app.db.database import get_db
from backend.app.db.models import EmailCreate, EmailPatch, utc_now_iso
from backend.app.sandbox.chaos import apply_network_delay
from backend.app.sandbox.seed_data import generate_invoice_pdf_bytes
from backend.app.sandbox.ui_shared import (
    PORTAL_BASE_CSS,
    SHARED_JS,
    log_sandbox_audit,
    render_portal_header,
)

mail_router = APIRouter(prefix="/sandbox/mail", tags=["sandbox-mail"])

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _row_to_email(row: Any) -> dict[str, Any]:
    attachment_name = row["attachment_name"]
    return {
        "id": row["id"],
        "sender": row["sender"],
        "recipient": row["recipient"],
        "subject": row["subject"],
        "body": row["body"],
        "attachment_name": attachment_name,
        "attachment_path": row["attachment_path"],
        "attachment_url": (
            f"/sandbox/mail/api/attachments/{attachment_name}"
            if attachment_name
            else None
        ),
        "is_read": bool(row["is_read"]),
        "received_at": row["received_at"],
    }


def _sanitize_pdf_filename(raw_name: str) -> str:
    leaf = Path(raw_name).name
    cleaned = _SAFE_FILENAME_RE.sub("_", leaf).strip("._")
    if not cleaned:
        cleaned = "attachment.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned


def _resolve_unique_upload_path(filename: str) -> tuple[str, Path]:
    settings = get_settings()
    uploads_dir = (settings.files_dir / "uploads").resolve()
    invoices_dir = (settings.files_dir / "invoices").resolve()
    uploads_dir.mkdir(parents=True, exist_ok=True)

    safe_name = _sanitize_pdf_filename(filename)
    candidate = (uploads_dir / safe_name).resolve()
    if not candidate.is_relative_to(uploads_dir):
        raise HTTPException(status_code=400, detail="Invalid upload filename")

    if candidate.exists() or (invoices_dir / safe_name).exists():
        stem = candidate.stem
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
        safe_name = f"{stem}_{stamp}.pdf"
        candidate = (uploads_dir / safe_name).resolve()

    return safe_name, candidate


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _render_mail_html() -> str:
    header = render_portal_header("mail", "CentrMail")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>CentrMail — Enterprise Sandbox Inbox</title>
  <style>
    {PORTAL_BASE_CSS}
    .mail-layout {{
      display: grid;
      grid-template-columns: 390px 1fr;
      min-height: 620px;
    }}
    @media (max-width: 900px) {{
      .mail-layout {{ grid-template-columns: 1fr; }}
    }}
    .mail-list {{
      border-right: 1px solid var(--border);
      max-height: 700px;
      overflow-y: auto;
      background: var(--surface);
    }}
    .email-item {{
      padding: 13px 16px;
      border-bottom: 1px solid var(--border);
      cursor: pointer;
      transition: background 0.12s;
      display: flex;
      flex-direction: column;
      gap: 5px;
    }}
    .email-item:hover {{ background: #f8fafc; }}
    .email-item.selected {{
      background: var(--primary-soft);
      border-left: 3px solid var(--primary);
    }}
    .email-item.unread .email-subject {{ font-weight: 700; color: var(--text); }}
    .email-top {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      font-size: 12px;
      color: var(--subtle);
    }}
    .email-sender {{
      font-weight: 600;
      color: var(--muted);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }}
    .email-subject {{
      font-size: 13.5px;
      font-weight: 500;
      color: var(--text);
    }}
    .email-meta {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }}
    .mail-detail {{
      padding: 22px 24px;
      background: var(--surface);
      display: flex;
      flex-direction: column;
      gap: 16px;
    }}
    .detail-header {{
      border-bottom: 1px solid var(--border);
      padding-bottom: 14px;
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 14px;
      flex-wrap: wrap;
    }}
    .detail-subject {{
      margin: 0 0 8px 0;
      font-size: 19px;
      line-height: 1.3;
    }}
    .detail-meta-grid {{
      display: grid;
      grid-template-columns: auto 1fr;
      gap: 4px 12px;
      font-size: 13px;
      color: var(--muted);
    }}
    .detail-body {{
      white-space: pre-wrap;
      font-size: 14px;
      line-height: 1.65;
      color: var(--text);
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 16px;
      min-height: 180px;
    }}
    .attachment-box {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 12px 14px;
      border: 1px solid #bfdbfe;
      background: #eff6ff;
      border-radius: 8px;
    }}
    .autopdf-box {{
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
      margin-top: 6px;
      display: none;
    }}
    .autopdf-box.open {{ display: block; }}
  </style>
</head>
<body>
  {header}
  <main class="container">
    <div class="card">
      <div class="toolbar">
        <div class="toolbar-group">
          <input
            type="text"
            id="mail-search"
            data-testid="mail-search"
            placeholder="Search sender, subject, invoice..."
            style="min-width: 260px;"
          />
          <select id="mail-filter" data-testid="mail-filter" aria-label="Filter emails">
            <option value="all">All Messages</option>
            <option value="unread">Unread Only</option>
            <option value="attachments">Has Attachment</option>
          </select>
          <button type="button" class="btn" id="btn-mail-refresh" data-testid="btn-mail-refresh">
            Refresh
          </button>
        </div>
        <div class="toolbar-group">
          <span id="mail-count" style="font-size: 12px; color: var(--subtle);">0 messages</span>
          <button type="button" class="btn btn-primary" id="btn-compose-email" data-testid="btn-compose-email">
            + Compose Email
          </button>
        </div>
      </div>

      <div class="mail-layout">
        <section class="mail-list" id="email-list" data-testid="email-list" aria-label="Email Thread List">
          <div class="empty-state">Loading inbox...</div>
        </section>

        <section class="mail-detail" id="email-detail" data-testid="email-detail" aria-label="Email Detail Pane">
          <div class="empty-state">Select a message from the inbox to inspect details and PDF attachments.</div>
        </section>
      </div>
    </div>
  </main>

  <div class="modal-backdrop" id="compose-modal" data-testid="compose-modal" aria-hidden="true">
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="compose-modal-title">
      <div class="modal-header">
        <h3 id="compose-modal-title">Compose &amp; Send Email</h3>
        <button type="button" class="btn btn-sm" id="btn-close-compose" aria-label="Close">✕</button>
      </div>
      <form id="compose-form" data-testid="compose-form">
        <div class="modal-body">
          <div class="form-grid">
            <div class="form-field">
              <label for="compose-from">From</label>
              <input type="email" id="compose-from" data-testid="compose-from" value="billing@vendor-sandbox.local" required />
            </div>
            <div class="form-field">
              <label for="compose-to">To</label>
              <input type="email" id="compose-to" data-testid="compose-to" value="ap@centr-sandbox.local" required />
            </div>
            <div class="form-field full">
              <label for="compose-subject">Subject</label>
              <input type="text" id="compose-subject" data-testid="compose-subject" placeholder="e.g. Vendor Invoice INV-2026-901" required />
            </div>
            <div class="form-field full">
              <label for="compose-body">Body</label>
              <textarea id="compose-body" data-testid="compose-body" rows="4" placeholder="Message body..." required></textarea>
            </div>
            <div class="form-field full">
              <label for="compose-attachment">Attach PDF Invoice (optional)</label>
              <input type="file" accept=".pdf" id="compose-attachment" data-testid="compose-attachment" />
            </div>
            <div class="form-field full">
              <label style="display:flex; align-items:center; gap:8px; cursor:pointer;">
                <input type="checkbox" id="compose-autopdf" data-testid="compose-autopdf" />
                <span>Auto-generate invoice PDF from fields (when no PDF file is uploaded)</span>
              </label>
              <div class="autopdf-box" id="autopdf-fields" data-testid="autopdf-fields">
                <div class="form-grid">
                  <div class="form-field">
                    <label for="compose-pdf-vendor">PDF Vendor</label>
                    <input type="text" id="compose-pdf-vendor" data-testid="compose-pdf-vendor" placeholder="Vendor Name" />
                  </div>
                  <div class="form-field">
                    <label for="compose-pdf-invoice-no">PDF Invoice No</label>
                    <input type="text" id="compose-pdf-invoice-no" data-testid="compose-pdf-invoice-no" placeholder="INV-CUSTOM-001" />
                  </div>
                  <div class="form-field">
                    <label for="compose-pdf-amount">PDF Amount (USD)</label>
                    <input type="number" step="0.01" min="0" id="compose-pdf-amount" data-testid="compose-pdf-amount" placeholder="1250.00" />
                  </div>
                  <div class="form-field">
                    <label for="compose-pdf-due-date">PDF Due Date</label>
                    <input type="date" id="compose-pdf-due-date" data-testid="compose-pdf-due-date" />
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn" id="btn-cancel-compose" data-testid="btn-cancel-compose">Cancel</button>
          <button type="submit" class="btn btn-primary" id="btn-send-email" data-testid="btn-send-email">Send Email</button>
        </div>
      </form>
    </div>
  </div>

  <div class="toast" id="portal-toast" role="status" aria-live="polite"></div>

  <script>
    {SHARED_JS}

    let emails = [];
    let selectedEmailId = null;

    function formatDate(isoStr) {{
      if (!isoStr) return "";
      return isoStr.replace("T", " ").slice(0, 16);
    }}

    async function loadEmails() {{
      const q = document.getElementById("mail-search").value.trim();
      const filter = document.getElementById("mail-filter").value;
      const params = new URLSearchParams();
      if (q) params.set("q", q);
      if (filter === "unread") params.set("unread_only", "true");
      if (filter === "attachments") params.set("has_attachment", "true");
      try {{
        emails = await apiJson(`/sandbox/mail/api/emails?${{params.toString()}}`);
        document.getElementById("mail-count").textContent = `${{emails.length}} message${{emails.length === 1 ? "" : "s"}}`;
        renderEmailList();
        if (selectedEmailId) {{
          const stillThere = emails.find((e) => e.id === selectedEmailId);
          if (stillThere) {{
            renderDetail(stillThere);
          }} else if (emails.length > 0) {{
            selectedEmailId = emails[0].id;
            renderEmailList();
            renderDetail(emails[0]);
          }} else {{
            selectedEmailId = null;
            renderEmptyDetail();
          }}
        }} else if (emails.length > 0) {{
          selectedEmailId = emails[0].id;
          renderEmailList();
          renderDetail(emails[0]);
        }} else {{
          renderEmptyDetail();
        }}
      }} catch (err) {{
        showToast(err.message || "Failed to load emails", true);
      }}
    }}

    function renderEmailList() {{
      const listEl = document.getElementById("email-list");
      if (!emails.length) {{
        listEl.innerHTML = '<div class="empty-state">No matching messages found.</div>';
        return;
      }}
      listEl.innerHTML = emails
        .map((email) => {{
          const isSelected = email.id === selectedEmailId;
          const unreadCls = email.is_read ? "" : "unread";
          const selCls = isSelected ? "selected" : "";
          const unreadBadge = email.is_read
            ? ""
            : '<span class="badge badge-info" data-testid="unread-badge">UNREAD</span>';
          const attBadge = email.attachment_name
            ? `<span class="badge badge-pending" data-testid="attachment-badge">PDF: ${{escapeHtml(email.attachment_name)}}</span>`
            : "";
          return `
            <div
              class="email-item ${{unreadCls}} ${{selCls}}"
              data-email-id="${{email.id}}"
              data-testid="email-item-${{email.id}}"
              data-unread="${{email.is_read ? "false" : "true"}}"
              data-attachment="${{escapeHtml(email.attachment_name || "")}}"
              role="button"
              tabindex="0"
            >
              <div class="email-top">
                <span class="email-sender">${{escapeHtml(email.sender)}}</span>
                <span>${{escapeHtml(formatDate(email.received_at))}}</span>
              </div>
              <div class="email-subject">${{escapeHtml(email.subject)}}</div>
              <div class="email-meta">${{unreadBadge}}${{attBadge}}</div>
            </div>
          `;
        }})
        .join("");

      listEl.querySelectorAll(".email-item").forEach((el) => {{
        el.addEventListener("click", () => selectEmail(Number(el.dataset.emailId)));
        el.addEventListener("keydown", (ev) => {{
          if (ev.key === "Enter" || ev.key === " ") {{
            ev.preventDefault();
            selectEmail(Number(el.dataset.emailId));
          }}
        }});
      }});
    }}

    function renderEmptyDetail() {{
      document.getElementById("email-detail").innerHTML =
        '<div class="empty-state">Select a message from the inbox to inspect details and PDF attachments.</div>';
    }}

    function selectEmail(id) {{
      selectedEmailId = id;
      const email = emails.find((e) => e.id === id);
      renderEmailList();
      if (email) renderDetail(email);
    }}

    function renderDetail(email) {{
      const detailEl = document.getElementById("email-detail");
      const attachmentBlock = email.attachment_name
        ? `
          <div class="attachment-box" data-testid="attachment-box">
            <div>
              <strong>PDF Attachment:</strong>
              <span>${{escapeHtml(email.attachment_name)}}</span>
            </div>
            <a
              id="attachment-link"
              data-testid="attachment-link"
              class="btn btn-primary btn-sm"
              href="${{escapeHtml(email.attachment_url)}}"
              download="${{escapeHtml(email.attachment_name)}}"
            >
              Download PDF
            </a>
          </div>
        `
        : "";

      detailEl.innerHTML = `
        <div class="detail-header">
          <div>
            <h2 class="detail-subject" id="detail-subject">${{escapeHtml(email.subject)}}</h2>
            <div class="detail-meta-grid">
              <strong>From:</strong><span id="detail-sender">${{escapeHtml(email.sender)}}</span>
              <strong>To:</strong><span id="detail-recipient">${{escapeHtml(email.recipient)}}</span>
              <strong>Received:</strong><span>${{escapeHtml(formatDate(email.received_at))}}</span>
              <strong>Status:</strong><span>${{email.is_read ? "Read" : "Unread"}}</span>
            </div>
          </div>
          <div class="toolbar-group">
            <button
              type="button"
              class="btn btn-sm"
              id="btn-toggle-read"
              data-testid="btn-toggle-read"
            >
              ${{email.is_read ? "Mark Unread" : "Mark Read"}}
            </button>
            <button
              type="button"
              class="btn btn-danger btn-sm"
              id="btn-delete-email"
              data-testid="btn-delete-email"
            >
              Delete
            </button>
          </div>
        </div>
        ${{attachmentBlock}}
        <div class="detail-body" id="detail-body">${{escapeHtml(email.body)}}</div>
      `;

      document.getElementById("btn-toggle-read").addEventListener("click", async () => {{
        try {{
          const updated = await apiJson(`/sandbox/mail/api/emails/${{email.id}}`, {{
            method: "PATCH",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify({{ is_read: !email.is_read }}),
          }});
          emails = emails.map((item) => (item.id === updated.id ? updated : item));
          renderEmailList();
          renderDetail(updated);
          showToast(updated.is_read ? "Marked as read" : "Marked as unread");
        }} catch (err) {{
          showToast(err.message || "Failed to update read status", true);
        }}
      }});

      document.getElementById("btn-delete-email").addEventListener("click", async () => {{
        try {{
          await apiJson(`/sandbox/mail/api/emails/${{email.id}}`, {{ method: "DELETE" }});
          showToast("Email deleted");
          selectedEmailId = null;
          await loadEmails();
        }} catch (err) {{
          showToast(err.message || "Failed to delete email", true);
        }}
      }});
    }}

    function openComposeModal() {{
      const modal = document.getElementById("compose-modal");
      modal.classList.add("open");
      modal.setAttribute("aria-hidden", "false");
    }}

    function closeComposeModal() {{
      const modal = document.getElementById("compose-modal");
      modal.classList.remove("open");
      modal.setAttribute("aria-hidden", "true");
    }}

    document.getElementById("btn-compose-email").addEventListener("click", openComposeModal);
    document.getElementById("btn-close-compose").addEventListener("click", closeComposeModal);
    document.getElementById("btn-cancel-compose").addEventListener("click", closeComposeModal);

    document.getElementById("compose-autopdf").addEventListener("change", (ev) => {{
      const box = document.getElementById("autopdf-fields");
      box.classList.toggle("open", ev.target.checked);
    }});

    document.getElementById("compose-form").addEventListener("submit", async (ev) => {{
      ev.preventDefault();
      const formData = new FormData();
      formData.append("sender", document.getElementById("compose-from").value.trim());
      formData.append("recipient", document.getElementById("compose-to").value.trim());
      formData.append("subject", document.getElementById("compose-subject").value.trim());
      formData.append("body", document.getElementById("compose-body").value.trim());

      const fileInput = document.getElementById("compose-attachment");
      if (fileInput.files && fileInput.files.length > 0) {{
        formData.append("attachment", fileInput.files[0]);
      }}

      const autoPdf = document.getElementById("compose-autopdf").checked;
      formData.append("auto_generate_pdf", autoPdf ? "true" : "false");
      if (autoPdf) {{
        formData.append("pdf_vendor", document.getElementById("compose-pdf-vendor").value.trim());
        formData.append("pdf_invoice_no", document.getElementById("compose-pdf-invoice-no").value.trim());
        formData.append("pdf_amount", document.getElementById("compose-pdf-amount").value.trim() || "0");
        formData.append("pdf_due_date", document.getElementById("compose-pdf-due-date").value.trim());
      }}

      try {{
        const created = await apiJson("/sandbox/mail/api/emails", {{
          method: "POST",
          body: formData,
        }});
        closeComposeModal();
        document.getElementById("compose-form").reset();
        document.getElementById("compose-from").value = "billing@vendor-sandbox.local";
        document.getElementById("compose-to").value = "ap@centr-sandbox.local";
        document.getElementById("autopdf-fields").classList.remove("open");
        selectedEmailId = created.id;
        showToast("Email sent to inbox");
        await loadEmails();
      }} catch (err) {{
        showToast(err.message || "Failed to send email", true);
      }}
    }});

    document.getElementById("mail-search").addEventListener("input", () => loadEmails());
    document.getElementById("mail-filter").addEventListener("change", () => loadEmails());
    document.getElementById("btn-mail-refresh").addEventListener("click", () => loadEmails());

    loadEmails();
  </script>
</body>
</html>
"""


@mail_router.get("", response_class=HTMLResponse)
@mail_router.get("/", response_class=HTMLResponse, include_in_schema=False)
async def mail_portal_page() -> HTMLResponse:
    """Serve the CentrMail interactive webmail UI."""
    await apply_network_delay()
    return HTMLResponse(content=_render_mail_html())


@mail_router.get("/api/emails")
async def list_emails(
    q: str = Query(default="", description="Search sender, subject, body, or attachment"),
    unread_only: bool = Query(default=False),
    has_attachment: bool = Query(default=False),
    filter: str = Query(default="", description="Optional alias: all | unread | attachments"),
) -> list[dict[str, Any]]:
    """List emails matching optional search and filter criteria."""
    await apply_network_delay()
    flt = filter.strip().lower()
    if flt == "unread":
        unread_only = True
    elif flt == "attachments":
        has_attachment = True

    clauses: list[str] = []
    params: list[Any] = []
    if q.strip():
        like = f"%{q.strip()}%"
        clauses.append(
            "(sender LIKE ? OR recipient LIKE ? OR subject LIKE ? OR body LIKE ? OR COALESCE(attachment_name, '') LIKE ?)"
        )
        params.extend([like, like, like, like, like])
    if unread_only:
        clauses.append("is_read = 0")
    if has_attachment:
        clauses.append("attachment_name IS NOT NULL AND attachment_name != ''")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM emails {where_sql} ORDER BY received_at DESC, id DESC"

    async with get_db() as db:
        cur = await db.execute(sql, params)
        rows = await cur.fetchall()
        return [_row_to_email(row) for row in rows]


@mail_router.get("/api/emails/{email_id}")
async def get_email(email_id: int) -> dict[str, Any]:
    """Return a single email record by ID."""
    await apply_network_delay()
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM emails WHERE id = ?", (email_id,))
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Email {email_id} not found")
        return _row_to_email(row)


@mail_router.post("/api/emails", status_code=status.HTTP_201_CREATED)
async def create_email(request: Request) -> JSONResponse:
    """Create and deliver a new email (supports multipart/form-data with PDF or JSON)."""
    await apply_network_delay()
    content_type = (request.headers.get("content-type") or "").lower()

    upload_file: UploadFile | None = None
    auto_pdf = False
    pdf_vendor = ""
    pdf_invoice_no = ""
    pdf_amount: float | None = None
    pdf_due_date = ""
    pdf_notes = ""

    if "application/json" in content_type:
        try:
            payload_raw = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid JSON body: {exc}") from exc
        if not isinstance(payload_raw, dict):
            raise HTTPException(status_code=400, detail="JSON body must be an object")
        try:
            email_in = EmailCreate(
                sender=str(payload_raw.get("sender", "")).strip(),
                recipient=str(payload_raw.get("recipient") or "ap@centr-sandbox.local").strip(),
                subject=str(payload_raw.get("subject", "")).strip(),
                body=str(payload_raw.get("body", "")).strip(),
            )
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=exc.errors()) from exc

        auto_pdf = _parse_bool(payload_raw.get("auto_generate_pdf"))
        pdf_vendor = str(payload_raw.get("pdf_vendor") or "").strip()
        pdf_invoice_no = str(payload_raw.get("pdf_invoice_no") or "").strip()
        if payload_raw.get("pdf_amount") not in (None, ""):
            try:
                pdf_amount = float(payload_raw["pdf_amount"])
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=422, detail="Invalid pdf_amount") from exc
        pdf_due_date = str(payload_raw.get("pdf_due_date") or "").strip()
        pdf_notes = str(payload_raw.get("pdf_notes") or "").strip()
    else:
        form = await request.form()
        try:
            email_in = EmailCreate(
                sender=str(form.get("sender") or "").strip(),
                recipient=str(form.get("recipient") or "ap@centr-sandbox.local").strip(),
                subject=str(form.get("subject") or "").strip(),
                body=str(form.get("body") or "").strip(),
            )
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=exc.errors()) from exc

        maybe_file = form.get("attachment")
        if isinstance(maybe_file, UploadFile) and maybe_file.filename:
            upload_file = maybe_file

        auto_pdf = _parse_bool(form.get("auto_generate_pdf"))
        pdf_vendor = str(form.get("pdf_vendor") or "").strip()
        pdf_invoice_no = str(form.get("pdf_invoice_no") or "").strip()
        raw_amount = form.get("pdf_amount")
        if raw_amount not in (None, ""):
            try:
                pdf_amount = float(str(raw_amount))
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Invalid pdf_amount") from exc
        pdf_due_date = str(form.get("pdf_due_date") or "").strip()
        pdf_notes = str(form.get("pdf_notes") or "").strip()

    attachment_name: str | None = None
    attachment_path: str | None = None

    if upload_file is not None:
        raw_filename = upload_file.filename or ""
        if not raw_filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Only .pdf attachments are supported")
        file_bytes = await upload_file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Uploaded PDF attachment is empty")
        safe_name, dest_path = _resolve_unique_upload_path(raw_filename)
        dest_path.write_bytes(file_bytes)
        attachment_name = safe_name
        attachment_path = f"uploads/{safe_name}"
    elif auto_pdf:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        inv_no = pdf_invoice_no or f"INV-AUTO-{stamp}"
        vendor = pdf_vendor or email_in.sender
        amount = pdf_amount if pdf_amount is not None else 0.0
        if amount < 0:
            raise HTTPException(status_code=422, detail="pdf_amount must be non-negative")
        due_date = pdf_due_date or utc_now_iso()[:10]
        notes = pdf_notes or email_in.body[:280]
        pdf_bytes = generate_invoice_pdf_bytes(
            vendor=vendor,
            invoice_no=inv_no,
            amount=amount,
            due_date=due_date,
            notes=notes,
        )
        safe_name, dest_path = _resolve_unique_upload_path(f"{inv_no}.pdf")
        dest_path.write_bytes(pdf_bytes)
        attachment_name = safe_name
        attachment_path = f"uploads/{safe_name}"

    received_at = utc_now_iso()
    async with get_db() as db:
        cur = await db.execute(
            """
            INSERT INTO emails (sender, recipient, subject, body, attachment_name, attachment_path, is_read, received_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                email_in.sender,
                email_in.recipient,
                email_in.subject,
                email_in.body,
                attachment_name,
                attachment_path,
                received_at,
            ),
        )
        email_id = cur.lastrowid
        await log_sandbox_audit(
            db,
            portal="mail",
            action="create_email",
            entity_id=email_id,
            actor=email_in.sender,
            details={"subject": email_in.subject, "attachment": attachment_name},
        )
        await db.commit()

        cur = await db.execute("SELECT * FROM emails WHERE id = ?", (email_id,))
        row = await cur.fetchone()
        return JSONResponse(status_code=status.HTTP_201_CREATED, content=_row_to_email(row))


@mail_router.patch("/api/emails/{email_id}")
async def patch_email(email_id: int, patch: EmailPatch) -> dict[str, Any]:
    """Update email read/unread status."""
    await apply_network_delay()
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM emails WHERE id = ?", (email_id,))
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail=f"Email {email_id} not found")

        await db.execute(
            "UPDATE emails SET is_read = ? WHERE id = ?",
            (1 if patch.is_read else 0, email_id),
        )
        await log_sandbox_audit(
            db,
            portal="mail",
            action="patch_email",
            entity_id=email_id,
            details={"is_read": patch.is_read},
        )
        await db.commit()

        cur = await db.execute("SELECT * FROM emails WHERE id = ?", (email_id,))
        row = await cur.fetchone()
        return _row_to_email(row)


@mail_router.delete("/api/emails/{email_id}")
async def delete_email(email_id: int) -> dict[str, Any]:
    """Delete an email by ID."""
    await apply_network_delay()
    async with get_db() as db:
        cur = await db.execute("SELECT id FROM emails WHERE id = ?", (email_id,))
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail=f"Email {email_id} not found")
        await db.execute("DELETE FROM emails WHERE id = ?", (email_id,))
        await log_sandbox_audit(
            db,
            portal="mail",
            action="delete_email",
            entity_id=email_id,
        )
        await db.commit()
        return {"deleted": True, "id": email_id}


@mail_router.get("/api/attachments/{filename}")
async def download_attachment(filename: str) -> FileResponse:
    """Safely serve a PDF attachment jailed to sandbox invoices/ or uploads/."""
    await apply_network_delay()
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename")

    settings = get_settings()
    allowed_dirs = (
        (settings.files_dir / "invoices").resolve(),
        (settings.files_dir / "uploads").resolve(),
    )
    for base_dir in allowed_dirs:
        candidate = (base_dir / filename).resolve()
        if not candidate.is_relative_to(base_dir):
            raise HTTPException(status_code=400, detail="Invalid attachment path")
        if candidate.is_file():
            return FileResponse(
                path=candidate,
                media_type="application/pdf",
                filename=filename,
            )

    raise HTTPException(status_code=404, detail=f"Attachment '{filename}' not found")
