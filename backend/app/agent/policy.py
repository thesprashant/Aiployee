"""Safety guardrails: LoopGuard, 3-Tier PolicyGate, Numeric Grounding, and Token Budgets."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Literal

from backend.app.agent.guardrails import verify_numeric_grounding
from backend.app.config import get_settings

SafetyTier = Literal["TIER_AUTO", "TIER_CONFIRM", "TIER_BLOCK"]


class LoopGuard:
    """Detects identical repeated tool calls to prevent infinite agent loops."""

    def __init__(self) -> None:
        self._counts: dict[str, int] = {}
        self._last_sig: str | None = None
        self._consecutive: int = 0

    @staticmethod
    def signature(tool_name: str, args: dict[str, Any]) -> str:
        canonical = json.dumps({"tool": tool_name, "args": args}, sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    def check(self, tool_name: str, args: dict[str, Any]) -> str | None:
        sig = self.signature(tool_name, args)
        count = self._counts.get(sig, 0) + 1
        self._counts[sig] = count

        if sig == self._last_sig:
            self._consecutive += 1
        else:
            self._last_sig = sig
            self._consecutive = 1

        if self._consecutive >= 3 or count >= 4:
            return f"LoopGuard triggered: identical action {tool_name}({json.dumps(args)[:120]}) repeated {count} times."
        return None


@dataclass
class PolicyVerdict:
    requires_approval: bool
    blocked: bool = False
    tier: SafetyTier = "TIER_AUTO"
    title: str = ""
    reason: str = ""
    risk_level: str = "LOW"


class HITLPolicyGate:
    """Evaluates 3-tier tool governance (`TIER_AUTO`, `TIER_CONFIRM`, `TIER_BLOCK`) and HITL rules."""

    MUTATING_EXTERNAL_TOOLS = {
        "http_request",
        "smtp_send_email",
        "send_webhook_notification",
        "browser_click",
    }

    def evaluate(
        self,
        tool_name: str,
        tool_args: dict[str, Any],
        working_memory: dict[str, Any],
        *,
        amount_threshold: float | None = None,
        refund_threshold: float | None = None,
    ) -> PolicyVerdict:
        settings = get_settings()
        amt_limit = float(amount_threshold if amount_threshold is not None else settings.hitl_amount_threshold)
        ref_limit = float(refund_threshold if refund_threshold is not None else settings.hitl_refund_threshold)

        # TIER_BLOCK: Halt mutating actions if untrusted content triggered prompt-injection guardrails
        if working_memory.get("injection_detected") and tool_name in self.MUTATING_EXTERNAL_TOOLS:
            is_write = True
            if tool_name == "http_request" and str(tool_args.get("method", "GET")).upper() == "GET":
                is_write = False
            if tool_name == "browser_click" and str(tool_args.get("selector", "")).startswith(("#mail-", "a")):
                is_write = False
            if is_write:
                return PolicyVerdict(
                    requires_approval=False,
                    blocked=True,
                    tier="TIER_BLOCK",
                    title="Blocked by Prompt-Injection Guardrail",
                    reason=(
                        f"Untrusted source contained indirect prompt-injection patterns "
                        f"({working_memory.get('injection_patterns', [])}). Write action '{tool_name}' blocked."
                    ),
                    risk_level="CRITICAL",
                )

        if tool_name == "request_human_approval":
            return PolicyVerdict(
                requires_approval=True,
                tier="TIER_CONFIRM",
                title=str(tool_args.get("title", "Agent Requested Clarification / Approval")),
                reason=str(tool_args.get("reason", "Human review required before proceeding.")),
                risk_level=str(tool_args.get("risk_level", "MEDIUM")),
            )

        if tool_name == "smtp_send_email":
            return PolicyVerdict(
                requires_approval=True,
                tier="TIER_CONFIRM",
                title=f"External Email Dispatch -> {tool_args.get('to', '')}",
                reason=f"Outbound email requires human review. Subject: {tool_args.get('subject', '')}",
                risk_level="MEDIUM",
            )

        # 1. Intercept LedgerOps REST POST/PUT above threshold or duplicate override
        if tool_name == "http_request":
            method = str(tool_args.get("method", "GET")).upper()
            path = str(tool_args.get("path", ""))
            body = tool_args.get("json_body") or {}

            if method == "DELETE":
                return PolicyVerdict(
                    requires_approval=True,
                    tier="TIER_CONFIRM",
                    title="Destructive Delete Action",
                    reason=f"Agent wants to execute HTTP DELETE on {path}. Confirm permanent deletion.",
                    risk_level="HIGH",
                )

            if "/sandbox/erp/api/invoices" in path and method in ("POST", "PUT"):
                amt = float(body.get("amount", 0.0) or 0.0)
                grounded, ground_msg = verify_numeric_grounding(amt, working_memory)
                if not grounded:
                    return PolicyVerdict(
                        requires_approval=True,
                        tier="TIER_CONFIRM",
                        title=f"Unverified Invoice Amount (${amt:,.2f})",
                        reason=ground_msg,
                        risk_level="HIGH",
                    )
                if body.get("allow_duplicate"):
                    return PolicyVerdict(
                        requires_approval=True,
                        tier="TIER_CONFIRM",
                        title=f"Duplicate Invoice Conflict ({body.get('invoice_no', '')})",
                        reason=f"Invoice {body.get('invoice_no', '')} already exists in LedgerOps. Approve override or reject duplicate?",
                        risk_level="HIGH",
                    )
                if amt > amt_limit:
                    return PolicyVerdict(
                        requires_approval=True,
                        tier="TIER_CONFIRM",
                        title=f"High-Value Invoice Approval (${amt:,.2f})",
                        reason=(
                            f"Company policy requires human sign-off for invoices exceeding "
                            f"${amt_limit:,.2f}. Vendor: {body.get('vendor', 'Unknown')}, "
                            f"Invoice: {body.get('invoice_no', 'Unknown')}."
                        ),
                        risk_level="HIGH",
                    )

            if "/sandbox/ops/api/tickets" in path and method in ("PATCH", "PUT"):
                refund = float(body.get("refund_amount", 0.0) or 0.0)
                if refund > ref_limit and body.get("status") == "RESOLVED":
                    return PolicyVerdict(
                        requires_approval=True,
                        tier="TIER_CONFIRM",
                        title=f"Customer Refund Approval (${refund:,.2f})",
                        reason=f"Refund exceeds ${ref_limit:,.2f} policy threshold.",
                        risk_level="MEDIUM",
                    )

        # 2. Intercept browser form submission on LedgerOps when extracted invoice in working memory > threshold
        if tool_name == "browser_click":
            sel = str(tool_args.get("selector", ""))
            if sel in ("#btn-save-invoice", "#btn-submit-ledger-v2"):
                pdf_data = working_memory.get("pdf_data") or {}
                amt = float(pdf_data.get("amount", 0.0) or 0.0)
                if amt > amt_limit:
                    return PolicyVerdict(
                        requires_approval=True,
                        tier="TIER_CONFIRM",
                        title=f"High-Value ERP Submission (${amt:,.2f})",
                        reason=(
                            f"Invoice {pdf_data.get('invoice_no', '')} for {pdf_data.get('vendor', '')} "
                            f"is ${amt:,.2f}, exceeding the ${amt_limit:,.2f} autonomous limit."
                        ),
                        risk_level="HIGH",
                    )

        return PolicyVerdict(requires_approval=False, tier="TIER_AUTO")
