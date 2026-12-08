"""Typed tool definitions, execution context, and registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable
from pydantic import BaseModel, Field


class ToolExecutionResult(BaseModel):
    success: bool
    observation: str
    data: dict[str, Any] = Field(default_factory=dict)
    screenshot_path: str | None = None
    screenshot_url: str | None = None
    current_url: str | None = None
    error_type: str | None = None  # transient_http | selector_missing | validation_error | security_error | conflict


@dataclass
class ToolContext:
    run_id: str
    step_index: int
    base_url: str
    browser_session: Any = None
    asgi_app: Any = None
    working_memory: dict[str, Any] = field(default_factory=dict)
    workspace_id: str = "ws-demo"
    allow_public_web: bool = True


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters_schema: dict[str, Any]
    handler: Callable[[ToolContext, dict[str, Any]], Awaitable[ToolExecutionResult]]


class ToolRegistry:
    """Central registry exposing tool schemas to LLM and dispatching tool calls."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def list_specs(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters_schema,
            }
            for t in self._tools.values()
        ]

    async def execute(
        self, name: str, ctx: ToolContext, args: dict[str, Any]
    ) -> ToolExecutionResult:
        tool = self._tools.get(name)
        if not tool:
            return ToolExecutionResult(
                success=False,
                observation=f"Unknown tool '{name}'. Available: {list(self._tools.keys())}",
                error_type="validation_error",
            )
        try:
            return await tool.handler(ctx, args)
        except Exception as exc:
            return ToolExecutionResult(
                success=False,
                observation=f"Tool '{name}' raised {type(exc).__name__}: {exc}",
                error_type="transient_http" if "timeout" in str(exc).lower() else "validation_error",
            )
