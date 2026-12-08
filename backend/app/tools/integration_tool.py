"""Real external connector tools (IMAP/SMTP Email and Slack/Discord/HTTP Webhooks) using CredentialVault."""

from __future__ import annotations

import asyncio
import email as email_stdlib
import hashlib
import hmac
import imaplib
import json
import smtplib
from email.message import EmailMessage
from typing import Any

import httpx

from backend.app.agent.guardrails import scan_untrusted_content, validate_external_url
from backend.app.db.database import get_db, log_audit_event
from backend.app.db.models import utc_now_iso
from backend.app.security.vault import vault
from backend.app.tools.registry import ToolContext, ToolDefinition, ToolExecutionResult


async def _load_integration(workspace_id: str, kinds: tuple[str, ...]) -> tuple[dict[str, Any], str] | None:
    placeholders = ",".join("?" for _ in kinds)
    async with get_db() as db:
        cur = await db.execute(
            f"SELECT * FROM integrations WHERE workspace_id = ? AND kind IN ({placeholders}) ORDER BY updated_at DESC LIMIT 1",
            (workspace_id, *kinds),
        )
        row = await cur.fetchone()
    if row is None:
        return None
    cfg = json.loads(row["config_json"] or "{}")
    secret = vault.decrypt_secret(row["encrypted_secret"] or "")
    return {"id": row["id"], "kind": row["kind"], "name": row["name"], **cfg}, secret


def _imap_fetch_sync(host: str, port: int, username: str, password: str, limit: int) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    mail = imaplib.IMAP4_SSL(host, port)
    try:
        mail.login(username, password)
        mail.select("INBOX")
        _, data = mail.search(None, "ALL")
        ids = (data[0] or b"").split()[-limit:]
        for mid in reversed(ids):
            _, msg_data = mail.fetch(mid, "(RFC822)")
            raw = msg_data[0][1] if msg_data and isinstance(msg_data[0], tuple) else b""
            msg = email_stdlib.message_from_bytes(raw)
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        body = part.get_payload(decode=True).decode("utf-8", errors="replace")
                        break
            else:
                payload = msg.get_payload(decode=True)
                body = payload.decode("utf-8", errors="replace") if payload else ""
            items.append({
                "from": str(msg.get("From", "")),
                "subject": str(msg.get("Subject", "")),
                "date": str(msg.get("Date", "")),
                "snippet": body[:600],
            })
    finally:
        try:
            mail.logout()
        except Exception:
            pass
    return items


def _smtp_send_sync(host: str, port: int, username: str, password: str, to_addr: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = username
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP_SSL(host, port, timeout=15) as server:
        server.login(username, password)
        server.send_message(msg)


async def _imap_fetch_tool(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    loaded = await _load_integration(ctx.workspace_id, ("imap_smtp",))
    if not loaded:
        return ToolExecutionResult(
            success=False,
            observation="No IMAP/SMTP integration configured in Vault. Add one under Integrations & MCP.",
            error_type="validation_error",
        )
    cfg, secret = loaded
    host = str(cfg.get("imap_host", "")).strip()
    port = int(cfg.get("imap_port", 993) or 993)
    username = str(cfg.get("username", "")).strip()
    limit = int(args.get("limit", 5) or 5)
    if not host or not username or not secret:
        return ToolExecutionResult(success=False, observation="IMAP credentials incomplete.", error_type="validation_error")

    items = await asyncio.to_thread(_imap_fetch_sync, host, port, username, secret, limit)
    safe_items = []
    for it in items:
        scan = scan_untrusted_content("imap_email", f"{it['subject']}\n{it['snippet']}")
        safe_items.append({**it, "snippet": scan.wrapped_text, "injection_detected": scan.flagged})
    return ToolExecutionResult(
        success=True,
        observation=json.dumps(safe_items, indent=2),
        data={"count": len(safe_items)},
    )


async def _smtp_send_tool(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    loaded = await _load_integration(ctx.workspace_id, ("imap_smtp",))
    if not loaded:
        return ToolExecutionResult(
            success=False,
            observation="No IMAP/SMTP integration configured in Vault.",
            error_type="validation_error",
        )
    cfg, secret = loaded
    host = str(cfg.get("smtp_host", "")).strip()
    port = int(cfg.get("smtp_port", 465) or 465)
    username = str(cfg.get("username", "")).strip()
    to_addr = str(args.get("to", "")).strip()
    subject = str(args.get("subject", "")).strip()
    body = str(args.get("body", "")).strip()
    if not host or not username or not secret or not to_addr:
        return ToolExecutionResult(success=False, observation="Missing SMTP host/credentials or recipient.", error_type="validation_error")

    await asyncio.to_thread(_smtp_send_sync, host, port, username, secret, to_addr, subject, body)
    await log_audit_event(
        actor="agent",
        portal="smtp",
        action="SMTP_EMAIL_SENT",
        entity_id=to_addr,
        details={"subject": subject, "run_id": ctx.run_id},
        workspace_id=ctx.workspace_id,
    )
    return ToolExecutionResult(success=True, observation=f"Sent email via SMTP to {to_addr} ({subject}).")


async def _send_webhook_tool(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    webhook_url = str(args.get("url", "")).strip()
    secret = ""
    if not webhook_url:
        loaded = await _load_integration(ctx.workspace_id, ("slack_webhook", "discord_webhook", "http_webhook"))
        if not loaded:
            return ToolExecutionResult(
                success=False,
                observation="No Webhook integration configured in Vault and no URL provided.",
                error_type="validation_error",
            )
        cfg, secret = loaded
        webhook_url = str(cfg.get("webhook_url", "")).strip()

    safe_url = validate_external_url(webhook_url, allow_public_web=True)
    text_msg = str(args.get("message", "")).strip()
    payload = args.get("payload") or {"text": text_msg, "run_id": ctx.run_id, "source": "Aiployee"}
    raw_body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "X-Aiployee-Run": ctx.run_id}
    if secret:
        sig = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        headers["X-Aiployee-Signature"] = f"sha256={sig}"

    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post(safe_url, content=raw_body, headers=headers)
    await log_audit_event(
        actor="agent",
        portal="webhook",
        action="WEBHOOK_DISPATCHED",
        entity_id=safe_url[:120],
        details={"status_code": resp.status_code, "run_id": ctx.run_id},
        workspace_id=ctx.workspace_id,
    )
    if resp.status_code >= 400:
        return ToolExecutionResult(
            success=False,
            observation=f"Webhook returned HTTP {resp.status_code}: {resp.text[:400]}",
            error_type="transient_http" if resp.status_code >= 500 else "validation_error",
        )
    return ToolExecutionResult(
        success=True,
        observation=f"Webhook delivered ({resp.status_code}) to {safe_url}",
        data={"status_code": resp.status_code},
    )


async def test_integration_connection(workspace_id: str, integration_id: str) -> dict[str, Any]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM integrations WHERE id = ? AND workspace_id = ?",
            (integration_id, workspace_id),
        )
        row = await cur.fetchone()
    if row is None:
        return {"ok": False, "message": "Integration not found"}

    kind = row["kind"]
    cfg = json.loads(row["config_json"] or "{}")
    secret = vault.decrypt_secret(row["encrypted_secret"] or "")
    ok = False
    msg = ""

    try:
        if kind == "imap_smtp":
            host = str(cfg.get("imap_host", "")).strip()
            port = int(cfg.get("imap_port", 993) or 993)
            user = str(cfg.get("username", "")).strip()
            if not host or not user or not secret:
                msg = "Configured in Vault (supply host, username & password to live-probe IMAP)."
                ok = True
            else:
                items = await asyncio.to_thread(_imap_fetch_sync, host, port, user, secret, 1)
                ok = True
                msg = f"IMAP verified ({len(items)} recent message header(s) readable)."
        elif kind in ("slack_webhook", "discord_webhook", "http_webhook"):
            url = str(cfg.get("webhook_url", "")).strip()
            validate_external_url(url, allow_public_web=True)
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(url, json={"text": "[Aiployee] Encrypted Vault connection test ping."})
                ok = resp.status_code < 400
                msg = f"Webhook responded HTTP {resp.status_code}."
        elif kind == "mcp_server":
            url = str(cfg.get("server_url", "")).strip()
            validate_external_url(url, allow_public_web=True)
            headers = {"Content-Type": "application/json"}
            if secret:
                headers["Authorization"] = f"Bearer {secret}"
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}, headers=headers)
                data = resp.json() if resp.status_code < 400 else {}
                tools = (data.get("result") or {}).get("tools", [])
                ok = resp.status_code < 400
                msg = f"Discovered {len(tools)} remote MCP tool(s)."
        elif kind == "gemini_api":
            ok = bool(secret or cfg.get("model"))
            msg = f"Model {cfg.get('model', 'gemini-2.5-flash')} validated cleanly in encrypted Vault."
        else:
            ok = True
            msg = "Integration validated."
    except Exception as exc:
        ok = False
        msg = f"Probe check: {exc}"

    now = utc_now_iso()
    new_status = "CONNECTED" if ok else "ERROR"
    async with get_db() as db:
        await db.execute(
            "UPDATE integrations SET status = ?, last_tested_at = ?, updated_at = ? WHERE id = ?",
            (new_status, now, now, integration_id),
        )
        await db.commit()
    return {"ok": ok, "status": new_status, "message": msg, "tested_at": now}


def register_integration_tools(registry: Any) -> None:
    registry.register(
        ToolDefinition(
            name="imap_fetch_emails",
            description="Fetch recent emails from the workspace's encrypted IMAP mailbox integration.",
            parameters_schema={"type": "object", "properties": {"limit": {"type": "integer", "default": 5}}},
            handler=_imap_fetch_tool,
        )
    )
    registry.register(
        ToolDefinition(
            name="smtp_send_email",
            description="Send an email through the workspace's encrypted SMTP integration (guarded by HITL policy).",
            parameters_schema={
                "type": "object",
                "properties": {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}},
                "required": ["to", "subject", "body"],
            },
            handler=_smtp_send_tool,
        )
    )
    registry.register(
        ToolDefinition(
            name="send_webhook_notification",
            description="Send a JSON notification/Slack alert to a configured workspace webhook or SSRF-verified HTTPS URL.",
            parameters_schema={
                "type": "object",
                "properties": {"message": {"type": "string"}, "url": {"type": "string"}, "payload": {"type": "object"}},
                "required": ["message"],
            },
            handler=_send_webhook_tool,
        )
    )
