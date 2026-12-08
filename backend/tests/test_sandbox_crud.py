"""API integration tests covering full manual CRUD across CentrMail, LedgerOps, OpsDesk & Chaos."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from backend.app.sandbox.seed_data import generate_invoice_pdf_bytes


@pytest.mark.asyncio
async def test_centrmail_full_crud_and_custom_pdf_upload(isolated_env: Any) -> None:
    transport = httpx.ASGITransport(app=isolated_env)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # List seeded emails
        r = await client.get("/sandbox/mail/api/emails")
        assert r.status_code == 200
        initial_emails = r.json()
        assert len(initial_emails) >= 5

        # Upload custom PDF invoice via multipart/form-data
        pdf_bytes = generate_invoice_pdf_bytes(
            vendor="Quantum Robotics",
            invoice_no="INV-QR-2026-555",
            amount=1890.50,
            due_date="2026-12-30",
            notes="Custom uploaded robotics hardware invoice",
        )
        files = {"attachment": ("custom_qr.pdf", pdf_bytes, "application/pdf")}
        data = {
            "sender": "billing@quantumrobotics.io",
            "recipient": "ap@centr-sandbox.local",
            "subject": "Invoice INV-QR-2026-555 from Quantum Robotics",
            "body": "Please find attached our custom PDF invoice.",
        }
        create_res = await client.post("/sandbox/mail/api/emails", data=data, files=files)
        assert create_res.status_code == 201
        created = create_res.json()
        assert created["attachment_name"].endswith(".pdf")

        # Download the custom PDF attachment
        dl_res = await client.get(created["attachment_url"])
        assert dl_res.status_code == 200
        assert dl_res.content.startswith(b"%PDF")

        # Patch read state & delete
        patch_res = await client.patch(f"/sandbox/mail/api/emails/{created['id']}", json={"is_read": True})
        assert patch_res.status_code == 200
        assert patch_res.json()["is_read"] is True

        del_res = await client.delete(f"/sandbox/mail/api/emails/{created['id']}")
        assert del_res.status_code in (200, 204)


@pytest.mark.asyncio
async def test_ledgerops_crud_and_chaos_503_and_duplicate(isolated_env: Any) -> None:
    transport = httpx.ASGITransport(app=isolated_env)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Login with sandbox creds
        login_res = await client.post("/sandbox/erp/api/login", json={"email": "admin@centr-sandbox.local", "password": "sandbox-demo"})
        assert login_res.status_code == 200

        # Create invoice
        payload = {
            "vendor": "Test Vendor Corp",
            "invoice_no": "INV-TV-901",
            "amount": 1200.00,
            "due_date": "2026-12-22",
            "status": "PENDING",
            "source_ref": "manual",
            "notes": "Initial test",
        }
        c_res = await client.post("/sandbox/erp/api/invoices", json=payload)
        assert c_res.status_code == 201
        inv_id = c_res.json()["id"]

        # Duplicate check -> 409
        dup_res = await client.post("/sandbox/erp/api/invoices", json=payload)
        assert dup_res.status_code == 409

        # Edit (PUT) & Patch status
        u_res = await client.put(f"/sandbox/erp/api/invoices/{inv_id}", json={"amount": 1250.00, "status": "APPROVED"})
        assert u_res.status_code == 200
        assert u_res.json()["amount"] == 1250.00
        assert u_res.json()["status"] == "APPROVED"

        # Enable flaky_erp_503 -> first POST fails 503, second succeeds
        await client.post("/api/chaos", json={"flaky_erp_503": True})
        payload2 = {**payload, "invoice_no": "INV-TV-902"}
        fail_res = await client.post("/sandbox/erp/api/invoices", json=payload2)
        assert fail_res.status_code == 503
        retry_res = await client.post("/sandbox/erp/api/invoices", json=payload2)
        assert retry_res.status_code == 201

        # Delete invoice
        del_res = await client.delete(f"/sandbox/erp/api/invoices/{inv_id}")
        assert del_res.status_code in (200, 204)


@pytest.mark.asyncio
async def test_opsdesk_vendors_and_tickets_crud(isolated_env: Any) -> None:
    transport = httpx.ASGITransport(app=isolated_env)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Vendor CRUD
        v_res = await client.post(
            "/sandbox/ops/api/vendors",
            json={"name": "Zenith Data", "tax_id": "TAX-ZD-11", "sla_tier": "GOLD", "compliance_status": "COMPLIANT"},
        )
        assert v_res.status_code == 201
        vid = v_res.json()["id"]

        vp_res = await client.patch(f"/sandbox/ops/api/vendors/{vid}", json={"compliance_status": "ON_HOLD"})
        assert vp_res.status_code == 200
        assert vp_res.json()["compliance_status"] == "ON_HOLD"

        vd_res = await client.delete(f"/sandbox/ops/api/vendors/{vid}")
        assert vd_res.status_code in (200, 204)

        # Ticket CRUD
        t_res = await client.post(
            "/sandbox/ops/api/tickets",
            json={"ticket_code": "TKT-999", "customer": "Acme Buyer", "subject": "Billing discrepancy", "priority": "HIGH", "status": "OPEN", "refund_amount": 150.0},
        )
        assert t_res.status_code == 201
        tid = t_res.json()["id"]

        tp_res = await client.patch(f"/sandbox/ops/api/tickets/{tid}", json={"status": "RESOLVED", "resolution_notes": "Credited"})
        assert tp_res.status_code == 200
        assert tp_res.json()["status"] == "RESOLVED"

        td_res = await client.delete(f"/sandbox/ops/api/tickets/{tid}")
        assert td_res.status_code in (200, 204)
