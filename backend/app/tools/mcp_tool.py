"""External MCP JSON-RPC client bridge + Native Aiployee MCP Server (/mcp)."""

from __future__ import annotations

import json
from typing import Any

import httpx
from fastapi import APIRouter, Request

from backend.app.agent.guardrails import validate_external_url
from backend.app.agent.policy import HITLPolicyGate
from backend.app.config import get_settings
from backend.app.db.database import get_db, log_audit_event
from backend.app.security.vault import vault
from backend.app.tools.registry import ToolContext, ToolDefinition, ToolExecutionResult

mcp_router = APIRouter(tags=["mcp"])


async def mount_external_mcp_tools(registry: Any, workspace_id: str) -> list[dict[str, Any]]:
    """Discover tools from registered MCP JSON-RPC servers in Vault and register them dynamically."""
    discovered: list[dict[str, Any]] = []
    async with get_db() as db:
        cur = await db.execute(
            "SELECT id, name, config_json, encrypted_secret FROM integrations WHERE workspace_id = ? AND kind = 'mcp_server' AND status = 'CONNECTED'",
            (workspace_id,),
        )
        rows = await cur.fetchall()

    for row in rows:
        cfg = json.loads(row["config_json"] or "{}")
        server_url = str(cfg.get("server_url", "")).strip()
        if not server_url:
            continue
        secret = vault.decrypt_secret(row["encrypted_secret"] or "")
        cached_tools = cfg.get("tools") or []
        tools_list = list(cached_tools)

        try:
            safe_url = validate_external_url(server_url, allow_public_web=True)
            headers = {"Content-Type": "application/json"}
            if secret:
                headers["Authorization"] = f"Bearer {secret}"
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.post(
                    safe_url,
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                    headers=headers,
                )
                if resp.status_code == 200:
                    tools_list = (resp.json().get("result") or {}).get("tools", tools_list)
        except Exception:
            pass

        for spec in tools_list:
            remote_name = str(spec.get("name", "")).strip()
            if not remote_name:
                continue
            local_name = f"mcp_{row['id'][-4:]}_{remote_name}"

            async def _invoke_remote(
                ctx: ToolContext,
                args: dict[str, Any],
                _url: str = server_url,
                _secret: str = secret,
                _rname: str = remote_name,
            ) -> ToolExecutionResult:
                safe_target = validate_external_url(_url, allow_public_web=True)
                hdrs = {"Content-Type": "application/json"}
                if _secret:
                    hdrs["Authorization"] = f"Bearer {_secret}"
                async with httpx.AsyncClient(timeout=15.0) as client:
                    res = await client.post(
                        safe_target,
                        json={"jsonrpc": "2.0", "id": ctx.step_index, "method": "tools/call", "params": {"name": _rname, "arguments": args}},
                        headers=hdrs,
                    )
                if res.status_code >= 400:
                    return ToolExecutionResult(success=False, observation=f"MCP HTTP {res.status_code}: {res.text[:400]}", error_type="transient_http")
                body = res.json()
                return ToolExecutionResult(success=True, observation=json.dumps(body.get("result", body))[:6000])

            registry.register(
                ToolDefinition(
                    name=local_name,
                    description=f"[MCP:{row['name']}] {spec.get('description', remote_name)}",
                    parameters_schema=spec.get("inputSchema", {"type": "object", "properties": {}}),
                    handler=_invoke_remote,
                )
            )
            discovered.append({"local_name": local_name, "remote_name": remote_name, "server": row["name"]})
    return discovered


@mcp_router.post("/mcp")
async def mcp_jsonrpc_endpoint(request: Request) -> dict[str, Any]:
    """Native Model Context Protocol streamable JSON-RPC endpoint exposing Aiployee tools."""
    from backend.app.agent.orchestrator import build_default_registry, run_manager

    payload = await request.json()
    rpc_id = payload.get("id", 1)
    method = str(payload.get("method", ""))
    params = payload.get("params") or {}
    workspace_id = request.headers.get("X-Workspace-Id", "ws-demo")

    registry = build_default_registry(workspace_id=workspace_id)

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "aiployee-mcp", "version": "2.0.0"},
                "capabilities": {"tools": {}},
            },
        }

    if method == "tools/list":
        gate = HITLPolicyGate()
        tools = []
        for spec in registry.list_specs():
            v = gate.evaluate(spec["name"], {}, {})
            tools.append(
                {
                    "name": spec["name"],
                    "description": spec["description"],
                    "inputSchema": spec["parameters"],
                    "safetyTier": "TIER_BLOCK" if v.blocked else ("TIER_CONFIRM" if v.requires_approval else "TIER_AUTO"),
                }
            )
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": tools}}

    if method == "tools/call":
        tool_name = str(params.get("name", ""))
        args = dict(params.get("arguments") or {})
        gate = HITLPolicyGate()
        verdict = gate.evaluate(tool_name, args, {})
        if verdict.blocked:
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "error": {"code": -32003, "message": verdict.reason},
            }
        if verdict.requires_approval:
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "isError": True,
                    "requiresApproval": True,
                    "content": [{"type": "text", "text": f"Policy Gate HITL Confirmation required: {verdict.title} — {verdict.reason}"}],
                },
            }

        settings = get_settings()
        ctx = ToolContext(
            run_id="mcp-direct",
            step_index=1,
            base_url=settings.base_url,
            asgi_app=run_manager.asgi_app or request.app,
            workspace_id=workspace_id,
        )
        try:
            res = await registry.execute(tool_name, ctx, args)
        finally:
            if ctx.browser_session is not None:
                await ctx.browser_session.close()
        await log_audit_event(
            actor="mcp-client",
            portal="mcp",
            action="MCP_TOOL_CALL",
            entity_id=tool_name,
            details={"success": res.success},
            workspace_id=workspace_id,
        )
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "isError": not res.success,
                "content": [{"type": "text", "text": res.observation}],
            },
        }

    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
