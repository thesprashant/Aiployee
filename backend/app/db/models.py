"""Shared Pydantic models for agent runs, approvals, verification, and sandbox entities."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AgentRunStatus(str, Enum):
    QUEUED = "QUEUED"
    PLANNING = "PLANNING"
    EXECUTING = "EXECUTING"
    OBSERVING = "OBSERVING"
    RECOVERING = "RECOVERING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class TaskCreateRequest(BaseModel):
    goal: str = Field(..., min_length=3, max_length=2000)
    mode: str = Field(default="auto", pattern="^(auto|replay|llm)$")
    scenario_id: str | None = None
    chaos_overrides: dict[str, bool] | None = None
    playbook_id: str | None = None


class ApprovalDecisionRequest(BaseModel):
    approval_id: str
    decision: str = Field(..., pattern="^(approved|rejected|clarified)$")
    note: str = ""


class ChaosConfig(BaseModel):
    flaky_erp_503: bool = False
    dom_selector_drift: bool = False
    slow_network_delay: bool = False
    duplicate_invoice_conflict: bool = False


class VerificationCheck(BaseModel):
    name: str
    expected: str
    actual: str
    passed: bool


class VerificationReport(BaseModel):
    run_id: str
    passed: bool
    checks: list[VerificationCheck] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    verified_at: str = Field(default_factory=utc_now_iso)


class RunStepOut(BaseModel):
    id: int | None = None
    run_id: str
    step_index: int
    state: str
    thought: str | None = None
    tool_name: str | None = None
    tool_args: dict[str, Any] = Field(default_factory=dict)
    observation_text: str | None = None
    success: bool = True
    is_retry: bool = False
    is_fallback: bool = False
    screenshot_url: str | None = None
    current_url: str | None = None
    latency_ms: int = 0
    tokens_used: int = 0
    created_at: str


class ApprovalOut(BaseModel):
    id: str
    run_id: str
    title: str
    reason: str
    risk_level: str
    proposed_action: dict[str, Any]
    status: str
    user_note: str | None = None
    created_at: str
    resolved_at: str | None = None


class RunSummaryOut(BaseModel):
    id: str
    workspace_id: str = "ws-demo"
    goal: str
    status: AgentRunStatus
    provider_mode: str
    model_name: str
    plan: list[str] = Field(default_factory=list)
    final_summary: str | None = None
    error_message: str | None = None
    step_count: int = 0
    retries_count: int = 0
    recoveries_count: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    duration_ms: int = 0
    chaos_flags: dict[str, bool] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class RunDetailOut(RunSummaryOut):
    steps: list[RunStepOut] = Field(default_factory=list)
    working_memory: dict[str, Any] = Field(default_factory=dict)
    approvals: list[ApprovalOut] = Field(default_factory=list)
    verification: VerificationReport | None = None
    episodic_lessons: list[str] = Field(default_factory=list)


# Sandbox domain CRUD models
class EmailCreate(BaseModel):
    sender: str = Field(..., min_length=2)
    recipient: str = "ap@centr-sandbox.local"
    subject: str = Field(..., min_length=1)
    body: str = Field(..., min_length=1)


class EmailPatch(BaseModel):
    is_read: bool


class InvoiceCreate(BaseModel):
    vendor: str = Field(..., min_length=1)
    invoice_no: str = Field(..., min_length=1)
    amount: float = Field(..., ge=0.0)
    due_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: str = Field(default="PENDING", pattern="^(PENDING|APPROVED|REJECTED)$")
    source_ref: str = ""
    notes: str = ""
    allow_duplicate: bool = False


class InvoiceUpdate(BaseModel):
    vendor: str | None = None
    invoice_no: str | None = None
    amount: float | None = Field(default=None, ge=0.0)
    due_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: str | None = Field(default=None, pattern="^(PENDING|APPROVED|REJECTED)$")
    source_ref: str | None = None
    notes: str | None = None


class VendorCreate(BaseModel):
    name: str = Field(..., min_length=1)
    tax_id: str = Field(..., min_length=1)
    sla_tier: str = Field(default="STANDARD", pattern="^(GOLD|STANDARD|BASIC)$")
    compliance_status: str = Field(
        default="PENDING_REVIEW",
        pattern="^(COMPLIANT|PENDING_REVIEW|ON_HOLD|NON_COMPLIANT)$",
    )
    notes: str = ""


class VendorUpdate(BaseModel):
    name: str | None = None
    tax_id: str | None = None
    sla_tier: str | None = Field(default=None, pattern="^(GOLD|STANDARD|BASIC)$")
    compliance_status: str | None = Field(
        default=None,
        pattern="^(COMPLIANT|PENDING_REVIEW|ON_HOLD|NON_COMPLIANT)$",
    )
    notes: str | None = None


class TicketCreate(BaseModel):
    ticket_code: str = Field(..., min_length=2)
    customer: str = Field(..., min_length=1)
    subject: str = Field(..., min_length=1)
    priority: str = Field(default="MEDIUM", pattern="^(LOW|MEDIUM|HIGH|URGENT)$")
    status: str = Field(default="OPEN", pattern="^(OPEN|IN_PROGRESS|ESCALATED|RESOLVED)$")
    refund_amount: float = Field(default=0.0, ge=0.0)
    resolution_notes: str = ""


class TicketUpdate(BaseModel):
    customer: str | None = None
    subject: str | None = None
    priority: str | None = Field(default=None, pattern="^(LOW|MEDIUM|HIGH|URGENT)$")
    status: str | None = Field(default=None, pattern="^(OPEN|IN_PROGRESS|ESCALATED|RESOLVED)$")
    refund_amount: float | None = Field(default=None, ge=0.0)
    resolution_notes: str | None = None


# Auth, Multi-Workspace & Governance models
class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=6, max_length=128)
    name: str = Field(default="Operator", min_length=1, max_length=100)
    workspace_name: str = Field(default="My Operations", min_length=2, max_length=80)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=1, max_length=128)


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)


class WorkspaceSettingsUpdate(BaseModel):
    allow_public_web: bool | None = None
    hitl_auto_approve_cap_usd: float | None = Field(default=None, ge=0.0)
    max_run_tokens: int | None = Field(default=None, ge=1000, le=500000)
    daily_token_budget: int | None = Field(default=None, ge=5000, le=10000000)
    autopilot_enabled: bool | None = None
    autopilot_filter: str | None = Field(default=None, max_length=200)


class IntegrationCreateRequest(BaseModel):
    kind: str = Field(..., pattern="^(imap_smtp|slack_webhook|discord_webhook|http_webhook|mcp_server|gemini_api)$")
    name: str = Field(..., min_length=2, max_length=120)
    config: dict[str, Any] = Field(default_factory=dict)
    secret: str = ""


class IntegrationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    config: dict[str, Any] | None = None
    secret: str | None = None
    status: str | None = None


class PlaybookCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    goal_template: str = Field(..., min_length=5, max_length=2500)
    mode: str = Field(default="auto", pattern="^(auto|replay|llm)$")
    cron_expr: str | None = None
    schedule_enabled: bool = False
    enable_webhook: bool = False


class PlaybookUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    goal_template: str | None = Field(default=None, min_length=5, max_length=2500)
    mode: str | None = Field(default=None, pattern="^(auto|replay|llm)$")
    cron_expr: str | None = None
    schedule_enabled: bool | None = None
    enable_webhook: bool | None = None


class PlaybookRunRequest(BaseModel):
    variables: dict[str, str] = Field(default_factory=dict)
    mode: str | None = Field(default=None, pattern="^(auto|replay|llm)$")
    chaos_overrides: dict[str, bool] | None = None


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)
