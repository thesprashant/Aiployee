"""Platform API routes for Auth, Workspaces, Overview Metrics, Playbooks, Vault, KB, and Audit Logs."""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response

from backend.app.agent.guardrails import validate_external_url
from backend.app.agent.orchestrator import build_default_registry
from backend.app.agent.policy import HITLPolicyGate
from backend.app.automation.playbooks import (
    create_playbook,
    delete_playbook,
    dispatch_playbook,
    list_playbooks,
    update_playbook,
    verify_webhook_signature,
)
from backend.app.config import get_settings
from backend.app.db.database import get_db, log_audit_event
from backend.app.db.models import (
    IntegrationCreateRequest,
    IntegrationUpdateRequest,
    KnowledgeSearchRequest,
    LoginRequest,
    PlaybookCreateRequest,
    PlaybookRunRequest,
    PlaybookUpdateRequest,
    RegisterRequest,
    WorkspaceCreateRequest,
    WorkspaceSettingsUpdate,
    utc_now_iso,
)
from backend.app.knowledge.kb_service import (
    delete_knowledge_document,
    get_document_chunks,
    ingest_knowledge_document,
    list_knowledge_documents,
    rrf_search,
)
from backend.app.security.auth import (
    DEMO_WORKSPACE_ID,
    WorkspaceContext,
    authenticate_user,
    get_workspace_context,
    issue_demo_session,
    register_user_and_workspace,
)
from backend.app.security.vault import mask_secret, vault
from backend.app.tools.integration_tool import test_integration_connection
from backend.app.tools.mcp_tool import mount_external_mcp_tools

platform_router = APIRouter(prefix="/api", tags=["platform"])


# ---------------------------------------------------------------------------
# Auth & Workspaces
# ---------------------------------------------------------------------------
@platform_router.post("/auth/register")
async def auth_register(payload: RegisterRequest) -> dict[str, Any]:
    return await register_user_and_workspace(
        email=payload.email,
        password=payload.password,
        name=payload.name,
        workspace_name=payload.workspace_name,
    )


@platform_router.post("/auth/login")
async def auth_login(payload: LoginRequest) -> dict[str, Any]:
    return await authenticate_user(email=payload.email, password=payload.password)


@platform_router.post("/auth/demo")
async def auth_demo() -> dict[str, Any]:
    return await issue_demo_session()


@platform_router.get("/auth/me")
async def auth_me(ctx: WorkspaceContext = Depends(get_workspace_context)) -> dict[str, Any]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT id, name, slug FROM workspaces WHERE owner_user_id = ? OR id = ? ORDER BY created_at ASC",
            (ctx.user_id, DEMO_WORKSPACE_ID),
        )
        ws_rows = await cur.fetchall()
    return {
        "user": {"id": ctx.user_id, "email": ctx.email, "name": ctx.name, "is_demo": ctx.is_demo},
        "workspace": {"id": ctx.workspace_id, "name": ctx.workspace_name},
        "workspaces": [dict(w) for w in ws_rows],
    }


@platform_router.get("/workspaces")
async def list_workspaces(ctx: WorkspaceContext = Depends(get_workspace_context)) -> list[dict[str, Any]]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT id, name, slug, created_at FROM workspaces WHERE owner_user_id = ? OR id = ? ORDER BY created_at ASC",
            (ctx.user_id, DEMO_WORKSPACE_ID),
        )
        return [dict(r) for r in await cur.fetchall()]


@platform_router.post("/workspaces")
async def create_workspace(
    payload: WorkspaceCreateRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    ws_id = f"ws-{uuid.uuid4().hex[:10]}"
    slug_base = "".join(c if c.isalnum() else "-" for c in payload.name.lower()).strip("-") or "ws"
    slug = f"{slug_base[:30]}-{uuid.uuid4().hex[:4]}"
    now = utc_now_iso()
    settings = get_settings()
    async with get_db() as db:
        await db.execute(
            "INSERT INTO workspaces (id, name, slug, owner_user_id, created_at) VALUES (?, ?, ?, ?, ?)",
            (ws_id, payload.name.strip(), slug, ctx.user_id, now),
        )
        await db.execute(
            """
            INSERT INTO workspace_settings (
                workspace_id, allow_public_web, hitl_auto_approve_cap_usd,
                max_run_tokens, daily_token_budget, autopilot_enabled, autopilot_filter, updated_at
            ) VALUES (?, ?, ?, ?, ?, 0, 'Invoice|Urgent', ?)
            """,
            (
                ws_id,
                1 if settings.allow_public_web else 0,
                settings.hitl_auto_approve_cap_usd,
                settings.max_run_tokens,
                settings.daily_token_budget,
                now,
            ),
        )
        await db.commit()
    return {"id": ws_id, "name": payload.name.strip(), "slug": slug, "created_at": now}


@platform_router.get("/workspace/settings")
async def get_ws_settings(ctx: WorkspaceContext = Depends(get_workspace_context)) -> dict[str, Any]:
    settings = get_settings()
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM workspace_settings WHERE workspace_id = ?", (ctx.workspace_id,))
        row = await cur.fetchone()
    if row is None:
        return {
            "workspace_id": ctx.workspace_id,
            "allow_public_web": settings.allow_public_web,
            "hitl_auto_approve_cap_usd": settings.hitl_auto_approve_cap_usd,
            "max_run_tokens": settings.max_run_tokens,
            "daily_token_budget": settings.daily_token_budget,
            "autopilot_enabled": False,
            "autopilot_filter": "Invoice|Urgent",
        }
    return {
        "workspace_id": row["workspace_id"],
        "allow_public_web": bool(row["allow_public_web"]),
        "hitl_auto_approve_cap_usd": float(row["hitl_auto_approve_cap_usd"]),
        "max_run_tokens": int(row["max_run_tokens"]),
        "daily_token_budget": int(row["daily_token_budget"]),
        "autopilot_enabled": bool(row["autopilot_enabled"]),
        "autopilot_filter": row["autopilot_filter"],
        "updated_at": row["updated_at"],
    }


@platform_router.put("/workspace/settings")
async def update_ws_settings(
    payload: WorkspaceSettingsUpdate,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    curr = await get_ws_settings(ctx)
    now = utc_now_iso()
    allow_web = payload.allow_public_web if payload.allow_public_web is not None else curr["allow_public_web"]
    cap = payload.hitl_auto_approve_cap_usd if payload.hitl_auto_approve_cap_usd is not None else curr["hitl_auto_approve_cap_usd"]
    max_tok = payload.max_run_tokens if payload.max_run_tokens is not None else curr["max_run_tokens"]
    daily_tok = payload.daily_token_budget if payload.daily_token_budget is not None else curr["daily_token_budget"]
    autopilot = payload.autopilot_enabled if payload.autopilot_enabled is not None else curr["autopilot_enabled"]
    ap_filter = payload.autopilot_filter if payload.autopilot_filter is not None else curr["autopilot_filter"]

    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO workspace_settings (
                workspace_id, allow_public_web, hitl_auto_approve_cap_usd,
                max_run_tokens, daily_token_budget, autopilot_enabled, autopilot_filter, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(workspace_id) DO UPDATE SET
                allow_public_web = excluded.allow_public_web,
                hitl_auto_approve_cap_usd = excluded.hitl_auto_approve_cap_usd,
                max_run_tokens = excluded.max_run_tokens,
                daily_token_budget = excluded.daily_token_budget,
                autopilot_enabled = excluded.autopilot_enabled,
                autopilot_filter = excluded.autopilot_filter,
                updated_at = excluded.updated_at
            """,
            (ctx.workspace_id, 1 if allow_web else 0, cap, max_tok, daily_tok, 1 if autopilot else 0, ap_filter, now),
        )
        await db.commit()

    await log_audit_event(
        actor=ctx.email,
        portal="settings",
        action="WORKSPACE_SETTINGS_UPDATED",
        entity_id=ctx.workspace_id,
        details={"hitl_cap": cap, "daily_token_budget": daily_tok, "autopilot_enabled": autopilot},
        workspace_id=ctx.workspace_id,
    )
    return await get_ws_settings(ctx)


# ---------------------------------------------------------------------------
# Overview Metrics
# ---------------------------------------------------------------------------
@platform_router.get("/metrics/summary")
async def get_metrics_summary(ctx: WorkspaceContext = Depends(get_workspace_context)) -> dict[str, Any]:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    async with get_db() as db:
        c1 = await db.execute(
            "SELECT COUNT(*) AS cnt FROM runs WHERE workspace_id = ? AND status = 'COMPLETED'",
            (ctx.workspace_id,),
        )
        runs_completed = int((await c1.fetchone())["cnt"])

        c_ver = await db.execute(
            """
            SELECT COUNT(*) AS total, SUM(CASE WHEN v.passed = 1 THEN 1 ELSE 0 END) AS ok
            FROM verification_results v
            JOIN runs r ON r.id = v.run_id
            WHERE r.workspace_id = ?
            """,
            (ctx.workspace_id,),
        )
        vr = await c_ver.fetchone()
        v_total = int(vr["total"] or 0)
        v_ok = int(vr["ok"] or 0)
        verified_pct = round((v_ok / v_total) * 100.0, 1) if v_total > 0 else 100.0

        u_cur = await db.execute(
            "SELECT tokens_used, cost_usd FROM workspace_usage WHERE workspace_id = ? AND usage_date = ?",
            (ctx.workspace_id, today),
        )
        u_row = await u_cur.fetchone()

        s_cur = await db.execute(
            "SELECT daily_token_budget FROM workspace_settings WHERE workspace_id = ?",
            (ctx.workspace_id,),
        )
        s_row = await s_cur.fetchone()

        p_cur = await db.execute(
            """
            SELECT a.id AS approval_id, a.run_id, a.title, a.reason, a.risk_level, a.created_at, r.goal
            FROM approvals a
            JOIN runs r ON r.id = a.run_id
            WHERE r.workspace_id = ? AND a.status = 'PENDING' AND r.status = 'AWAITING_APPROVAL'
            ORDER BY a.created_at DESC LIMIT 5
            """,
            (ctx.workspace_id,),
        )
        pending = [dict(r) for r in await p_cur.fetchall()]

        sc_cur = await db.execute(
            "SELECT COUNT(*) AS cnt FROM playbooks WHERE workspace_id = ? AND schedule_enabled = 1",
            (ctx.workspace_id,),
        )
        sched_cnt = int((await sc_cur.fetchone())["cnt"])

    return {
        "runs_completed": runs_completed,
        "verified_accuracy_pct": verified_pct,
        "daily_tokens_used": int(u_row["tokens_used"]) if u_row else 0,
        "daily_token_budget": int(s_row["daily_token_budget"]) if s_row else 500000,
        "daily_cost_usd": round(float(u_row["cost_usd"]) if u_row else 0.0, 4),
        "active_schedules": sched_cnt,
        "pending_approvals": pending,
    }


# ---------------------------------------------------------------------------
# Playbooks, Cron Schedules & Signed Webhooks
# ---------------------------------------------------------------------------
@platform_router.get("/playbooks")
async def api_list_playbooks(ctx: WorkspaceContext = Depends(get_workspace_context)) -> list[dict[str, Any]]:
    return await list_playbooks(ctx.workspace_id)


@platform_router.post("/playbooks", status_code=201)
async def api_create_playbook(
    payload: PlaybookCreateRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    return await create_playbook(
        workspace_id=ctx.workspace_id,
        name=payload.name,
        goal_template=payload.goal_template,
        mode=payload.mode,
        cron_expr=payload.cron_expr,
        schedule_enabled=payload.schedule_enabled,
        enable_webhook=payload.enable_webhook,
        actor=ctx.email,
    )


@platform_router.put("/playbooks/{playbook_id}")
async def api_update_playbook(
    playbook_id: str,
    payload: PlaybookUpdateRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    updated = await update_playbook(
        ctx.workspace_id,
        playbook_id,
        name=payload.name,
        goal_template=payload.goal_template,
        mode=payload.mode,
        cron_expr=payload.cron_expr,
        schedule_enabled=payload.schedule_enabled,
        enable_webhook=payload.enable_webhook,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Playbook not found")
    return updated


@platform_router.delete("/playbooks/{playbook_id}")
async def api_delete_playbook(
    playbook_id: str,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    ok = await delete_playbook(ctx.workspace_id, playbook_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Playbook not found")
    return {"ok": True}


@platform_router.post("/playbooks/{playbook_id}/run")
async def api_run_playbook(
    playbook_id: str,
    payload: PlaybookRunRequest | None = None,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    body = payload or PlaybookRunRequest()
    try:
        return await dispatch_playbook(
            workspace_id=ctx.workspace_id,
            playbook_id=playbook_id,
            variables=body.variables,
            mode_override=body.mode,
            chaos_overrides=body.chaos_overrides,
            actor=ctx.email,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@platform_router.post("/playbooks/from-run/{run_id}", status_code=201)
async def api_save_run_as_playbook(
    run_id: str,
    body: dict[str, Any] | None = None,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    async with get_db() as db:
        cur = await db.execute("SELECT goal, provider_mode FROM runs WHERE id = ? AND workspace_id = ?", (run_id, ctx.workspace_id))
        row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Run not found")
    pb_name = str((body or {}).get("name") or f"Saved Run {run_id[:6]}")
    return await create_playbook(
        workspace_id=ctx.workspace_id,
        name=pb_name,
        goal_template=row["goal"],
        mode=row["provider_mode"] if row["provider_mode"] in ("auto", "replay", "llm") else "auto",
        actor=ctx.email,
    )


@platform_router.post("/webhooks/{trigger_id}")
async def inbound_webhook_trigger(trigger_id: str, request: Request) -> dict[str, Any]:
    raw_body = await request.body()
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM playbooks WHERE webhook_trigger_id = ?", (trigger_id,))
        row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Webhook trigger not found")

    sig_hdr = request.headers.get("X-Aiployee-Signature")
    if row["webhook_secret"] and sig_hdr is not None:
        if not verify_webhook_signature(row["webhook_secret"], raw_body, sig_hdr):
            raise HTTPException(status_code=401, detail="Invalid webhook HMAC signature")

    variables: dict[str, str] = {}
    if raw_body:
        try:
            parsed = json.loads(raw_body.decode("utf-8"))
            if isinstance(parsed, dict):
                variables = {str(k): str(v) for k, v in parsed.items() if v is not None}
        except Exception:
            pass

    return await dispatch_playbook(
        workspace_id=row["workspace_id"],
        playbook_id=row["id"],
        variables=variables,
        actor=f"webhook:{trigger_id}",
    )


# ---------------------------------------------------------------------------
# Encrypted Vault Integrations & MCP Hub
# ---------------------------------------------------------------------------
def _row_to_integration(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "kind": row["kind"],
        "name": row["name"],
        "config": json.loads(row["config_json"] or "{}"),
        "masked_preview": row["masked_preview"] or "•••• none",
        "status": row["status"],
        "last_tested_at": row["last_tested_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@platform_router.get("/integrations")
async def api_list_integrations(ctx: WorkspaceContext = Depends(get_workspace_context)) -> list[dict[str, Any]]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM integrations WHERE workspace_id = ? ORDER BY updated_at DESC",
            (ctx.workspace_id,),
        )
        rows = await cur.fetchall()
    return [_row_to_integration(r) for r in rows]


@platform_router.post("/integrations", status_code=201)
async def api_create_integration(
    payload: IntegrationCreateRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    for url_key in ("webhook_url", "server_url"):
        val = str(payload.config.get(url_key, "")).strip()
        if val:
            try:
                validate_external_url(val, allow_public_web=True)
            except PermissionError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    int_id = f"int-{uuid.uuid4().hex[:8]}"
    now = utc_now_iso()
    enc = vault.encrypt_secret(payload.secret) if payload.secret else ""
    masked = mask_secret(payload.secret)

    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO integrations (
                id, workspace_id, kind, name, config_json, encrypted_secret, masked_preview,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'CONNECTED', ?, ?)
            """,
            (
                int_id,
                ctx.workspace_id,
                payload.kind,
                payload.name.strip(),
                json.dumps(payload.config),
                enc,
                masked,
                now,
                now,
            ),
        )
        await db.commit()
        cur = await db.execute("SELECT * FROM integrations WHERE id = ?", (int_id,))
        row = await cur.fetchone()

    await log_audit_event(
        actor=ctx.email,
        portal="vault",
        action="VAULT_INTEGRATION_CREATED",
        entity_id=int_id,
        details={"kind": payload.kind, "name": payload.name},
        workspace_id=ctx.workspace_id,
    )
    return _row_to_integration(row)


@platform_router.put("/integrations/{integration_id}")
async def api_update_integration(
    integration_id: str,
    payload: IntegrationUpdateRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM integrations WHERE id = ? AND workspace_id = ?",
            (integration_id, ctx.workspace_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Integration not found")

        new_name = payload.name.strip() if payload.name is not None else row["name"]
        new_cfg = payload.config if payload.config is not None else json.loads(row["config_json"] or "{}")
        for url_key in ("webhook_url", "server_url"):
            val = str(new_cfg.get(url_key, "")).strip()
            if val:
                try:
                    validate_external_url(val, allow_public_web=True)
                except PermissionError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc

        new_enc = vault.encrypt_secret(payload.secret) if payload.secret else row["encrypted_secret"]
        new_mask = mask_secret(payload.secret) if payload.secret else row["masked_preview"]
        new_status = payload.status if payload.status is not None else row["status"]
        now = utc_now_iso()

        await db.execute(
            """
            UPDATE integrations
            SET name = ?, config_json = ?, encrypted_secret = ?, masked_preview = ?, status = ?, updated_at = ?
            WHERE id = ? AND workspace_id = ?
            """,
            (new_name, json.dumps(new_cfg), new_enc, new_mask, new_status, now, integration_id, ctx.workspace_id),
        )
        await db.commit()
        cur2 = await db.execute("SELECT * FROM integrations WHERE id = ?", (integration_id,))
        updated = await cur2.fetchone()
    return _row_to_integration(updated)


@platform_router.delete("/integrations/{integration_id}")
async def api_delete_integration(
    integration_id: str,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    async with get_db() as db:
        cur = await db.execute(
            "DELETE FROM integrations WHERE id = ? AND workspace_id = ?",
            (integration_id, ctx.workspace_id),
        )
        await db.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Integration not found")
    return {"ok": True}


@platform_router.post("/integrations/{integration_id}/test")
async def api_test_integration(
    integration_id: str,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    return await test_integration_connection(ctx.workspace_id, integration_id)


@platform_router.get("/mcp/tools")
async def api_list_mcp_tools(ctx: WorkspaceContext = Depends(get_workspace_context)) -> dict[str, Any]:
    reg = build_default_registry(ctx.workspace_id)
    remote = await mount_external_mcp_tools(reg, ctx.workspace_id)
    gate = HITLPolicyGate()
    tools = []
    for spec in reg.list_specs():
        v = gate.evaluate(spec["name"], {}, {})
        tools.append(
            {
                "name": spec["name"],
                "description": spec["description"],
                "safety_tier": "TIER_BLOCK" if v.blocked else ("TIER_CONFIRM" if v.requires_approval else "TIER_AUTO"),
            }
        )
    return {"endpoint": "/mcp", "remote_discovered": remote, "tools": tools}


# ---------------------------------------------------------------------------
# Multi-Format Knowledge Base & Hybrid RRF Search
# ---------------------------------------------------------------------------
@platform_router.get("/knowledge")
async def api_list_knowledge(ctx: WorkspaceContext = Depends(get_workspace_context)) -> list[dict[str, Any]]:
    return await list_knowledge_documents(ctx.workspace_id)


@platform_router.post("/knowledge/upload", status_code=201)
async def api_upload_knowledge(
    file: UploadFile = File(...),
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    return await ingest_knowledge_document(
        workspace_id=ctx.workspace_id,
        filename=file.filename or "document.txt",
        content=content,
        actor=ctx.email,
    )


@platform_router.get("/knowledge/{doc_id}/chunks")
async def api_knowledge_chunks(
    doc_id: str,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> list[dict[str, Any]]:
    return await get_document_chunks(ctx.workspace_id, doc_id)


@platform_router.delete("/knowledge/{doc_id}")
async def api_delete_knowledge(
    doc_id: str,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    ok = await delete_knowledge_document(ctx.workspace_id, doc_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"ok": True}


@platform_router.post("/knowledge/search")
async def api_search_knowledge(
    payload: KnowledgeSearchRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    hits = await rrf_search(ctx.workspace_id, payload.query, top_k=payload.top_k)
    return {"query": payload.query, "mode": "Hybrid FTS5 + BM25 RRF", "hits": hits}


# ---------------------------------------------------------------------------
# Audit Trail & CSV/JSON Export
# ---------------------------------------------------------------------------
@platform_router.get("/audit")
async def api_list_audit_logs(
    q: str = "",
    limit: int = 100,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> list[dict[str, Any]]:
    async with get_db() as db:
        if q.strip():
            like = f"%{q.strip()}%"
            cur = await db.execute(
                """
                SELECT * FROM audit_logs
                WHERE workspace_id = ? AND (actor LIKE ? OR portal LIKE ? OR action LIKE ? OR entity_id LIKE ? OR details_json LIKE ?)
                ORDER BY id DESC LIMIT ?
                """,
                (ctx.workspace_id, like, like, like, like, like, min(limit, 500)),
            )
        else:
            cur = await db.execute(
                "SELECT * FROM audit_logs WHERE workspace_id = ? ORDER BY id DESC LIMIT ?",
                (ctx.workspace_id, min(limit, 500)),
            )
        rows = await cur.fetchall()
    return [
        {
            "id": r["id"],
            "workspace_id": r["workspace_id"],
            "actor": r["actor"],
            "portal": r["portal"],
            "action": r["action"],
            "entity_id": r["entity_id"],
            "details": json.loads(r["details_json"] or "{}"),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


@platform_router.get("/audit/export")
async def api_export_audit_logs(
    format: str = "csv",
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> Response:
    logs = await api_list_audit_logs(limit=500, ctx=ctx)
    if format.lower() == "json":
        return Response(
            content=json.dumps(logs, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="aiployee_audit_logs.json"'},
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "created_at", "workspace_id", "actor", "portal", "action", "entity_id", "details_json"])
    for row in logs:
        writer.writerow([
            row["id"],
            row["created_at"],
            row["workspace_id"],
            row["actor"],
            row["portal"],
            row["action"],
            row["entity_id"] or "",
            json.dumps(row["details"]),
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="aiployee_audit_logs.csv"'},
    )
