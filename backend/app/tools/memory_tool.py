"""Working memory and episodic lesson access tools."""

from __future__ import annotations

import json
from typing import Any

from backend.app.agent.memory import get_episodic_lessons, get_working_memory, set_working_memory
from backend.app.tools.registry import ToolContext, ToolDefinition, ToolExecutionResult


async def _memory_write(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    key = str(args.get("key", "")).strip()
    if not key:
        return ToolExecutionResult(success=False, observation="Memory key cannot be empty.", error_type="validation_error")
    value = args.get("value")
    await set_working_memory(ctx.run_id, key, value)
    ctx.working_memory[key] = value
    return ToolExecutionResult(
        success=True,
        observation=f"Saved working memory '{key}' = {json.dumps(value)[:500]}",
        data={"key": key},
    )


async def _memory_read(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    key = str(args.get("key", "")).strip()
    mem = await get_working_memory(ctx.run_id)
    lessons = await get_episodic_lessons(limit=5)
    if key:
        val = mem.get(key)
        return ToolExecutionResult(
            success=True,
            observation=f"working_memory['{key}'] = {json.dumps(val)}",
            data={"value": val},
        )
    return ToolExecutionResult(
        success=True,
        observation=json.dumps({"working_memory": mem, "episodic_lessons": lessons}, indent=2),
        data={"working_memory": mem, "episodic_lessons": lessons},
    )


def register_memory_tools(registry: Any) -> None:
    registry.register(ToolDefinition(
        name="memory_write",
        description="Store a key-value fact discovered during execution into persistent SQLite working memory.",
        parameters_schema={
            "type": "object",
            "properties": {"key": {"type": "string"}, "value": {}},
            "required": ["key", "value"],
        },
        handler=_memory_write,
    ))
    registry.register(ToolDefinition(
        name="memory_read",
        description="Read stored working memory facts and prior episodic lessons.",
        parameters_schema={"type": "object", "properties": {"key": {"type": "string"}}},
        handler=_memory_read,
    ))
