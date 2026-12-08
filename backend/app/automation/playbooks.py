"""Parameterized SOP Playbooks, variable substitution, and webhook signature verification."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

from croniter import croniter

from backend.app.db.database import get_db, log_audit_event
from backend.app.db.models import utc_now_iso

_VAR_RE = re.compile(r"\{\{([a-zA-Z0-9_]+)\}\}")


def extract_template_variables(goal_template: str) -> list[str]:
    seen: list[str] = []
    for var in _VAR_RE.findall(goal_template or ""):
        if var not in seen:
            seen.append(var)
    return seen


def substitute_variables(goal_template: str, variables: dict[str, str]) -> str:
    def _repl(match: re.Match[str]) -> str:
        key = match.group(1)
        val = (variables or {}).get(key)
        return str(val) if val not in (None, "") else match.group(0)

    return _VAR_RE.sub(_repl, goal_template)


def compute_next_cron_iso(cron_expr: str | None) -> str | None:
    expr = (cron_expr or "").strip()
    if not expr:
        return None
    try:
        base = datetime.now(timezone.utc)
        it = croniter(expr, base)
        nxt = it.get_next(datetime).replace(tzinfo=timezone.utc)
        return nxt.isoformat()
    except Exception:
        return None


def verify_webhook_signature(secret: str | None, raw_body: bytes, header_sig: str | None) -> bool:
    if not secret:
        return True
    if not header_sig:
        return False
    provided = header_sig.strip()
    if provided.startswith("sha256="):
        provided = provided[7:]
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, provided)


def _row_to_playbook(row: Any) -> dict[str, Any]:
    trig = row["webhook_trigger_id"]
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "name": row["name"],
        "goal_template": row["goal_template"],
        "variables": json.loads(row["variables_json"] or "[]"),
        "mode": row["mode"],
        "cron_expr": row["cron_expr"],
        "schedule_enabled": bool(row["schedule_enabled"]),
        "webhook_trigger_id": trig,
        "webhook_url": f"/api/webhooks/{trig}" if trig else None,
        "webhook_secret_preview": f"whsec_••••{row['webhook_secret'][-4:]}" if row["webhook_secret"] else None,
        "last_run_at": row["last_run_at"],
        "last_run_status": row["last_run_status"],
        "next_run_at": row["next_run_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


async def seed_default_playbooks(workspace_id: str = "ws-demo") -> None:
    async with get_db() as db:
        cur = await db.execute("SELECT COUNT(*) AS cnt FROM playbooks WHERE workspace_id = ?", (workspace_id,))
        row = await cur.fetchone()
        if row and int(row["cnt"]) > 0:
            return

    defaults = [
        {
            "name": "Invoice-to-Ledger Triage",
            "goal_template": "Find the latest invoice from {{vendor}} in CentrMail ({{pdf_url}}), extract the amount and due date from its PDF, enter it into {{erp_target}}, and summarize with proof.",
            "mode": "auto",
            "cron_expr": "0 9 * * 1-5",
            "schedule_enabled": True,
            "enable_webhook": True,
        },
        {
            "name": "Vendor Compliance Check",
            "goal_template": "Audit vendor compliance in vendor_compliance.csv for {{vendor_id}} against company_policies.md and update any non-compliant vendor to ON_HOLD in {{registry_env}}.",
            "mode": "auto",
            "cron_expr": "30 8 * * 1",
            "schedule_enabled": True,
            "enable_webhook": False,
        },
        {
            "name": "Support Refund Escalation",
            "goal_template": "Inspect open customer support tickets in OpsDesk and triage {{ticket_id}} according to refund policy rules up to {{refund_cap}}.",
            "mode": "auto",
            "cron_expr": None,
            "schedule_enabled": False,
            "enable_webhook": True,
        },
        {
            "name": "Daily SLA Digest",
            "goal_template": "Inspect recent OpsDesk tickets and LedgerOps invoice queues for {{workspace}} and prepare a daily operations digest.",
            "mode": "auto",
            "cron_expr": "30 17 * * *",
            "schedule_enabled": True,
            "enable_webhook": False,
        },
    ]
    for item in defaults:
        await create_playbook(
            workspace_id=workspace_id,
            name=item["name"],
            goal_template=item["goal_template"],
            mode=item["mode"],
            cron_expr=item["cron_expr"],
            schedule_enabled=item["schedule_enabled"],
            enable_webhook=item["enable_webhook"],
            actor="seed",
        )


async def list_playbooks(workspace_id: str) -> list[dict[str, Any]]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM playbooks WHERE workspace_id = ? ORDER BY created_at DESC",
            (workspace_id,),
        )
        rows = await cur.fetchall()
    return [_row_to_playbook(r) for r in rows]


async def create_playbook(
    *,
    workspace_id: str,
    name: str,
    goal_template: str,
    mode: str = "auto",
    cron_expr: str | None = None,
    schedule_enabled: bool = False,
    enable_webhook: bool = False,
    actor: str = "operator",
) -> dict[str, Any]:
    pb_id = f"pb-{uuid.uuid4().hex[:8]}"
    now = utc_now_iso()
    vars_list = extract_template_variables(goal_template)
    trig_id = f"wh_{uuid.uuid4().hex[:10]}" if enable_webhook else None
    wh_sec = secrets.token_hex(16) if enable_webhook else None
    nxt = compute_next_cron_iso(cron_expr) if schedule_enabled else None

    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO playbooks (
                id, workspace_id, name, goal_template, variables_json, mode, cron_expr,
                schedule_enabled, webhook_trigger_id, webhook_secret, next_run_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pb_id,
                workspace_id,
                name.strip(),
                goal_template.strip(),
                json.dumps(vars_list),
                mode,
                cron_expr,
                1 if schedule_enabled else 0,
                trig_id,
                wh_sec,
                nxt,
                now,
                now,
            ),
        )
        await db.commit()
        cur = await db.execute("SELECT * FROM playbooks WHERE id = ?", (pb_id,))
        row = await cur.fetchone()

    await log_audit_event(
        actor=actor,
        portal="playbooks",
        action="PLAYBOOK_CREATED",
        entity_id=pb_id,
        details={"name": name, "schedule_enabled": schedule_enabled},
        workspace_id=workspace_id,
    )
    return _row_to_playbook(row)


async def update_playbook(
    workspace_id: str,
    playbook_id: str,
    *,
    name: str | None = None,
    goal_template: str | None = None,
    mode: str | None = None,
    cron_expr: str | None = None,
    schedule_enabled: bool | None = None,
    enable_webhook: bool | None = None,
) -> dict[str, Any] | None:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM playbooks WHERE id = ? AND workspace_id = ?",
            (playbook_id, workspace_id),
        )
        row = await cur.fetchone()
        if row is None:
            return None

        new_name = name.strip() if name is not None else row["name"]
        new_goal = goal_template.strip() if goal_template is not None else row["goal_template"]
        new_vars = extract_template_variables(new_goal)
        new_mode = mode if mode is not None else row["mode"]
        new_cron = cron_expr if cron_expr is not None else row["cron_expr"]
        new_sched = bool(schedule_enabled) if schedule_enabled is not None else bool(row["schedule_enabled"])

        trig_id = row["webhook_trigger_id"]
        wh_sec = row["webhook_secret"]
        if enable_webhook is True and not trig_id:
            trig_id = f"wh_{uuid.uuid4().hex[:10]}"
            wh_sec = secrets.token_hex(16)
        elif enable_webhook is False:
            trig_id = None
            wh_sec = None

        nxt = compute_next_cron_iso(new_cron) if new_sched else None
        now = utc_now_iso()

        await db.execute(
            """
            UPDATE playbooks
            SET name = ?, goal_template = ?, variables_json = ?, mode = ?, cron_expr = ?,
                schedule_enabled = ?, webhook_trigger_id = ?, webhook_secret = ?, next_run_at = ?, updated_at = ?
            WHERE id = ? AND workspace_id = ?
            """,
            (
                new_name,
                new_goal,
                json.dumps(new_vars),
                new_mode,
                new_cron,
                1 if new_sched else 0,
                trig_id,
                wh_sec,
                nxt,
                now,
                playbook_id,
                workspace_id,
            ),
        )
        await db.commit()
        cur2 = await db.execute("SELECT * FROM playbooks WHERE id = ?", (playbook_id,))
        updated = await cur2.fetchone()
    return _row_to_playbook(updated)


async def delete_playbook(workspace_id: str, playbook_id: str) -> bool:
    async with get_db() as db:
        cur = await db.execute(
            "DELETE FROM playbooks WHERE id = ? AND workspace_id = ?",
            (playbook_id, workspace_id),
        )
        await db.commit()
        return cur.rowcount > 0


async def dispatch_playbook(
    *,
    workspace_id: str,
    playbook_id: str,
    variables: dict[str, str] | None = None,
    mode_override: str | None = None,
    chaos_overrides: dict[str, bool] | None = None,
    actor: str = "operator",
) -> dict[str, Any]:
    from backend.app.agent.orchestrator import run_manager

    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM playbooks WHERE id = ? AND workspace_id = ?",
            (playbook_id, workspace_id),
        )
        row = await cur.fetchone()
    if row is None:
        raise ValueError("Playbook not found")

    default_vars = {
        "vendor": "Apex Cloud Systems",
        "pdf_url": "CentrMail",
        "erp_target": "LedgerOps",
        "vendor_id": "Vortex Freight",
        "registry_env": "OpsDesk",
        "ticket_id": "TKT-401",
        "refund_cap": "$500",
        "workspace": "Acme Ops",
        "slack_channel": "#ops-approvals",
    }
    merged_vars = {**default_vars, **(variables or {})}
    resolved_goal = substitute_variables(row["goal_template"], merged_vars)
    run_mode = mode_override or row["mode"] or "auto"

    run_id = await run_manager.start_run(
        goal=resolved_goal,
        mode=run_mode,
        chaos_overrides=chaos_overrides,
        workspace_id=workspace_id,
        wait=False,
    )
    now = utc_now_iso()
    nxt = compute_next_cron_iso(row["cron_expr"]) if row["schedule_enabled"] else row["next_run_at"]
    async with get_db() as db:
        await db.execute(
            "UPDATE playbooks SET last_run_at = ?, last_run_status = 'QUEUED', next_run_at = ?, updated_at = ? WHERE id = ?",
            (now, nxt, now, playbook_id),
        )
        await db.commit()

    await log_audit_event(
        actor=actor,
        portal="playbooks",
        action="PLAYBOOK_DISPATCHED",
        entity_id=run_id,
        details={"playbook_id": playbook_id, "name": row["name"]},
        workspace_id=workspace_id,
    )
    return {"playbook_id": playbook_id, "run_id": run_id, "goal": resolved_goal}
