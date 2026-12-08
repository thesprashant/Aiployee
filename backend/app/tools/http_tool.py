"""Allowlisted internal REST client tool for sandboxed company portal APIs."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from backend.app.agent.guardrails import scan_untrusted_content
from backend.app.db.database import log_audit_event
from backend.app.tools.registry import ToolContext, ToolDefinition, ToolExecutionResult

ALLOWED_PREFIXES = ("/sandbox/mail", "/sandbox/erp", "/sandbox/ops", "/api/health")


async def _http_request(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    method = str(args.get("method", "GET")).upper()
    raw_path = str(args.get("path", ""))
    parsed = urlparse(raw_path)
    path = parsed.path if parsed.scheme else raw_path
    if not path.startswith("/"):
        path = "/" + path

    if not any(path.startswith(prefix) for prefix in ALLOWED_PREFIXES):
        return ToolExecutionResult(
            success=False,
            observation=f"Blocked HTTP request to non-sandbox path '{path}'. Allowed prefixes: {ALLOWED_PREFIXES}",
            error_type="security_error",
        )

    json_body = args.get("json_body")
    query = args.get("query")
    headers = {"X-Aiployee-Run": ctx.run_id}

    if ctx.asgi_app is not None:
        transport = httpx.ASGITransport(app=ctx.asgi_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver", timeout=15.0) as client:
            resp = await client.request(method, path, params=query, json=json_body, headers=headers)
    else:
        async with httpx.AsyncClient(base_url=ctx.base_url.rstrip("/"), timeout=15.0) as client:
            resp = await client.request(method, path, params=query, json=json_body, headers=headers)

    body_text = resp.text[:8000]
    if resp.status_code in (502, 503, 504):
        return ToolExecutionResult(
            success=False,
            observation=f"HTTP {resp.status_code} transient service error on {method} {path}: {body_text}",
            data={"status_code": resp.status_code},
            error_type="transient_http",
        )
    if resp.status_code == 409:
        return ToolExecutionResult(
            success=False,
            observation=f"HTTP 409 Conflict on {method} {path}: {body_text}",
            data={"status_code": resp.status_code},
            error_type="conflict",
        )
    if resp.status_code >= 400:
        return ToolExecutionResult(
            success=False,
            observation=f"HTTP {resp.status_code} error on {method} {path}: {body_text}",
            data={"status_code": resp.status_code},
            error_type="validation_error",
        )
    scan = scan_untrusted_content(f"http:{path}", body_text)
    if scan.flagged and method == "GET":
        await log_audit_event(
            actor="guardrail",
            portal="http",
            action="INJECTION_QUARANTINED",
            entity_id=path,
            details={"run_id": ctx.run_id, "patterns": scan.matched_patterns},
            workspace_id=ctx.workspace_id,
        )
    obs_body = scan.wrapped_text if (scan.flagged and method == "GET") else body_text
    return ToolExecutionResult(
        success=True,
        observation=f"HTTP {resp.status_code} {method} {path}:\n{obs_body}",
        data={
            "status_code": resp.status_code,
            "injection_detected": scan.flagged,
            "injection_patterns": scan.matched_patterns,
        },
        current_url=f"{ctx.base_url.rstrip('/')}{path}",
    )


def register_http_tools(registry: Any) -> None:
    registry.register(ToolDefinition(
        name="http_request",
        description="Execute an allowlisted REST API request against sandbox portals (/sandbox/mail, /sandbox/erp, /sandbox/ops).",
        parameters_schema={
            "type": "object",
            "properties": {
                "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
                "path": {"type": "string"},
                "json_body": {"type": "object"},
                "query": {"type": "object"},
            },
            "required": ["method", "path"],
        },
        handler=_http_request,
    ))
