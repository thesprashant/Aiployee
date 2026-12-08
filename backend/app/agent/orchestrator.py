"""Autonomous Task Worker orchestrator implementing Plan-Act-Observe-Recover-HITL-Verify with Durable Resume."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.app.agent.memory import (
    get_episodic_lessons,
    get_working_memory,
    record_episodic_lesson,
    set_working_memory,
)
from backend.app.agent.policy import HITLPolicyGate, LoopGuard
from backend.app.agent.verifier import IndependentVerifier
from backend.app.api.ws import ws_hub
from backend.app.config import get_settings
from backend.app.db.database import get_db, log_audit_event
from backend.app.db.models import AgentRunStatus, ApprovalOut, RunStepOut, utc_now_iso
from backend.app.knowledge.kb_service import register_knowledge_tools
from backend.app.llm.router import LLMRouter
from backend.app.sandbox.chaos import get_chaos_state, run_chaos_context
from backend.app.tools.browser_tool import BrowserSession, register_browser_tools
from backend.app.tools.file_tool import register_file_tools
from backend.app.tools.http_tool import register_http_tools
from backend.app.tools.human_tool import register_human_tools
from backend.app.tools.integration_tool import register_integration_tools
from backend.app.tools.mcp_tool import mount_external_mcp_tools
from backend.app.tools.memory_tool import register_memory_tools
from backend.app.tools.registry import ToolContext, ToolExecutionResult, ToolRegistry


def _infer_portal_path(
    verification_hints: dict[str, Any],
    history: list[dict[str, Any]],
    goal: str,
) -> str | None:
    """Resolve the sandbox portal UI path corresponding to a completed run."""
    target = str((verification_hints or {}).get("target_system") or "").strip().lower()
    if target == "ledgerops":
        return "/sandbox/erp"
    if target == "opsdesk":
        return "/sandbox/ops"
    if target == "centrmail":
        return "/sandbox/mail"
    for entry in reversed(history):
        if entry.get("tool_name") == "http_request":
            path = str((entry.get("tool_args") or {}).get("path", "")).lower()
            if "/sandbox/erp" in path:
                return "/sandbox/erp"
            if "/sandbox/ops" in path:
                return "/sandbox/ops"
            if "/sandbox/mail" in path:
                return "/sandbox/mail"
    goal_l = (goal or "").lower()
    if any(k in goal_l for k in ("ledgerops", "invoice")):
        return "/sandbox/erp"
    if any(k in goal_l for k in ("opsdesk", "vendor", "ticket")):
        return "/sandbox/ops"
    if any(k in goal_l for k in ("centrmail", "email")):
        return "/sandbox/mail"
    return None


def build_default_registry(workspace_id: str = "ws-demo") -> ToolRegistry:
    reg = ToolRegistry()
    register_browser_tools(reg)
    register_file_tools(reg)
    register_http_tools(reg)
    register_memory_tools(reg)
    register_human_tools(reg)
    register_knowledge_tools(reg)
    register_integration_tools(reg)
    return reg


class RunManager:
    """Tracks live background runs, durable crash-safe HITL resume, budgets, and cancellation."""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._approval_waiters: dict[str, asyncio.Event] = {}
        self._approval_decisions: dict[str, tuple[str, str]] = {}
        self._cancelled_runs: set[str] = set()
        self.asgi_app: Any = None

    async def start_run(
        self,
        goal: str,
        mode: str = "auto",
        chaos_overrides: dict[str, bool] | None = None,
        workspace_id: str = "ws-demo",
        wait: bool = False,
    ) -> str:
        settings = get_settings()
        router = LLMRouter(settings)
        provider_mode, model_name = router.resolve_mode(mode)
        run_id = uuid.uuid4().hex[:12]
        now = utc_now_iso()

        current_chaos = get_chaos_state().model_dump()
        if chaos_overrides:
            current_chaos.update(chaos_overrides)

        async with get_db() as db:
            await db.execute(
                """
                INSERT INTO runs (
                    id, workspace_id, goal, status, provider_mode, model_name, plan_json,
                    chaos_flags_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, '[]', ?, ?, ?)
                """,
                (
                    run_id,
                    workspace_id,
                    goal,
                    AgentRunStatus.QUEUED.value,
                    provider_mode,
                    model_name,
                    json.dumps(current_chaos),
                    now,
                    now,
                ),
            )
            await db.commit()

        task = asyncio.create_task(
            self._execute_run(
                run_id=run_id,
                workspace_id=workspace_id,
                goal=goal,
                requested_mode=mode,
                chaos_flags=current_chaos,
            )
        )
        self._tasks[run_id] = task
        if wait:
            await task
        return run_id

    async def resolve_approval(self, run_id: str, approval_id: str, decision: str, note: str = "") -> bool:
        now = utc_now_iso()
        status_map = {
            "approved": "APPROVED",
            "rejected": "REJECTED",
            "clarified": "CLARIFIED",
        }
        mapped = status_map.get(decision, "APPROVED")
        async with get_db() as db:
            cur = await db.execute(
                "UPDATE approvals SET status = ?, user_note = ?, resolved_at = ? WHERE id = ? AND run_id = ?",
                (mapped, note, now, approval_id, run_id),
            )
            r_cur = await db.execute("SELECT * FROM runs WHERE id = ?", (run_id,))
            run_row = await r_cur.fetchone()
            app_cur = await db.execute("SELECT title FROM approvals WHERE id = ?", (approval_id,))
            app_row = await app_cur.fetchone()
            await db.commit()
            if cur.rowcount == 0 or run_row is None:
                return False

        ws_id = run_row["workspace_id"] or "ws-demo"
        await log_audit_event(
            actor="reviewer",
            portal="hitl",
            action=f"USER_{mapped}",
            entity_id=run_id,
            details={"approval_id": approval_id, "title": app_row["title"] if app_row else "", "note": note},
            workspace_id=ws_id,
        )

        self._approval_decisions[approval_id] = (decision, note)
        ev = self._approval_waiters.get(approval_id)
        if ev:
            ev.set()
            return True

        # Crash-safe durable HITL resume: server restarted while awaiting approval!
        if run_row["status"] == AgentRunStatus.AWAITING_APPROVAL.value:
            existing_task = self._tasks.get(run_id)
            if existing_task is None or existing_task.done():
                task = asyncio.create_task(
                    self._resume_run_from_db(
                        run_id=run_id,
                        approval_id=approval_id,
                        decision=decision,
                        note=note,
                    )
                )
                self._tasks[run_id] = task
        return True

    async def cancel_run(self, run_id: str) -> bool:
        self._cancelled_runs.add(run_id)
        for aid, ev in list(self._approval_waiters.items()):
            self._approval_decisions.setdefault(aid, ("rejected", "Run cancelled by user"))
            ev.set()
        task = self._tasks.get(run_id)
        if task and not task.done():
            task.cancel()
        await self._update_run_status(run_id, AgentRunStatus.CANCELLED, error_message="Cancelled by user")
        return True

    async def shutdown(self) -> None:
        """Cancel and cleanly await all active background run tasks (used in lifespan & test teardown)."""
        for aid, ev in list(self._approval_waiters.items()):
            self._approval_decisions.setdefault(aid, ("rejected", "Server shutting down"))
            ev.set()
        pending = [t for t in self._tasks.values() if not t.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._tasks.clear()

    async def _load_workspace_limits(self, workspace_id: str) -> dict[str, Any]:
        settings = get_settings()
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        async with get_db() as db:
            cur = await db.execute("SELECT * FROM workspace_settings WHERE workspace_id = ?", (workspace_id,))
            row = await cur.fetchone()
            u_cur = await db.execute(
                "SELECT tokens_used FROM workspace_usage WHERE workspace_id = ? AND usage_date = ?",
                (workspace_id, today),
            )
            u_row = await u_cur.fetchone()
        return {
            "allow_public_web": bool(row["allow_public_web"]) if row else settings.allow_public_web,
            "hitl_auto_approve_cap_usd": float(row["hitl_auto_approve_cap_usd"]) if row else settings.hitl_amount_threshold,
            "max_run_tokens": int(row["max_run_tokens"]) if row else settings.max_run_tokens,
            "daily_token_budget": int(row["daily_token_budget"]) if row else settings.daily_token_budget,
            "daily_tokens_used": int(u_row["tokens_used"]) if u_row else 0,
        }

    async def _execute_run(
        self,
        run_id: str,
        workspace_id: str,
        goal: str,
        requested_mode: str,
        chaos_flags: dict[str, bool],
    ) -> None:
        await self._run_core(
            run_id=run_id,
            workspace_id=workspace_id,
            goal=goal,
            requested_mode=requested_mode,
            chaos_flags=chaos_flags,
            initial_history=[],
            initial_step_index=0,
            initial_retries=0,
            initial_recoveries=0,
            initial_tokens=0,
            resumed_approval=None,
        )

    async def _resume_run_from_db(
        self,
        run_id: str,
        approval_id: str,
        decision: str,
        note: str,
    ) -> None:
        async with get_db() as db:
            r_cur = await db.execute("SELECT * FROM runs WHERE id = ?", (run_id,))
            run_row = await r_cur.fetchone()
            if run_row is None:
                return
            s_cur = await db.execute("SELECT * FROM run_steps WHERE run_id = ? ORDER BY step_index ASC", (run_id,))
            step_rows = await s_cur.fetchall()
            a_cur = await db.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,))
            app_row = await a_cur.fetchone()

        history: list[dict[str, Any]] = [
            {
                "step_index": int(s["step_index"]),
                "state": s["state"],
                "tool_name": s["tool_name"],
                "tool_args": json.loads(s["tool_args_json"] or "{}"),
                "success": bool(s["success"]),
                "observation_text": s["observation_text"] or "",
            }
            for s in step_rows
        ]
        resumed = {
            "decision": decision,
            "note": note,
            "title": app_row["title"] if app_row else "Pending Approval",
            "proposed_action": json.loads(app_row["proposed_action_json"] or "{}") if app_row else {},
        }
        await self._run_core(
            run_id=run_id,
            workspace_id=run_row["workspace_id"] or "ws-demo",
            goal=run_row["goal"],
            requested_mode=run_row["provider_mode"] or "auto",
            chaos_flags=json.loads(run_row["chaos_flags_json"] or "{}"),
            initial_history=history,
            initial_step_index=int(run_row["step_count"] or len(history)),
            initial_retries=int(run_row["retries_count"] or 0),
            initial_recoveries=int(run_row["recoveries_count"] or 0),
            initial_tokens=int(run_row["total_tokens"] or 0),
            resumed_approval=resumed,
        )

    async def _run_core(
        self,
        *,
        run_id: str,
        workspace_id: str,
        goal: str,
        requested_mode: str,
        chaos_flags: dict[str, bool],
        initial_history: list[dict[str, Any]],
        initial_step_index: int,
        initial_retries: int,
        initial_recoveries: int,
        initial_tokens: int,
        resumed_approval: dict[str, Any] | None,
    ) -> None:
        settings = get_settings()
        router = LLMRouter(settings)
        registry = build_default_registry(workspace_id=workspace_id)
        await mount_external_mcp_tools(registry, workspace_id)
        ws_limits = await self._load_workspace_limits(workspace_id)

        loop_guard = LoopGuard()
        policy_gate = HITLPolicyGate()
        verifier = IndependentVerifier()
        browser_session = BrowserSession(run_id)

        start_ts = time.perf_counter()
        history: list[dict[str, Any]] = list(initial_history)
        retries_count = initial_retries
        recoveries_count = initial_recoveries
        total_tokens = initial_tokens
        step_index = initial_step_index
        last_error_step = False
        final_summary: str | None = None
        verification_hints: dict[str, Any] = {}

        try:
            async with run_chaos_context(run_id, chaos_flags):
                if resumed_approval is None:
                    await self._update_run_status(run_id, AgentRunStatus.PLANNING)
                    await ws_hub.broadcast(run_id, "run_started", {"goal": goal, "status": AgentRunStatus.PLANNING.value})
                else:
                    dec = resumed_approval["decision"]
                    note = resumed_approval["note"]
                    title = resumed_approval["title"]
                    proposed = resumed_approval["proposed_action"]
                    step_index += 1
                    if dec == "rejected":
                        obs_msg = f"Human REJECTED action '{title}'. Note: {note or 'Rejected by reviewer'}."
                        await self._record_step(
                            run_id=run_id,
                            step_index=step_index,
                            state=AgentRunStatus.AWAITING_APPROVAL.value,
                            thought="Resumed durable run after HITL rejection.",
                            tool_name="request_human_approval",
                            tool_args={"title": title},
                            result=ToolExecutionResult(success=True, observation=obs_msg),
                        )
                        if "duplicate" in title.lower():
                            working_memory = await get_working_memory(run_id)
                            final_summary = f"Detected duplicate conflict and stopped safely per human rejection ({note or 'duplicate rejected'})."
                            verification_hints = {"target_system": "ledgerops", "entity_type": "invoice", "expected_fields": working_memory.get("pdf_data", {})}
                            step_index = settings.max_agent_steps + 1  # jump directly to verifier
                        else:
                            await self._update_run_status(run_id, AgentRunStatus.FAILED, error_message=obs_msg)
                            await ws_hub.broadcast(run_id, "run_failed", {"error_message": obs_msg})
                            return
                    else:
                        tool_name_r = str(proposed.get("tool", "request_human_approval"))
                        tool_args_r = dict(proposed.get("args") or {})
                        working_memory = await get_working_memory(run_id)
                        if tool_name_r == "request_human_approval" or dec == "clarified":
                            obs_msg = f"Human {dec.upper()} '{title}'. Note: {note}"
                            res = ToolExecutionResult(success=True, observation=obs_msg)
                        else:
                            ctx = ToolContext(
                                run_id=run_id,
                                step_index=step_index,
                                base_url=settings.base_url,
                                browser_session=browser_session,
                                asgi_app=self.asgi_app,
                                working_memory=working_memory,
                                workspace_id=workspace_id,
                                allow_public_web=ws_limits["allow_public_web"],
                            )
                            res = await registry.execute(tool_name_r, ctx, tool_args_r)
                        await self._record_step(
                            run_id=run_id,
                            step_index=step_index,
                            state=AgentRunStatus.EXECUTING.value,
                            thought="Durable resume executing approved action.",
                            tool_name=tool_name_r,
                            tool_args=tool_args_r,
                            result=res,
                        )
                        history.append({
                            "step_index": step_index,
                            "state": AgentRunStatus.EXECUTING.value,
                            "tool_name": tool_name_r,
                            "tool_args": tool_args_r,
                            "success": res.success,
                            "observation_text": res.observation,
                        })

                episodic_lessons = await get_episodic_lessons(limit=6, workspace_id=workspace_id)
                tools_spec = registry.list_specs()

                while step_index < settings.max_agent_steps:
                    if run_id in self._cancelled_runs:
                        await self._update_run_status(run_id, AgentRunStatus.CANCELLED)
                        return

                    if total_tokens >= ws_limits["max_run_tokens"] or (
                        ws_limits["daily_tokens_used"] + total_tokens >= ws_limits["daily_token_budget"]
                    ):
                        err_budget = (
                            f"Token budget exceeded (run={total_tokens}/{ws_limits['max_run_tokens']}, "
                            f"daily={ws_limits['daily_tokens_used'] + total_tokens}/{ws_limits['daily_token_budget']})."
                        )
                        await log_audit_event(
                            actor="policy",
                            portal="budget",
                            action="TOKEN_BUDGET_EXCEEDED",
                            entity_id=run_id,
                            details={"total_tokens": total_tokens},
                            workspace_id=workspace_id,
                        )
                        await self._update_run_status(run_id, AgentRunStatus.FAILED, error_message=err_budget)
                        await ws_hub.broadcast(run_id, "run_failed", {"error_message": err_budget})
                        return

                    working_memory = await get_working_memory(run_id)
                    decision, tokens = await router.decide_next_step(
                        requested_mode=requested_mode,
                        goal=goal,
                        tools_spec=tools_spec,
                        history=history,
                        working_memory=working_memory,
                        episodic_lessons=episodic_lessons,
                    )
                    total_tokens += tokens
                    cost_usd = round((total_tokens / 1000.0) * settings.cost_per_1k_tokens_usd, 6)
                    await self._update_run_metrics(
                        run_id=run_id,
                        plan=decision.plan,
                        step_count=step_index,
                        retries_count=retries_count,
                        recoveries_count=recoveries_count,
                        total_tokens=total_tokens,
                        cost_usd=cost_usd,
                    )

                    if decision.action_type == "finish":
                        final_summary = decision.final_summary or "Task completed."
                        verification_hints = decision.verification_hints or {}
                        break

                    if decision.action_type == "request_clarification":
                        decision.tool_name = "request_human_approval"
                        decision.tool_args = {
                            "title": "Clarification Needed",
                            "reason": decision.thought,
                            "risk_level": "MEDIUM",
                        }

                    tool_name = decision.tool_name or ""
                    tool_args = dict(decision.tool_args or {})

                    # Loop detection guardrail
                    loop_err = loop_guard.check(tool_name, tool_args)
                    if loop_err:
                        step_index += 1
                        await self._record_step(
                            run_id=run_id,
                            step_index=step_index,
                            state=AgentRunStatus.RECOVERING.value,
                            thought=decision.thought,
                            tool_name=tool_name,
                            tool_args=tool_args,
                            result=ToolExecutionResult(success=False, observation=loop_err, error_type="loop_guard"),
                            is_fallback=True,
                            latency_ms=0,
                            tokens_used=tokens,
                        )
                        history.append({
                            "step_index": step_index,
                            "state": AgentRunStatus.RECOVERING.value,
                            "tool_name": tool_name,
                            "tool_args": tool_args,
                            "success": False,
                            "observation_text": f"{loop_err} Switch to a completely different approach or request human approval.",
                        })
                        last_error_step = True
                        continue

                    # 3-Tier Policy & HITL Gate
                    verdict = policy_gate.evaluate(
                        tool_name,
                        tool_args,
                        working_memory,
                        amount_threshold=ws_limits["hitl_auto_approve_cap_usd"],
                    )
                    if verdict.blocked:
                        step_index += 1
                        await log_audit_event(
                            actor="guardrail",
                            portal="policy",
                            action="SECURITY_BLOCKED",
                            entity_id=run_id,
                            details={"tool": tool_name, "title": verdict.title, "reason": verdict.reason},
                            workspace_id=workspace_id,
                        )
                        block_res = ToolExecutionResult(success=False, observation=verdict.reason, error_type="security_error")
                        await self._record_step(
                            run_id=run_id,
                            step_index=step_index,
                            state=AgentRunStatus.RECOVERING.value,
                            thought=decision.thought,
                            tool_name=tool_name,
                            tool_args=tool_args,
                            result=block_res,
                            latency_ms=0,
                            tokens_used=tokens,
                        )
                        history.append({
                            "step_index": step_index,
                            "state": AgentRunStatus.RECOVERING.value,
                            "tool_name": tool_name,
                            "tool_args": tool_args,
                            "success": False,
                            "observation_text": verdict.reason,
                        })
                        last_error_step = True
                        continue

                    if verdict.requires_approval:
                        await self._update_run_status(run_id, AgentRunStatus.AWAITING_APPROVAL)
                        human_decision, human_note = await self._await_human_approval(
                            run_id=run_id,
                            title=verdict.title,
                            reason=verdict.reason,
                            risk_level=verdict.risk_level,
                            proposed_action={"tool": tool_name, "args": tool_args},
                        )
                        if human_decision == "rejected":
                            step_index += 1
                            obs_msg = f"Human REJECTED action '{verdict.title}'. Note: {human_note or 'Rejected by reviewer'}."
                            await self._record_step(
                                run_id=run_id,
                                step_index=step_index,
                                state=AgentRunStatus.AWAITING_APPROVAL.value,
                                thought=decision.thought,
                                tool_name="request_human_approval",
                                tool_args={"title": verdict.title},
                                result=ToolExecutionResult(success=True, observation=obs_msg),
                                latency_ms=0,
                                tokens_used=tokens,
                            )
                            if "duplicate" in verdict.title.lower():
                                final_summary = f"Detected duplicate conflict and stopped safely per human rejection ({human_note or 'duplicate rejected'})."
                                verification_hints = {"target_system": "ledgerops", "entity_type": "invoice", "expected_fields": working_memory.get("pdf_data", {})}
                                break
                            await self._update_run_status(run_id, AgentRunStatus.FAILED, error_message=obs_msg)
                            await ws_hub.broadcast(run_id, "run_failed", {"error_message": obs_msg})
                            return
                        if human_decision == "clarified" and human_note:
                            step_index += 1
                            obs_msg = f"Human provided clarification guidance: {human_note}"
                            await self._record_step(
                                run_id=run_id,
                                step_index=step_index,
                                state=AgentRunStatus.AWAITING_APPROVAL.value,
                                thought=decision.thought,
                                tool_name="request_human_approval",
                                tool_args={"title": verdict.title},
                                result=ToolExecutionResult(success=True, observation=obs_msg),
                                latency_ms=0,
                                tokens_used=tokens,
                            )
                            history.append({
                                "step_index": step_index,
                                "state": AgentRunStatus.AWAITING_APPROVAL.value,
                                "tool_name": "request_human_approval",
                                "tool_args": {"title": verdict.title},
                                "success": True,
                                "observation_text": obs_msg,
                            })
                            continue
                        if tool_name == "request_human_approval":
                            step_index += 1
                            obs_msg = f"Human APPROVED '{verdict.title}'. Note: {human_note}"
                            await self._record_step(
                                run_id=run_id,
                                step_index=step_index,
                                state=AgentRunStatus.AWAITING_APPROVAL.value,
                                thought=decision.thought,
                                tool_name=tool_name,
                                tool_args=tool_args,
                                result=ToolExecutionResult(success=True, observation=obs_msg),
                                latency_ms=0,
                                tokens_used=tokens,
                            )
                            history.append({
                                "step_index": step_index,
                                "state": AgentRunStatus.AWAITING_APPROVAL.value,
                                "tool_name": tool_name,
                                "tool_args": tool_args,
                                "success": True,
                                "observation_text": obs_msg,
                            })
                            continue

                    # Execute tool with bounded automatic retries on transient HTTP failures
                    await self._update_run_status(run_id, AgentRunStatus.EXECUTING)
                    step_index += 1
                    await ws_hub.broadcast(
                        run_id,
                        "step_started",
                        {
                            "step_index": step_index,
                            "state": AgentRunStatus.EXECUTING.value,
                            "thought": decision.thought,
                            "tool_name": tool_name,
                            "tool_args": tool_args,
                        },
                    )

                    ctx = ToolContext(
                        run_id=run_id,
                        step_index=step_index,
                        base_url=settings.base_url,
                        browser_session=browser_session,
                        asgi_app=self.asgi_app,
                        working_memory=working_memory,
                        workspace_id=workspace_id,
                        allow_public_web=ws_limits["allow_public_web"],
                    )

                    t0 = time.perf_counter()
                    result = await registry.execute(tool_name, ctx, tool_args)
                    latency_ms = int((time.perf_counter() - t0) * 1000)

                    # Track indirect prompt-injection detections automatically inside working memory
                    if result.data.get("injection_detected"):
                        await set_working_memory(run_id, "injection_detected", True)
                        await set_working_memory(run_id, "injection_patterns", result.data.get("injection_patterns", []))
                        updated_mem = await get_working_memory(run_id)
                        await ws_hub.broadcast(run_id, "memory_updated", {"working_memory": updated_mem})

                    portal_fault_visible = (
                        result.success
                        and tool_name == "browser_click"
                        and ("Chaos 503" in result.observation or "Duplicate invoice_no '" in result.observation)
                    )
                    if portal_fault_visible:
                        retries_count += 1

                    is_fallback = last_error_step and result.success and not portal_fault_visible
                    if is_fallback:
                        recoveries_count += 1

                    retry_attempt = 0
                    while not result.success and result.error_type == "transient_http" and retry_attempt < settings.action_retry_limit:
                        await self._record_step(
                            run_id=run_id,
                            step_index=step_index,
                            state=AgentRunStatus.RECOVERING.value,
                            thought=decision.thought,
                            tool_name=tool_name,
                            tool_args=tool_args,
                            result=result,
                            is_retry=retry_attempt > 0,
                            is_fallback=False,
                            latency_ms=latency_ms,
                            tokens_used=tokens if retry_attempt == 0 else 0,
                        )
                        history.append({
                            "step_index": step_index,
                            "state": AgentRunStatus.RECOVERING.value,
                            "tool_name": tool_name,
                            "tool_args": tool_args,
                            "success": False,
                            "observation_text": result.observation,
                        })
                        retries_count += 1
                        retry_attempt += 1
                        await ws_hub.broadcast(
                            run_id,
                            "retry_triggered",
                            {"step_index": step_index, "reason": result.observation, "attempt": retry_attempt},
                        )
                        await asyncio.sleep(0.3 * retry_attempt)
                        step_index += 1
                        ctx.step_index = step_index
                        t_r = time.perf_counter()
                        result = await registry.execute(tool_name, ctx, tool_args)
                        latency_ms = int((time.perf_counter() - t_r) * 1000)
                        if result.success:
                            recoveries_count += 1
                            is_fallback = True
                            break

                    step_state = (
                        AgentRunStatus.RECOVERING.value
                        if (not result.success or is_fallback or portal_fault_visible)
                        else AgentRunStatus.OBSERVING.value
                    )
                    await self._record_step(
                        run_id=run_id,
                        step_index=step_index,
                        state=step_state,
                        thought=decision.thought,
                        tool_name=tool_name,
                        tool_args=tool_args,
                        result=result,
                        is_retry=retry_attempt > 0,
                        is_fallback=is_fallback,
                        latency_ms=latency_ms,
                        tokens_used=tokens if retry_attempt == 0 else 0,
                    )
                    history.append({
                        "step_index": step_index,
                        "state": step_state,
                        "tool_name": tool_name,
                        "tool_args": tool_args,
                        "success": result.success,
                        "observation_text": result.observation,
                    })
                    last_error_step = (not result.success) or portal_fault_visible

                    if tool_name == "memory_write" and result.success:
                        updated_mem = await get_working_memory(run_id)
                        await ws_hub.broadcast(run_id, "memory_updated", {"working_memory": updated_mem})

                # Ensure API-only portal runs still produce a real Playwright Chromium screenshot for Browser View
                async with get_db() as db:
                    shot_cur = await db.execute(
                        "SELECT 1 FROM run_steps WHERE run_id = ? AND screenshot_path IS NOT NULL AND screenshot_path != '' LIMIT 1",
                        (run_id,),
                    )
                    has_screenshot = (await shot_cur.fetchone()) is not None

                if not has_screenshot:
                    portal_path = _infer_portal_path(verification_hints, history, goal)
                    if portal_path:
                        try:
                            snap_ctx = ToolContext(
                                run_id=run_id,
                                step_index=step_index + 1,
                                base_url=settings.base_url,
                                browser_session=browser_session,
                                asgi_app=self.asgi_app,
                                working_memory=await get_working_memory(run_id),
                                workspace_id=workspace_id,
                                allow_public_web=ws_limits["allow_public_web"],
                            )
                            snap_res = await registry.execute("browser_goto", snap_ctx, {"url": portal_path})
                            if snap_res.success and snap_res.screenshot_url:
                                step_index += 1
                                await self._record_step(
                                    run_id=run_id,
                                    step_index=step_index,
                                    state=AgentRunStatus.OBSERVING.value,
                                    thought=f"Captured live Playwright visual snapshot of {portal_path}.",
                                    tool_name="browser_goto",
                                    tool_args={"url": portal_path},
                                    result=snap_res,
                                    latency_ms=0,
                                    tokens_used=0,
                                )
                        except Exception:
                            pass

                # Post-condition verification phase
                await self._update_run_status(run_id, AgentRunStatus.VERIFYING)
                final_mem = await get_working_memory(run_id)
                report = await verifier.verify(
                    run_id=run_id,
                    goal=goal,
                    hints=verification_hints,
                    working_memory=final_mem,
                )
                await ws_hub.broadcast(run_id, "verification_result", report.model_dump())

                if not final_summary:
                    final_summary = "Reached maximum step limit." if step_index >= settings.max_agent_steps else "Task completed."

                duration_ms = int((time.perf_counter() - start_ts) * 1000)
                final_status = AgentRunStatus.COMPLETED if report.passed else AgentRunStatus.FAILED
                err_msg = None if report.passed else "Post-condition verification failed one or more assertions."

                if report.passed and recoveries_count > 0:
                    drift_seen = any("#btn-save-invoice" in str(h.get("tool_args")) and not h.get("success") for h in history)
                    lesson_txt = (
                        "Avoid #btn-save-invoice during DOM selector drift; prefer #btn-submit-ledger-v2 or /sandbox/erp/api/invoices REST fallback."
                        if drift_seen
                        else f"Successfully recovered {recoveries_count} fault(s) using {retries_count} retries/fallbacks."
                    )
                    await record_episodic_lesson(
                        task_signature=goal[:60],
                        lesson=lesson_txt,
                        source_run_id=run_id,
                        workspace_id=workspace_id,
                    )

                cost_usd = round((total_tokens / 1000.0) * settings.cost_per_1k_tokens_usd, 6)
                await self._finalize_run(
                    run_id=run_id,
                    workspace_id=workspace_id,
                    status=final_status,
                    final_summary=final_summary,
                    error_message=err_msg,
                    step_count=step_index,
                    retries_count=retries_count,
                    recoveries_count=recoveries_count,
                    total_tokens=total_tokens,
                    cost_usd=cost_usd,
                    duration_ms=duration_ms,
                )
                await ws_hub.broadcast(
                    run_id,
                    "run_completed" if report.passed else "run_failed",
                    {
                        "status": final_status.value,
                        "final_summary": final_summary,
                        "error_message": err_msg,
                        "verification": report.model_dump(),
                        "duration_ms": duration_ms,
                        "cost_usd": cost_usd,
                    },
                )

        except asyncio.CancelledError:
            await self._update_run_status(run_id, AgentRunStatus.CANCELLED, error_message="Cancelled")
        except Exception as exc:
            duration_ms = int((time.perf_counter() - start_ts) * 1000)
            err = f"{type(exc).__name__}: {exc}"
            cost_usd = round((total_tokens / 1000.0) * settings.cost_per_1k_tokens_usd, 6)
            await self._finalize_run(
                run_id=run_id,
                workspace_id=workspace_id,
                status=AgentRunStatus.FAILED,
                final_summary=None,
                error_message=err,
                step_count=step_index,
                retries_count=retries_count,
                recoveries_count=recoveries_count,
                total_tokens=total_tokens,
                cost_usd=cost_usd,
                duration_ms=duration_ms,
            )
            await ws_hub.broadcast(run_id, "run_failed", {"error_message": err})
        finally:
            await browser_session.close()

    async def _await_human_approval(
        self,
        run_id: str,
        title: str,
        reason: str,
        risk_level: str,
        proposed_action: dict[str, Any],
    ) -> tuple[str, str]:
        approval_id = uuid.uuid4().hex[:10]
        now = utc_now_iso()
        async with get_db() as db:
            await db.execute(
                """
                INSERT INTO approvals (id, run_id, title, reason, risk_level, proposed_action_json, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?)
                """,
                (approval_id, run_id, title, reason, risk_level, json.dumps(proposed_action), now),
            )
            await db.commit()

        ev = asyncio.Event()
        self._approval_waiters[approval_id] = ev
        payload = ApprovalOut(
            id=approval_id,
            run_id=run_id,
            title=title,
            reason=reason,
            risk_level=risk_level,
            proposed_action=proposed_action,
            status="PENDING",
            created_at=now,
        ).model_dump()
        await ws_hub.broadcast(run_id, "approval_required", payload)

        try:
            await asyncio.wait_for(ev.wait(), timeout=600.0)
            return self._approval_decisions.get(approval_id, ("approved", ""))
        except asyncio.TimeoutError:
            return "rejected", "Approval timed out after 600s"
        finally:
            self._approval_waiters.pop(approval_id, None)

    async def _record_step(
        self,
        run_id: str,
        step_index: int,
        state: str,
        thought: str | None,
        tool_name: str | None,
        tool_args: dict[str, Any],
        result: ToolExecutionResult,
        is_retry: bool = False,
        is_fallback: bool = False,
        latency_ms: int = 0,
        tokens_used: int = 0,
    ) -> None:
        now = utc_now_iso()
        async with get_db() as db:
            cur = await db.execute(
                """
                INSERT INTO run_steps (
                    run_id, step_index, state, thought, tool_name, tool_args_json,
                    observation_text, success, is_retry, is_fallback,
                    screenshot_path, current_url, latency_ms, tokens_used, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    step_index,
                    state,
                    thought,
                    tool_name,
                    json.dumps(tool_args),
                    result.observation[:8000],
                    1 if result.success else 0,
                    1 if is_retry else 0,
                    1 if is_fallback else 0,
                    result.screenshot_path,
                    result.current_url,
                    latency_ms,
                    tokens_used,
                    now,
                ),
            )
            step_row_id = cur.lastrowid
            await db.commit()

        step_payload = RunStepOut(
            id=step_row_id,
            run_id=run_id,
            step_index=step_index,
            state=state,
            thought=thought,
            tool_name=tool_name,
            tool_args=tool_args,
            observation_text=result.observation[:8000],
            success=result.success,
            is_retry=is_retry,
            is_fallback=is_fallback,
            screenshot_url=result.screenshot_url,
            current_url=result.current_url,
            latency_ms=latency_ms,
            tokens_used=tokens_used,
            created_at=now,
        ).model_dump()
        await ws_hub.broadcast(run_id, "step_completed", step_payload)
        if result.screenshot_url:
            await ws_hub.broadcast(
                run_id,
                "browser_frame",
                {
                    "step_index": step_index,
                    "screenshot_url": result.screenshot_url,
                    "current_url": result.current_url,
                },
            )

    async def _update_run_status(
        self, run_id: str, status: AgentRunStatus, error_message: str | None = None
    ) -> None:
        async with get_db() as db:
            await db.execute(
                "UPDATE runs SET status = ?, error_message = COALESCE(?, error_message), updated_at = ? WHERE id = ?",
                (status.value, error_message, utc_now_iso(), run_id),
            )
            await db.commit()

    async def _update_run_metrics(
        self,
        run_id: str,
        plan: list[str],
        step_count: int,
        retries_count: int,
        recoveries_count: int,
        total_tokens: int,
        cost_usd: float = 0.0,
    ) -> None:
        async with get_db() as db:
            await db.execute(
                """
                UPDATE runs
                SET plan_json = ?, step_count = ?, retries_count = ?, recoveries_count = ?,
                    total_tokens = ?, cost_usd = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(plan),
                    step_count,
                    retries_count,
                    recoveries_count,
                    total_tokens,
                    cost_usd,
                    utc_now_iso(),
                    run_id,
                ),
            )
            await db.commit()

    async def _finalize_run(
        self,
        *,
        run_id: str,
        workspace_id: str,
        status: AgentRunStatus,
        final_summary: str | None,
        error_message: str | None,
        step_count: int,
        retries_count: int,
        recoveries_count: int,
        total_tokens: int,
        cost_usd: float,
        duration_ms: int,
    ) -> None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        async with get_db() as db:
            await db.execute(
                """
                UPDATE runs
                SET status = ?, final_summary = ?, error_message = ?,
                    step_count = ?, retries_count = ?, recoveries_count = ?,
                    total_tokens = ?, cost_usd = ?, duration_ms = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status.value,
                    final_summary,
                    error_message,
                    step_count,
                    retries_count,
                    recoveries_count,
                    total_tokens,
                    cost_usd,
                    duration_ms,
                    utc_now_iso(),
                    run_id,
                ),
            )
            await db.execute(
                """
                INSERT INTO workspace_usage (workspace_id, usage_date, tokens_used, cost_usd)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(workspace_id, usage_date) DO UPDATE SET
                    tokens_used = workspace_usage.tokens_used + excluded.tokens_used,
                    cost_usd = workspace_usage.cost_usd + excluded.cost_usd
                """,
                (workspace_id, today, total_tokens, cost_usd),
            )
            await db.commit()


run_manager = RunManager()
