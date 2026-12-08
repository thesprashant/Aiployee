"""Explicit Human-in-the-Loop approval/clarification tool."""

from __future__ import annotations

from typing import Any

from backend.app.tools.registry import ToolContext, ToolDefinition, ToolExecutionResult


async def _request_human_approval(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    # Actual suspension/awaiting is orchestrated by AgentOrchestrator / HITLPolicyGate
    title = str(args.get("title", "Human Approval Required"))
    reason = str(args.get("reason", "Clarification or confirmation requested by agent"))
    return ToolExecutionResult(
        success=True,
        observation=f"Human responded to approval request '{title}': {reason}",
        data={"title": title, "reason": reason},
    )


def register_human_tools(registry: Any) -> None:
    registry.register(ToolDefinition(
        name="request_human_approval",
        description="Pause and ask the user for approval or clarification when an action is risky, ambiguous, or blocked.",
        parameters_schema={
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "reason": {"type": "string"},
                "proposed_action": {"type": "object"},
                "risk_level": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH"]},
            },
            "required": ["title", "reason"],
        },
        handler=_request_human_approval,
    ))
