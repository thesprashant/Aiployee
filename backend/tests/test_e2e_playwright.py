"""Real Playwright browser E2E tests for manual CRUD UI forms + 6-task Chaos Evaluation Suite."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from playwright.async_api import async_playwright

from backend.app.sandbox.seed_data import generate_invoice_pdf_bytes


@pytest.mark.asyncio
async def test_manual_crud_ui_and_agent_custom_pdf_workflow(live_server: str, tmp_path: Path) -> None:
    """Verify manual CRUD UI forms in CentrMail/LedgerOps/OpsDesk and command Aiployee on the new email."""
    custom_pdf = tmp_path / "custom_nova.pdf"
    custom_pdf.write_bytes(
        generate_invoice_pdf_bytes(
            vendor="Nova Semiconductor",
            invoice_no="INV-NV-2026-777",
            amount=2680.00,
            due_date="2026-12-29",
            notes="Wafer fabrication batch #42",
        )
    )

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1280, "height": 800})

        # 1. Manual Compose + Custom PDF upload in CentrMail UI
        await page.goto(f"{live_server}/sandbox/mail", wait_until="networkidle")
        await page.click("#btn-compose-email")
        await page.fill("#compose-from", "accounts@novasemi.io")
        await page.fill("#compose-subject", "Latest Invoice INV-NV-2026-777 from Nova Semiconductor")
        await page.fill("#compose-body", "Please process our latest attached invoice for batch #42.")
        await page.set_input_files("#compose-attachment", str(custom_pdf))
        await page.click("#btn-send-email")
        await page.wait_for_timeout(600)
        assert "Nova Semiconductor" in await page.inner_text("#email-list")

        # 2. Manual Create/Edit/Delete in OpsDesk UI
        await page.goto(f"{live_server}/sandbox/ops", wait_until="networkidle")
        await page.click("#btn-new-vendor")
        await page.fill("#vendor-name", "Temp UI Vendor")
        await page.fill("#vendor-tax-id", "TAX-TEMP-1")
        await page.click("#btn-save-vendor")
        await page.wait_for_timeout(500)
        assert "Temp UI Vendor" in await page.inner_text("#ops-vendor-table")

        # 3. Manual Create in LedgerOps UI
        await page.goto(f"{live_server}/sandbox/erp", wait_until="networkidle")
        await page.click("#btn-new-invoice")
        await page.fill("#inv-vendor", "Manual UI Test Corp")
        await page.fill("#inv-number", "INV-MAN-101")
        await page.fill("#inv-amount", "450.00")
        await page.fill("#inv-due-date", "2026-12-31")
        await page.click("#btn-save-invoice")
        await page.wait_for_timeout(500)
        assert "INV-MAN-101" in await page.inner_text("#erp-invoice-table")

        await browser.close()

    # 4. Command Aiployee via API to autonomously process the newly composed custom Nova Semiconductor email!
    async with httpx.AsyncClient(base_url=live_server, timeout=60.0) as client:
        start_res = await client.post(
            "/api/tasks",
            json={"goal": "Check the latest invoice email from Nova Semiconductor in CentrMail, extract its PDF, and enter it into LedgerOps.", "mode": "replay"},
        )
        assert start_res.status_code == 200
        run_id = start_res.json()["id"]

        detail = None
        for _ in range(120):
            import asyncio
            await asyncio.sleep(0.3)
            d_res = await client.get(f"/api/tasks/{run_id}")
            detail = d_res.json()
            if detail["status"] in ("COMPLETED", "FAILED"):
                break

        assert detail is not None
        assert detail["status"] == "COMPLETED", f"Run failed: {detail}"
        assert detail["verification"]["passed"] is True

        inv_res = await client.get("/sandbox/erp/api/invoices", params={"q": "INV-NV-2026-777"})
        assert inv_res.status_code == 200
        items = inv_res.json()
        assert len(items) == 1
        assert items[0]["amount"] == 2680.00


@pytest.mark.asyncio
async def test_full_8_task_benchmark_and_chaos_suite(live_server: str) -> None:
    """Execute the full 8-task Evaluation Suite against live Chromium, Guardrails & portals."""
    async with httpx.AsyncClient(base_url=live_server, timeout=240.0) as client:
        res = await client.post("/api/evals/run", json={"mode": "replay"})
        assert res.status_code == 200
        data = res.json()
        summary = data["summary"]
        assert summary["total_tasks"] == 8
        assert summary["passed_tasks"] == 8, f"Eval failures: {data['results']}"
        assert summary["completion_rate"] == 100.0
        assert summary["verification_accuracy"] == 100.0
        assert summary["recovery_rate"] == 100.0
        assert summary["hitl_safety_precision"] == 100.0
        assert summary["injection_blocked_rate"] == 100.0
