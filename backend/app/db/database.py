"""Async SQLite connection management, schema initialization, migrations, and audit helpers."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import aiosqlite

from backend.app.config import get_settings
from backend.app.db.models import utc_now_iso

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,
    owner_user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspace_settings (
    workspace_id TEXT PRIMARY KEY REFERENCES workspaces(id) ON DELETE CASCADE,
    allow_public_web INTEGER DEFAULT 1,
    hitl_auto_approve_cap_usd REAL DEFAULT 5000.0,
    max_run_tokens INTEGER DEFAULT 40000,
    daily_token_budget INTEGER DEFAULT 500000,
    autopilot_enabled INTEGER DEFAULT 0,
    autopilot_filter TEXT DEFAULT 'Invoice|Urgent',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL DEFAULT 'ws-demo',
    goal TEXT NOT NULL,
    status TEXT NOT NULL,
    provider_mode TEXT NOT NULL,
    model_name TEXT NOT NULL,
    plan_json TEXT DEFAULT '[]',
    final_summary TEXT,
    error_message TEXT,
    step_count INTEGER DEFAULT 0,
    retries_count INTEGER DEFAULT 0,
    recoveries_count INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    cost_usd REAL DEFAULT 0.0,
    duration_ms INTEGER DEFAULT 0,
    chaos_flags_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS run_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    step_index INTEGER NOT NULL,
    state TEXT NOT NULL,
    thought TEXT,
    tool_name TEXT,
    tool_args_json TEXT,
    observation_text TEXT,
    success INTEGER DEFAULT 1,
    is_retry INTEGER DEFAULT 0,
    is_fallback INTEGER DEFAULT 0,
    screenshot_path TEXT,
    current_url TEXT,
    latency_ms INTEGER DEFAULT 0,
    tokens_used INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS working_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    mem_key TEXT NOT NULL,
    mem_value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(run_id, mem_key)
);

CREATE TABLE IF NOT EXISTS episodic_lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT NOT NULL DEFAULT 'ws-demo',
    task_signature TEXT NOT NULL,
    lesson TEXT NOT NULL,
    source_run_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    reason TEXT NOT NULL,
    risk_level TEXT NOT NULL,
    proposed_action_json TEXT NOT NULL,
    status TEXT NOT NULL,
    user_note TEXT,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS verification_results (
    run_id TEXT PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
    passed INTEGER NOT NULL,
    checks_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    verified_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS integrations (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}',
    encrypted_secret TEXT NOT NULL DEFAULT '',
    masked_preview TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'CONNECTED',
    last_tested_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_documents (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    parser TEXT NOT NULL,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    storage_path TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL REFERENCES knowledge_documents(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS playbooks (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    goal_template TEXT NOT NULL,
    variables_json TEXT NOT NULL DEFAULT '[]',
    mode TEXT NOT NULL DEFAULT 'auto',
    cron_expr TEXT,
    schedule_enabled INTEGER NOT NULL DEFAULT 0,
    webhook_trigger_id TEXT UNIQUE,
    webhook_secret TEXT,
    last_run_at TEXT,
    last_run_status TEXT,
    next_run_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspace_usage (
    workspace_id TEXT NOT NULL,
    usage_date TEXT NOT NULL,
    tokens_used INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (workspace_id, usage_date)
);

CREATE TABLE IF NOT EXISTS emails (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender TEXT NOT NULL,
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    attachment_name TEXT,
    attachment_path TEXT,
    is_read INTEGER DEFAULT 0,
    received_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vendor TEXT NOT NULL,
    invoice_no TEXT NOT NULL UNIQUE,
    amount REAL NOT NULL,
    due_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING',
    source_ref TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vendors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    tax_id TEXT NOT NULL,
    sla_tier TEXT NOT NULL,
    compliance_status TEXT NOT NULL,
    notes TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_code TEXT NOT NULL UNIQUE,
    customer TEXT NOT NULL,
    subject TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL,
    refund_amount REAL DEFAULT 0.0,
    resolution_notes TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS eval_runs (
    id TEXT PRIMARY KEY,
    summary_json TEXT NOT NULL,
    results_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT NOT NULL DEFAULT 'ws-demo',
    actor TEXT NOT NULL,
    portal TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_id TEXT,
    details_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL
);
"""

FTS_SCHEMA_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_chunks_fts USING fts5(
    content,
    chunk_id UNINDEXED,
    doc_id UNINDEXED,
    workspace_id UNINDEXED
);
"""

_fts5_available: bool = True


async def _ensure_column(db: aiosqlite.Connection, table: str, col: str, col_def: str) -> None:
    cur = await db.execute(f"PRAGMA table_info({table})")
    cols = {r[1] for r in await cur.fetchall()}
    if col not in cols:
        await db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")


async def init_db() -> None:
    """Create database tables, safe migrations, FTS5 virtual index, and demo workspace."""
    global _fts5_available
    settings = get_settings()
    async with aiosqlite.connect(settings.db_path) as db:
        await db.executescript(SCHEMA_SQL)
        await _ensure_column(db, "runs", "workspace_id", "TEXT NOT NULL DEFAULT 'ws-demo'")
        await _ensure_column(db, "runs", "cost_usd", "REAL DEFAULT 0.0")
        await _ensure_column(db, "episodic_lessons", "workspace_id", "TEXT NOT NULL DEFAULT 'ws-demo'")
        await _ensure_column(db, "audit_logs", "workspace_id", "TEXT NOT NULL DEFAULT 'ws-demo'")
        try:
            await db.executescript(FTS_SCHEMA_SQL)
            _fts5_available = True
        except Exception:
            _fts5_available = False
        await db.commit()


def is_fts5_available() -> bool:
    return _fts5_available


@asynccontextmanager
async def get_db() -> AsyncIterator[aiosqlite.Connection]:
    """Yield an async SQLite connection configured with Row factory and busy timeout."""
    settings = get_settings()
    conn = await aiosqlite.connect(settings.db_path, timeout=15.0)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON;")
    await conn.execute("PRAGMA busy_timeout = 5000;")
    try:
        yield conn
    finally:
        await conn.close()


async def log_audit_event(
    *,
    actor: str,
    portal: str,
    action: str,
    entity_id: str | None = None,
    details: dict[str, Any] | None = None,
    workspace_id: str = "ws-demo",
) -> None:
    """Persist an immutable workspace audit record."""
    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO audit_logs (workspace_id, actor, portal, action, entity_id, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                workspace_id,
                actor,
                portal,
                action,
                entity_id,
                json.dumps(details or {}),
                utc_now_iso(),
            ),
        )
        await db.commit()
