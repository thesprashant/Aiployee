"""Working memory and cross-run episodic lesson persistence."""

from __future__ import annotations

import json
from typing import Any

from backend.app.db.database import get_db
from backend.app.db.models import utc_now_iso


async def get_working_memory(run_id: str) -> dict[str, Any]:
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT mem_key, mem_value_json FROM working_memory WHERE run_id = ?", (run_id,)
        )
        rows = await cursor.fetchall()
        out: dict[str, Any] = {}
        for row in rows:
            try:
                out[row["mem_key"]] = json.loads(row["mem_value_json"])
            except Exception:
                out[row["mem_key"]] = row["mem_value_json"]
        return out


async def set_working_memory(run_id: str, key: str, value: Any) -> None:
    now = utc_now_iso()
    val_json = json.dumps(value)
    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO working_memory (run_id, mem_key, mem_value_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(run_id, mem_key) DO UPDATE SET
                mem_value_json = excluded.mem_value_json,
                updated_at = excluded.updated_at
            """,
            (run_id, key, val_json, now),
        )
        await db.commit()


async def get_episodic_lessons(limit: int = 6, workspace_id: str | None = None) -> list[str]:
    async with get_db() as db:
        if workspace_id:
            cursor = await db.execute(
                "SELECT task_signature, lesson FROM episodic_lessons WHERE workspace_id = ? ORDER BY id DESC LIMIT ?",
                (workspace_id, limit),
            )
        else:
            cursor = await db.execute(
                "SELECT task_signature, lesson FROM episodic_lessons ORDER BY id DESC LIMIT ?",
                (limit,),
            )
        rows = await cursor.fetchall()
        return [f"[{r['task_signature']}] {r['lesson']}" for r in rows]


async def record_episodic_lesson(
    task_signature: str,
    lesson: str,
    source_run_id: str,
    workspace_id: str = "ws-demo",
) -> None:
    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO episodic_lessons (workspace_id, task_signature, lesson, source_run_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (workspace_id, task_signature[:80], lesson[:400], source_run_id, utc_now_iso()),
        )
        await db.commit()
