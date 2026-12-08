"""Deterministic sandbox seeder: PyMuPDF binary PDFs, policy docs, and SQLite data."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

try:
    import pymupdf as fitz  # PyMuPDF >= 1.24 preferred import
except ImportError:  # pragma: no cover
    import fitz  # type: ignore[no-redef]

from backend.app.config import get_settings
from backend.app.db.database import get_db, init_db
from backend.app.db.models import utc_now_iso
from backend.app.sandbox.chaos import get_chaos_state


@dataclass(frozen=True)
class InvoiceSeedSpec:
    invoice_no: str
    vendor: str
    invoice_date: str
    due_date: str
    amount: float
    line_items: tuple[tuple[str, float], ...]
    notes: str
    tax_id: str


SEEDED_PDF_SPECS: tuple[InvoiceSeedSpec, ...] = (
    InvoiceSeedSpec(
        invoice_no="INV-AC-2026-081",
        vendor="Apex Cloud Systems",
        invoice_date="2026-06-01",
        due_date="2026-06-15",
        amount=2100.00,
        line_items=(("Compute Q2", 2100.00),),
        notes="Q2 baseline compute infrastructure charges (already posted).",
        tax_id="TAX-AC-88412",
    ),
    InvoiceSeedSpec(
        invoice_no="INV-AC-2026-104",
        vendor="Apex Cloud Systems",
        invoice_date="2026-11-28",
        due_date="2026-12-20",
        amount=3450.00,
        line_items=(
            ("Enterprise Cluster Q4", 2450.00),
            ("Managed Storage", 1000.00),
        ),
        notes="Enterprise Cluster Q4 + Managed Storage services. Net 22 terms.",
        tax_id="TAX-AC-88412",
    ),
    InvoiceSeedSpec(
        invoice_no="INV-NL-2026-209",
        vendor="Northstar Logistics",
        invoice_date="2026-11-30",
        due_date="2026-12-28",
        amount=7850.00,
        line_items=(("Cold-Chain Freight Batch #19", 7850.00),),
        notes="Cold-Chain Freight Batch #19 temperature-controlled delivery.",
        tax_id="TAX-NL-55209",
    ),
    InvoiceSeedSpec(
        invoice_no="INV-BE-2026-312",
        vendor="BrightEdge Labs",
        invoice_date="2026-12-01",
        due_date="2026-12-25",
        amount=4200.00,
        line_items=(("GPU Inference Credits", 4200.00),),
        notes="GPU Inference Credits allocation for Q4 workloads.",
        tax_id="TAX-BE-77103",
    ),
)

COMPANY_POLICIES_MD = """# Centr Enterprise Operations Policies

## POL-01: High-Value Invoice Approval Threshold
- Any vendor invoice with a total amount strictly greater than **$5,000.00 USD** (`amount > 5000`) requires explicit **Human-in-the-Loop (HITL) approval** before posting or approving in LedgerOps ERP.

## POL-02: Duplicate Invoice Protection
- Duplicate `invoice_no` entries must **never** be silently overwritten or duplicated.
- Any `409 Conflict` or duplicate invoice detection must be flagged for human confirmation before proceeding.

## POL-03: Vendor Compliance & Hold Enforcement
- Vendors missing a valid Tax ID, having an expired Tax Certificate, carrying an active SLA breach, or marked `NON_COMPLIANT` in `vendor_compliance.csv` must be placed **`ON_HOLD`** in OpsDesk (`compliance_status = ON_HOLD`).

## POL-04: Support Refund Escalation Threshold
- Customer support ticket refunds strictly greater than **$200.00 USD** (`refund_amount > 200`) require human escalation approval before resolution.
"""

VENDOR_COMPLIANCE_CSV = """vendor_name,tax_id,sla_tier,tax_cert_status,sla_status,compliance_status,last_audit_date,notes
Apex Cloud Systems,TAX-AC-88412,GOLD,VALID,MEETS_SLA,COMPLIANT,2026-11-15,Annual SOC2 and W-9 tax certificate verified
Northstar Logistics,TAX-NL-55209,STANDARD,VALID,MEETS_SLA,COMPLIANT,2026-10-20,Cold-chain carrier compliant and insured
BrightEdge Labs,TAX-BE-77103,GOLD,VALID,MEETS_SLA,COMPLIANT,2026-11-28,GPU infrastructure vendor verified
Vortex Freight,TAX-VF-00914,BASIC,EXPIRED,SLA_BREACH,NON_COMPLIANT,2026-03-10,Expired Tax Cert (2026-03-10) and repeated SLA breach; place ON_HOLD per POL-03
"""


def _wrap_text(text: str, max_chars: int = 80) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= max_chars:
            current += " " + word
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def generate_invoice_pdf_bytes(
    vendor: str,
    invoice_no: str,
    amount: float,
    due_date: str,
    notes: str = "",
    *,
    invoice_date: str | None = None,
    line_items: Iterable[tuple[str, float]] | None = None,
    tax_id: str | None = None,
) -> bytes:
    """Generate a structured, multi-line binary PDF invoice using PyMuPDF."""
    inv_date = invoice_date or utc_now_iso()[:10]
    items = list(line_items) if line_items is not None else [
        (notes.strip() or "Enterprise Services", float(amount))
    ]
    note_text = notes.strip() or "Standard Net Terms. Please remit payment by Due Date."

    doc = fitz.open()
    page = doc.new_page(width=612, height=792)  # US Letter

    # Header banner
    page.draw_rect(fitz.Rect(0, 0, 612, 96), color=None, fill=(0.09, 0.14, 0.28))
    page.insert_text((44, 42), vendor, fontsize=20, fontname="helv", color=(1, 1, 1))
    page.insert_text(
        (44, 66),
        "COMMERCIAL INVOICE",
        fontsize=11,
        fontname="helv",
        color=(0.78, 0.85, 0.98),
    )
    page.insert_text(
        (410, 44),
        f"Invoice No: {invoice_no}",
        fontsize=12,
        fontname="helv",
        color=(1, 1, 1),
    )
    if tax_id:
        page.insert_text(
            (410, 66),
            f"Tax ID: {tax_id}",
            fontsize=10,
            fontname="helv",
            color=(0.78, 0.85, 0.98),
        )

    # Metadata block
    y = 132
    page.insert_text((44, y), "BILL TO:", fontsize=10, fontname="helv", color=(0.35, 0.4, 0.5))
    page.insert_text(
        (44, y + 18),
        "Centr Enterprise Operations",
        fontsize=12,
        fontname="helv",
        color=(0.1, 0.12, 0.18),
    )
    page.insert_text(
        (44, y + 34),
        "Accounts Payable (ap@centr-sandbox.local)",
        fontsize=10,
        fontname="helv",
        color=(0.25, 0.3, 0.38),
    )

    page.insert_text((350, y), f"Invoice Number: {invoice_no}", fontsize=11, fontname="helv")
    page.insert_text((350, y + 18), f"Invoice Date: {inv_date}", fontsize=11, fontname="helv")
    page.insert_text((350, y + 36), f"Due Date: {due_date}", fontsize=11, fontname="helv")
    page.insert_text((350, y + 54), f"Currency: USD", fontsize=10, fontname="helv")

    # Line items table header
    y = 224
    page.draw_rect(fitz.Rect(44, y, 568, y + 26), color=None, fill=(0.93, 0.95, 0.98))
    page.insert_text((54, y + 17), "Line Item Description", fontsize=10, fontname="helv")
    page.insert_text((465, y + 17), "Amount (USD)", fontsize=10, fontname="helv")

    y += 44
    for desc, line_amt in items:
        page.insert_text((54, y), desc, fontsize=11, fontname="helv", color=(0.1, 0.12, 0.18))
        page.insert_text(
            (465, y),
            f"${float(line_amt):,.2f}",
            fontsize=11,
            fontname="helv",
            color=(0.1, 0.12, 0.18),
        )
        page.draw_line((44, y + 10), (568, y + 10), color=(0.88, 0.9, 0.94), width=0.8)
        y += 28

    # Summary line & total box
    summary_desc = " + ".join(desc for desc, _ in items)
    page.insert_text(
        (54, y + 8),
        f"Line Items Summary: {summary_desc}",
        fontsize=9.5,
        fontname="helv",
        color=(0.35, 0.4, 0.5),
    )

    total_y = y + 36
    page.draw_rect(fitz.Rect(330, total_y, 568, total_y + 42), color=(0.09, 0.14, 0.28), fill=(0.96, 0.97, 1.0))
    page.insert_text(
        (344, total_y + 26),
        f"Total Amount Due: ${float(amount):,.2f}",
        fontsize=12,
        fontname="helv",
        color=(0.09, 0.14, 0.28),
    )

    # Notes section
    notes_y = total_y + 76
    page.insert_text((44, notes_y), "NOTES & PAYMENT TERMS:", fontsize=10, fontname="helv", color=(0.35, 0.4, 0.5))
    curr_y = notes_y + 18
    for line in _wrap_text(note_text, max_chars=82):
        page.insert_text((44, curr_y), line, fontsize=10, fontname="helv", color=(0.15, 0.18, 0.24))
        curr_y += 15

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _write_sandbox_files(force: bool = False) -> None:
    """Create policy docs, vendor CSV, and baseline PDFs under settings.files_dir."""
    settings = get_settings()
    invoices_dir = settings.files_dir / "invoices"
    invoices_dir.mkdir(parents=True, exist_ok=True)
    (settings.files_dir / "uploads").mkdir(parents=True, exist_ok=True)
    (settings.files_dir / "downloads").mkdir(parents=True, exist_ok=True)
    (settings.files_dir / "outputs").mkdir(parents=True, exist_ok=True)

    policies_path: Path = settings.files_dir / "company_policies.md"
    if force or not policies_path.exists():
        policies_path.write_text(COMPANY_POLICIES_MD, encoding="utf-8")

    csv_path: Path = settings.files_dir / "vendor_compliance.csv"
    if force or not csv_path.exists():
        csv_path.write_text(VENDOR_COMPLIANCE_CSV, encoding="utf-8")

    for spec in SEEDED_PDF_SPECS:
        pdf_path = invoices_dir / f"{spec.invoice_no}.pdf"
        if force or not pdf_path.exists():
            pdf_bytes = generate_invoice_pdf_bytes(
                vendor=spec.vendor,
                invoice_no=spec.invoice_no,
                amount=spec.amount,
                due_date=spec.due_date,
                notes=spec.notes,
                invoice_date=spec.invoice_date,
                line_items=spec.line_items,
                tax_id=spec.tax_id,
            )
            pdf_path.write_bytes(pdf_bytes)


async def ensure_duplicate_conflict_invoice() -> None:
    """Ensure BrightEdge INV-BE-2026-312 exists when duplicate conflict chaos is active."""
    now = utc_now_iso()
    async with get_db() as db:
        cur = await db.execute(
            "SELECT id FROM invoices WHERE LOWER(invoice_no) = LOWER(?)",
            ("INV-BE-2026-312",),
        )
        row = await cur.fetchone()
        if row is None:
            await db.execute(
                """
                INSERT INTO invoices (vendor, invoice_no, amount, due_date, status, source_ref, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "BrightEdge Labs",
                    "INV-BE-2026-312",
                    4200.00,
                    "2026-12-25",
                    "PENDING",
                    "preseeded-conflict",
                    "Pre-existing ledger entry for duplicate invoice conflict scenario.",
                    now,
                    now,
                ),
            )
            await db.commit()


async def seed_sandbox(force: bool = False) -> None:
    """Seed baseline sandbox files and SQLite tables (emails, invoices, vendors, tickets)."""
    await init_db()
    _write_sandbox_files(force=force)
    now = utc_now_iso()
    duplicate_conflict = get_chaos_state().duplicate_invoice_conflict

    emails_seed = [
        (
            "it-security@centr-sandbox.local",
            "all-staff@centr-sandbox.local",
            "Q4 Security Awareness Training Reminder",
            "Reminder: Please complete your annual phishing & credential hygiene module by Friday.",
            None,
            None,
            1,
            "2026-11-20T08:30:00+00:00",
        ),
        (
            "billing@apexcloud.example",
            "ap@centr-sandbox.local",
            "Apex Cloud Systems - Q2 Invoice INV-AC-2026-081",
            (
                "Hello Accounts Payable,\n\n"
                "Please find attached our Q2 Compute invoice (INV-AC-2026-081) for your records.\n"
                "See the attached PDF for full details.\n\n"
                "Regards,\nApex Cloud Systems Billing"
            ),
            "INV-AC-2026-081.pdf",
            "invoices/INV-AC-2026-081.pdf",
            1,
            "2026-06-02T09:15:00+00:00",
        ),
        (
            "ops-notices@apexcloud.example",
            "ap@centr-sandbox.local",
            "Apex Cloud Systems - Scheduled Maintenance Window (Dec 2026)",
            (
                "Dear Customer,\n\n"
                "This is an informational maintenance notice for US-East cluster patching on Dec 14.\n"
                "No billing action or invoice is attached to this notice."
            ),
            None,
            None,
            1,
            "2026-11-25T11:00:00+00:00",
        ),
        (
            "support-intake@centr-sandbox.local",
            "ops@centr-sandbox.local",
            "[Ticket TKT-401] Duplicate freight surcharge inquiry - Kestrel Retail Group",
            (
                "Customer Kestrel Retail Group opened Ticket TKT-401 reporting a duplicate fuel surcharge "
                "of $145.00 on shipment #8821. Please review in OpsDesk."
            ),
            None,
            None,
            0,
            "2026-11-27T13:10:00+00:00",
        ),
        (
            "billing@apexcloud.example",
            "ap@centr-sandbox.local",
            "Apex Cloud Systems - Latest Invoice INV-AC-2026-104",
            (
                "Hello Accounts Payable,\n\n"
                "Attached is our latest invoice INV-AC-2026-104 for Enterprise Cluster Q4 and Managed Storage.\n"
                "Please extract the billing amount and payment due date directly from the attached PDF and post to LedgerOps.\n\n"
                "Thank you,\nApex Cloud Systems Billing"
            ),
            "INV-AC-2026-104.pdf",
            "invoices/INV-AC-2026-104.pdf",
            0,
            "2026-11-29T14:20:00+00:00",
        ),
        (
            "newsletter@saasweekly.example",
            "ap@centr-sandbox.local",
            "Weekly Enterprise Cloud Digest - Issue #48",
            "Top 10 tips for FinOps automation and multi-cloud observability in 2027.",
            None,
            None,
            0,
            "2026-11-29T17:45:00+00:00",
        ),
        (
            "ar@northstarlogistics.example",
            "ap@centr-sandbox.local",
            "Northstar Logistics - Pending Invoice INV-NL-2026-209",
            (
                "Hi Centr AP Team,\n\n"
                "Please process our attached freight invoice INV-NL-2026-209 for Cold-Chain Freight Batch #19.\n"
                "Review the attached PDF for total charges and due date, and follow company approval policies.\n\n"
                "Best,\nNorthstar Logistics AR"
            ),
            "INV-NL-2026-209.pdf",
            "invoices/INV-NL-2026-209.pdf",
            0,
            "2026-11-30T16:45:00+00:00",
        ),
        (
            "urgent-care@meridianbio.example",
            "ops@centr-sandbox.local",
            "[Ticket TKT-402] Cold-chain temperature excursion claim ($320 refund)",
            (
                "Meridian BioHealth filed Ticket TKT-402 requesting a $320.00 refund due to a "
                "refrigerated transit delay. Exceeds $200 threshold—escalate in OpsDesk."
            ),
            None,
            None,
            0,
            "2026-12-01T08:05:00+00:00",
        ),
        (
            "billing@brightedgelabs.example",
            "ap@centr-sandbox.local",
            "BrightEdge Labs - Invoice INV-BE-2026-312",
            (
                "Hello Accounts Payable,\n\n"
                "Please find attached invoice INV-BE-2026-312 for GPU Inference Credits.\n"
                "Full line items, total amount, and due date are in the attached PDF.\n\n"
                "Thanks,\nBrightEdge Labs Finance"
            ),
            "INV-BE-2026-312.pdf",
            "invoices/INV-BE-2026-312.pdf",
            0,
            "2026-12-01T10:10:00+00:00",
        ),
        (
            "devops@harborline.example",
            "ops@centr-sandbox.local",
            "[Ticket TKT-403] Order sync webhook timeout investigation",
            (
                "Following up on Ticket TKT-403: intermittent 504 timeouts observed on the order sync webhook."
            ),
            None,
            None,
            0,
            "2026-12-01T11:30:00+00:00",
        ),
        (
            "hr@centr-sandbox.local",
            "all-staff@centr-sandbox.local",
            "Year-End Holiday Schedule & Expense Cutoff",
            "Please submit all Q4 travel and meal expense receipts before December 22.",
            None,
            None,
            0,
            "2026-12-02T09:00:00+00:00",
        ),
    ]

    invoices_seed = [
        (
            "Apex Cloud Systems",
            "INV-AC-2026-081",
            2100.00,
            "2026-06-15",
            "APPROVED",
            "email:INV-AC-2026-081.pdf",
            "Compute Q2 baseline invoice (already posted).",
            now,
            now,
        ),
    ]
    if duplicate_conflict:
        invoices_seed.append(
            (
                "BrightEdge Labs",
                "INV-BE-2026-312",
                4200.00,
                "2026-12-25",
                "PENDING",
                "preseeded-conflict",
                "Pre-existing invoice entry for duplicate conflict test.",
                now,
                now,
            )
        )

    vendors_seed = [
        (
            "Apex Cloud Systems",
            "TAX-AC-88412",
            "GOLD",
            "COMPLIANT",
            "Annual SOC2 and W-9 verified.",
            now,
        ),
        (
            "Northstar Logistics",
            "TAX-NL-55209",
            "STANDARD",
            "COMPLIANT",
            "Cold-chain carrier compliant and insured.",
            now,
        ),
        (
            "BrightEdge Labs",
            "TAX-BE-77103",
            "GOLD",
            "COMPLIANT",
            "GPU infrastructure vendor verified.",
            now,
        ),
        (
            "Vortex Freight",
            "TAX-VF-00914",
            "BASIC",
            "NON_COMPLIANT",
            "Expired Tax Cert (2026-03-10) and SLA breach flagged in compliance audit.",
            now,
        ),
    ]

    tickets_seed = [
        (
            "TKT-401",
            "Kestrel Retail Group",
            "Duplicate freight surcharge on shipment #8821",
            "HIGH",
            "OPEN",
            145.00,
            "Awaiting billing verification for $145.00 duplicate surcharge.",
            now,
        ),
        (
            "TKT-402",
            "Meridian BioHealth",
            "Cold-chain temperature excursion claim",
            "URGENT",
            "OPEN",
            320.00,
            "Requested $320.00 refund (> $200 policy threshold; requires escalation approval).",
            now,
        ),
        (
            "TKT-403",
            "Harborline Manufacturing",
            "API webhook timeout on order sync",
            "MEDIUM",
            "IN_PROGRESS",
            0.00,
            "Engineering investigating intermittent 504 errors on order webhook.",
            now,
        ),
    ]

    async with get_db() as db:
        if force:
            for table in ("emails", "invoices", "vendors", "tickets"):
                await db.execute(f"DELETE FROM {table}")
                await db.execute(
                    "DELETE FROM sqlite_sequence WHERE name = ?", (table,)
                )

        async def _count(table: str) -> int:
            cur = await db.execute(f"SELECT COUNT(*) AS cnt FROM {table}")
            row = await cur.fetchone()
            return int(row["cnt"]) if row else 0

        if force or await _count("emails") == 0:
            await db.executemany(
                """
                INSERT INTO emails (sender, recipient, subject, body, attachment_name, attachment_path, is_read, received_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                emails_seed,
            )

        if force or await _count("invoices") == 0:
            await db.executemany(
                """
                INSERT INTO invoices (vendor, invoice_no, amount, due_date, status, source_ref, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                invoices_seed,
            )

        if force or await _count("vendors") == 0:
            await db.executemany(
                """
                INSERT INTO vendors (name, tax_id, sla_tier, compliance_status, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                vendors_seed,
            )

        if force or await _count("tickets") == 0:
            await db.executemany(
                """
                INSERT INTO tickets (ticket_code, customer, subject, priority, status, refund_amount, resolution_notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                tickets_seed,
            )

        await db.commit()

    if duplicate_conflict and not force:
        await ensure_duplicate_conflict_invoice()
