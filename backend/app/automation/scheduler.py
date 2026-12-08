"""In-process durable Cron & Email Auto-Pilot background scheduler inside FastAPI lifespan."""

from __future__ import annotations

import asyncio
import contextlib
import re
from datetime import datetime, timezone
from typing import Any

from backend.app.automation.playbooks import compute_next_cron_iso, dispatch_playbook
from backend.app.config import get_settings
from backend.app.db.database import get_db, log_audit_event
from backend.app.db.models import utc_now_iso


class AutomationScheduler:
    """Periodically triggers due Cron playbooks and watches unread CentrMail messages for Auto-Pilot."""

    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._autopilot_seen_emails: set[int] = set()

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event = asyncio.Event()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None

    async def _loop(self) -> None:
        settings = get_settings()
        interval = max(2.0, float(settings.scheduler_interval_seconds))
        while not self._stop_event.is_set():
            try:
                await self.tick_once()
            except Exception:
                pass
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue

    async def tick_once(self) -> int:
        """Evaluate due scheduled playbooks and CentrMail Auto-Pilot triggers once."""
        triggered = 0
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()

        async with get_db() as db:
            cur = await db.execute(
                "SELECT id, workspace_id, cron_expr, next_run_at FROM playbooks WHERE schedule_enabled = 1 AND cron_expr IS NOT NULL"
            )
            due_rows = await cur.fetchall()

        for row in due_rows:
            nxt_raw = row["next_run_at"]
            if not nxt_raw:
                nxt = compute_next_cron_iso(row["cron_expr"])
                if nxt:
                    async with get_db() as db:
                        await db.execute("UPDATE playbooks SET next_run_at = ? WHERE id = ?", (nxt, row["id"]))
                        await db.commit()
                continue
            try:
                due_dt = datetime.fromisoformat(nxt_raw)
                if due_dt <= now_dt:
                    await dispatch_playbook(
                        workspace_id=row["workspace_id"],
                        playbook_id=row["id"],
                        actor="cron-scheduler",
                    )
                    triggered += 1
            except Exception:
                continue

        # Check CentrMail Auto-Pilot watcher
        async with get_db() as db:
            ws_cur = await db.execute(
                "SELECT workspace_id, autopilot_filter FROM workspace_settings WHERE autopilot_enabled = 1"
            )
            ap_rows = await ws_cur.fetchall()
            if ap_rows:
                mail_cur = await db.execute(
                    "SELECT id, sender, subject FROM emails WHERE is_read = 0 ORDER BY id DESC LIMIT 10"
                )
                unread = await mail_cur.fetchall()
            else:
                unread = []

        for ws_row in ap_rows:
            pattern_raw = ws_row["autopilot_filter"] or "Invoice|Urgent"
            try:
                pat = re.compile(pattern_raw, re.IGNORECASE)
            except re.error:
                pat = re.compile(r"Invoice|Urgent", re.IGNORECASE)

            for mail in unread:
                mid = int(mail["id"])
                if mid in self._autopilot_seen_emails:
                    continue
                if pat.search(mail["subject"]):
                    self._autopilot_seen_emails.add(mid)
                    from backend.app.agent.orchestrator import run_manager

                    run_id = await run_manager.start_run(
                        goal=f"Auto-Pilot: Inspect unread email '{mail['subject']}' from {mail['sender']} in CentrMail, extract its PDF, and process cleanly.",
                        mode="auto",
                        workspace_id=ws_row["workspace_id"],
                        wait=False,
                    )
                    await log_audit_event(
                        actor="autopilot",
                        portal="centrmail",
                        action="AUTOPILOT_TRIGGERED",
                        entity_id=run_id,
                        details={"email_id": mid, "subject": mail["subject"], "at": now_iso},
                        workspace_id=ws_row["workspace_id"],
                    )
                    triggered += 1

        return triggered


automation_scheduler = AutomationScheduler()
