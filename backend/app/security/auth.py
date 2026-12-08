"""PBKDF2 password hashing, HMAC-SHA256 JWT tokens, and multi-workspace context resolution."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any

from fastapi import Header, HTTPException

from backend.app.config import get_settings
from backend.app.db.database import get_db, log_audit_event
from backend.app.db.models import utc_now_iso

DEMO_USER_ID = "usr-demo-ops"
DEMO_USER_EMAIL = "alex@acmeops.ai"
DEMO_USER_NAME = "Alex Rivera"
DEMO_WORKSPACE_ID = "ws-demo"
DEMO_WORKSPACE_NAME = "Acme Ops"


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def _get_signing_secret() -> bytes:
    settings = get_settings()
    if settings.auth_secret_key.strip():
        return settings.auth_secret_key.strip().encode("utf-8")
    key_file = settings.runtime_dir / ".jwt.key"
    if key_file.exists():
        val = key_file.read_text(encoding="utf-8").strip()
        if val:
            return val.encode("utf-8")
    generated = secrets.token_urlsafe(32)
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key_file.write_text(generated, encoding="utf-8")
    return generated.encode("utf-8")


def hash_password(password: str, salt: str | None = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt_hex}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt_hex, expected_hex = stored_hash.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        candidate = hash_password(password, salt=salt_hex)
        return hmac.compare_digest(candidate, f"{algo}${salt_hex}${expected_hex}")
    except Exception:
        return False


def create_jwt_token(user_id: str, email: str, name: str, workspace_id: str, ttl_seconds: int = 86400 * 7) -> str:
    header = _b64u_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    now = int(time.time())
    payload = _b64u_encode(
        json.dumps(
            {
                "sub": user_id,
                "email": email,
                "name": name,
                "ws": workspace_id,
                "iat": now,
                "exp": now + ttl_seconds,
            }
        ).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(_get_signing_secret(), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64u_encode(sig)}"


def decode_jwt_token(token: str) -> dict[str, Any]:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Invalid token format")
        header_b, payload_b, sig_b = parts
        signing_input = f"{header_b}.{payload_b}".encode("ascii")
        expected_sig = _b64u_encode(hmac.new(_get_signing_secret(), signing_input, hashlib.sha256).digest())
        if not hmac.compare_digest(sig_b, expected_sig):
            raise ValueError("Signature mismatch")
        payload = json.loads(_b64u_decode(payload_b).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        return payload
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Invalid authentication token: {exc}") from exc


@dataclass
class WorkspaceContext:
    user_id: str
    email: str
    name: str
    workspace_id: str
    workspace_name: str
    is_demo: bool = True


async def ensure_demo_workspace() -> None:
    """Guarantee default Acme Ops demo user, workspace, settings, and default vault keys exist."""
    now = utc_now_iso()
    settings = get_settings()
    async with get_db() as db:
        await db.execute(
            """
            INSERT OR IGNORE INTO users (id, email, name, password_hash, role, created_at)
            VALUES (?, ?, ?, ?, 'admin', ?)
            """,
            (DEMO_USER_ID, DEMO_USER_EMAIL, DEMO_USER_NAME, hash_password("aiployee-demo"), now),
        )
        await db.execute(
            """
            INSERT OR IGNORE INTO workspaces (id, name, slug, owner_user_id, created_at)
            VALUES (?, ?, 'acme-ops', ?, ?)
            """,
            (DEMO_WORKSPACE_ID, DEMO_WORKSPACE_NAME, DEMO_USER_ID, now),
        )
        await db.execute(
            """
            INSERT OR IGNORE INTO workspace_settings (
                workspace_id, allow_public_web, hitl_auto_approve_cap_usd,
                max_run_tokens, daily_token_budget, autopilot_enabled, autopilot_filter, updated_at
            ) VALUES (?, ?, ?, ?, ?, 0, 'Invoice|Urgent', ?)
            """,
            (
                DEMO_WORKSPACE_ID,
                1 if settings.allow_public_web else 0,
                settings.hitl_auto_approve_cap_usd,
                settings.max_run_tokens,
                settings.daily_token_budget,
                now,
            ),
        )
        await db.commit()


async def get_workspace_context(
    authorization: str | None = Header(default=None),
    x_workspace_id: str | None = Header(default=None),
) -> WorkspaceContext:
    """Resolve authenticated workspace when Bearer JWT is supplied; otherwise default cleanly to Demo Workspace."""
    await ensure_demo_workspace()

    if authorization:
        if not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Expected Bearer authorization header")
        token = authorization.split(" ", 1)[1].strip()
        claims = decode_jwt_token(token)
        user_id = str(claims.get("sub", ""))
        requested_ws = x_workspace_id or str(claims.get("ws", ""))

        async with get_db() as db:
            cur = await db.execute(
                "SELECT id, name, owner_user_id FROM workspaces WHERE id = ?",
                (requested_ws,),
            )
            ws_row = await cur.fetchone()
            if ws_row is None:
                raise HTTPException(status_code=403, detail="Workspace not found")
            if ws_row["owner_user_id"] != user_id and user_id != DEMO_USER_ID:
                raise HTTPException(status_code=403, detail="Access denied to requested workspace")

        return WorkspaceContext(
            user_id=user_id,
            email=str(claims.get("email", "")),
            name=str(claims.get("name", "Operator")),
            workspace_id=ws_row["id"],
            workspace_name=ws_row["name"],
            is_demo=(user_id == DEMO_USER_ID),
        )

    # Zero-friction local / API test default
    target_ws = x_workspace_id or DEMO_WORKSPACE_ID
    async with get_db() as db:
        cur = await db.execute("SELECT id, name, owner_user_id FROM workspaces WHERE id = ?", (target_ws,))
        ws_row = await cur.fetchone()
    if ws_row is None:
        return WorkspaceContext(
            user_id=DEMO_USER_ID,
            email=DEMO_USER_EMAIL,
            name=DEMO_USER_NAME,
            workspace_id=DEMO_WORKSPACE_ID,
            workspace_name=DEMO_WORKSPACE_NAME,
            is_demo=True,
        )
    return WorkspaceContext(
        user_id=ws_row["owner_user_id"],
        email=DEMO_USER_EMAIL,
        name=DEMO_USER_NAME,
        workspace_id=ws_row["id"],
        workspace_name=ws_row["name"],
        is_demo=True,
    )


async def register_user_and_workspace(email: str, password: str, name: str, workspace_name: str) -> dict[str, Any]:
    await ensure_demo_workspace()
    now = utc_now_iso()
    email_norm = email.strip().lower()
    user_id = f"usr-{uuid.uuid4().hex[:10]}"
    ws_id = f"ws-{uuid.uuid4().hex[:10]}"
    slug_base = "".join(c if c.isalnum() else "-" for c in workspace_name.lower()).strip("-") or "workspace"
    slug = f"{slug_base[:30]}-{uuid.uuid4().hex[:5]}"

    async with get_db() as db:
        dup = await db.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email_norm,))
        if await dup.fetchone() is not None:
            raise HTTPException(status_code=409, detail="Email is already registered")

        await db.execute(
            "INSERT INTO users (id, email, name, password_hash, role, created_at) VALUES (?, ?, ?, ?, 'admin', ?)",
            (user_id, email_norm, name.strip(), hash_password(password), now),
        )
        await db.execute(
            "INSERT INTO workspaces (id, name, slug, owner_user_id, created_at) VALUES (?, ?, ?, ?, ?)",
            (ws_id, workspace_name.strip(), slug, user_id, now),
        )
        settings = get_settings()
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

    await log_audit_event(
        actor=email_norm,
        portal="auth",
        action="WORKSPACE_CREATED",
        entity_id=ws_id,
        details={"workspace_name": workspace_name},
        workspace_id=ws_id,
    )
    token = create_jwt_token(user_id=user_id, email=email_norm, name=name.strip(), workspace_id=ws_id)
    return {
        "token": token,
        "user": {"id": user_id, "email": email_norm, "name": name.strip(), "role": "admin"},
        "workspace": {"id": ws_id, "name": workspace_name.strip(), "slug": slug},
    }


async def authenticate_user(email: str, password: str) -> dict[str, Any]:
    await ensure_demo_workspace()
    email_norm = email.strip().lower()
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM users WHERE LOWER(email) = ?", (email_norm,))
        user = await cur.fetchone()
        if user is None or not verify_password(password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")

        ws_cur = await db.execute(
            "SELECT * FROM workspaces WHERE owner_user_id = ? ORDER BY created_at ASC LIMIT 1",
            (user["id"],),
        )
        ws = await ws_cur.fetchone()
        if ws is None:
            raise HTTPException(status_code=404, detail="No workspace assigned to user")

    await log_audit_event(
        actor=email_norm,
        portal="auth",
        action="USER_LOGIN",
        entity_id=user["id"],
        workspace_id=ws["id"],
    )
    token = create_jwt_token(user_id=user["id"], email=user["email"], name=user["name"], workspace_id=ws["id"])
    return {
        "token": token,
        "user": {"id": user["id"], "email": user["email"], "name": user["name"], "role": user["role"]},
        "workspace": {"id": ws["id"], "name": ws["name"], "slug": ws["slug"]},
    }


async def issue_demo_session() -> dict[str, Any]:
    await ensure_demo_workspace()
    token = create_jwt_token(
        user_id=DEMO_USER_ID,
        email=DEMO_USER_EMAIL,
        name=DEMO_USER_NAME,
        workspace_id=DEMO_WORKSPACE_ID,
    )
    await log_audit_event(
        actor=DEMO_USER_EMAIL,
        portal="auth",
        action="DEMO_SESSION_BOOTSTRAPPED",
        entity_id=DEMO_WORKSPACE_ID,
        workspace_id=DEMO_WORKSPACE_ID,
    )
    return {
        "token": token,
        "user": {"id": DEMO_USER_ID, "email": DEMO_USER_EMAIL, "name": DEMO_USER_NAME, "role": "admin"},
        "workspace": {"id": DEMO_WORKSPACE_ID, "name": DEMO_WORKSPACE_NAME, "slug": "acme-ops"},
    }
