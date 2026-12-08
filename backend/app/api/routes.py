"""Control Plane REST API routes for tasks, approvals, chaos, sandbox reset, and evals."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from backend.app.agent.memory import get_episodic_lessons, get_working_memory
from backend.app.agent.orchestrator import run_manager
from backend.app.api.eval_runner import EVAL_TASKS, run_evaluation_suite
from backend.app.config import get_settings
from backend.app.db.database import get_db
from backend.app.db.models import (
    ApprovalDecisionRequest,
    ApprovalOut,
    ChaosConfig,
    RunDetailOut,
    RunStepOut,
    RunSummaryOut,
    TaskCreateRequest,
    VerificationCheck,
    VerificationReport,
)
from backend.app.sandbox import get_chaos_state, seed_sandbox, set_chaos_state
from backend.app.security.auth import WorkspaceContext, get_workspace_context

api_router = APIRouter(prefix="/api", tags=["control-plane"])


def _row_to_summary(row: Any) -> RunSummaryOut:
    keys = row.keys()
    return RunSummaryOut(
        id=row["id"],
        workspace_id=row["workspace_id"] if "workspace_id" in keys and row["workspace_id"] else "ws-demo",
        goal=row["goal"],
        status=row["status"],
        provider_mode=row["provider_mode"],
        model_name=row["model_name"],
        plan=json.loads(row["plan_json"] or "[]"),
        final_summary=row["final_summary"],
        error_message=row["error_message"],
        step_count=int(row["step_count"] or 0),
        retries_count=int(row["retries_count"] or 0),
        recoveries_count=int(row["recoveries_count"] or 0),
        total_tokens=int(row["total_tokens"] or 0),
        cost_usd=float(row["cost_usd"] or 0.0) if "cost_usd" in keys else 0.0,
        duration_ms=int(row["duration_ms"] or 0),
        chaos_flags=json.loads(row["chaos_flags_json"] or "{}"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@api_router.get("/health")
async def health_check() -> dict[str, Any]:
    settings = get_settings()
    return {
        "status": "ok",
        "app_name": settings.app_name,
        "provider_mode": settings.effective_provider_mode,
        "model": settings.llm_model if settings.effective_api_key else "live-replay-engine",
        "gemini_configured": bool(settings.gemini_api_key.strip()),
        "sandbox_ready": True,
        "vault_active": True,
        "allow_public_web": settings.allow_public_web,
        "active_chaos": get_chaos_state().model_dump(),
    }


@api_router.get("/presets")
async def get_presets() -> list[dict[str, Any]]:
    return [
        {
            "id": t["task_id"],
            "name": t["name"],
            "title": t["name"],
            "description": t["name"],
            "category": t["category"],
            "goal": t["goal"],
            "chaos_flags": t["chaos_flags"],
            "default_chaos": t["chaos_flags"],
            "hitl_expected": bool(t["auto_hitl"]),
            "badge": (
                "SECURITY"
                if t["task_id"] == "T7"
                else ("HITL" if t["auto_hitl"] else ("CHAOS" if any(t["chaos_flags"].values()) else "AUTO"))
            ),
        }
        for t in EVAL_TASKS
    ]


@api_router.post("/tasks", response_model=RunSummaryOut)
async def create_task(
    payload: TaskCreateRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> RunSummaryOut:
    try:
        run_id = await run_manager.start_run(
            goal=payload.goal,
            mode=payload.mode,
            chaos_overrides=payload.chaos_overrides,
            workspace_id=ctx.workspace_id,
            wait=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM runs WHERE id = ?", (run_id,))
        row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=500, detail="Failed to load created run")
    return _row_to_summary(row)


@api_router.get("/tasks", response_model=list[RunSummaryOut])
async def list_tasks(
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> list[RunSummaryOut]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM runs WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 40",
            (ctx.workspace_id,),
        )
        rows = await cur.fetchall()
    return [_row_to_summary(r) for r in rows]


@api_router.get("/tasks/{run_id}", response_model=RunDetailOut)
async def get_task(
    run_id: str,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> RunDetailOut:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM runs WHERE id = ? AND workspace_id = ?",
            (run_id, ctx.workspace_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Run not found")

        step_cur = await db.execute(
            "SELECT * FROM run_steps WHERE run_id = ? ORDER BY step_index ASC", (run_id,)
        )
        step_rows = await step_cur.fetchall()

        app_cur = await db.execute(
            "SELECT * FROM approvals WHERE run_id = ? ORDER BY created_at DESC", (run_id,)
        )
        app_rows = await app_cur.fetchall()

        ver_cur = await db.execute(
            "SELECT * FROM verification_results WHERE run_id = ?", (run_id,)
        )
        ver_row = await ver_cur.fetchone()

    mem = await get_working_memory(run_id)
    lessons = await get_episodic_lessons(limit=5, workspace_id=ctx.workspace_id)
    summary = _row_to_summary(row)
    steps = [
        RunStepOut(
            id=s["id"],
            run_id=s["run_id"],
            step_index=s["step_index"],
            state=s["state"],
            thought=s["thought"],
            tool_name=s["tool_name"],
            tool_args=json.loads(s["tool_args_json"] or "{}"),
            observation_text=s["observation_text"],
            success=bool(s["success"]),
            is_retry=bool(s["is_retry"]),
            is_fallback=bool(s["is_fallback"]),
            screenshot_url=(
                f"/api/artifacts/screenshots/{Path(s['screenshot_path']).name}"
                if s["screenshot_path"]
                else None
            ),
            current_url=s["current_url"],
            latency_ms=int(s["latency_ms"] or 0),
            tokens_used=int(s["tokens_used"] or 0),
            created_at=s["created_at"],
        )
        for s in step_rows
    ]
    approvals = [
        ApprovalOut(
            id=a["id"],
            run_id=a["run_id"],
            title=a["title"],
            reason=a["reason"],
            risk_level=a["risk_level"],
            proposed_action=json.loads(a["proposed_action_json"] or "{}"),
            status=a["status"],
            user_note=a["user_note"],
            created_at=a["created_at"],
            resolved_at=a["resolved_at"],
        )
        for a in app_rows
    ]
    verification = None
    if ver_row is not None:
        verification = VerificationReport(
            run_id=ver_row["run_id"],
            passed=bool(ver_row["passed"]),
            checks=[VerificationCheck(**c) for c in json.loads(ver_row["checks_json"] or "[]")],
            evidence=json.loads(ver_row["evidence_json"] or "[]"),
            verified_at=ver_row["verified_at"],
        )

    return RunDetailOut(
        **summary.model_dump(),
        steps=steps,
        working_memory=mem,
        approvals=approvals,
        verification=verification,
        episodic_lessons=lessons,
    )


@api_router.post("/tasks/{run_id}/approve")
async def approve_task_step(
    run_id: str,
    payload: ApprovalDecisionRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT id FROM runs WHERE id = ? AND workspace_id = ?",
            (run_id, ctx.workspace_id),
        )
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="Run not found")

    ok = await run_manager.resolve_approval(
        run_id=run_id,
        approval_id=payload.approval_id,
        decision=payload.decision,
        note=payload.note,
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Approval request not found")
    return {"ok": True, "status": payload.decision}


@api_router.post("/tasks/{run_id}/cancel")
async def cancel_task(
    run_id: str,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT id FROM runs WHERE id = ? AND workspace_id = ?",
            (run_id, ctx.workspace_id),
        )
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="Run not found")
    await run_manager.cancel_run(run_id)
    return {"ok": True, "status": "CANCELLED"}


@api_router.get("/chaos", response_model=ChaosConfig)
async def read_chaos() -> ChaosConfig:
    return get_chaos_state()


@api_router.post("/chaos", response_model=ChaosConfig)
async def update_chaos(cfg: dict[str, bool]) -> ChaosConfig:
    return set_chaos_state(cfg)


@api_router.post("/sandbox/reset")
async def reset_sandbox() -> dict[str, Any]:
    set_chaos_state(ChaosConfig())
    await seed_sandbox(force=True)
    return {"ok": True, "message": "Sandbox database and sample PDFs restored cleanly."}


@api_router.get("/artifacts/screenshots/{filename}")
async def serve_screenshot(filename: str) -> FileResponse:
    settings = get_settings()
    target = (settings.screenshots_dir / filename).resolve()
    if settings.screenshots_dir.resolve() not in target.parents or not target.exists():
        raise HTTPException(status_code=404, detail="Screenshot not found")
    return FileResponse(target, media_type="image/png")


@api_router.post("/evals/run")
async def execute_evals(
    body: dict[str, Any] | None = None,
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> dict[str, Any]:
    mode = str((body or {}).get("mode", "replay"))
    return await run_evaluation_suite(mode=mode, workspace_id=ctx.workspace_id)


@api_router.get("/evals")
async def list_evals() -> list[dict[str, Any]]:
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM eval_runs ORDER BY created_at DESC LIMIT 10")
        rows = await cur.fetchall()
    return [
        {
            "id": r["id"],
            "created_at": r["created_at"],
            "summary": json.loads(r["summary_json"]),
            "results": json.loads(r["results_json"]),
        }
        for r in rows
    ]
