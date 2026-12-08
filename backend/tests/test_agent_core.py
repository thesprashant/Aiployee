"""Unit tests for agent core: LoopGuard, HITLPolicyGate, LLMRouter, and security tool jails."""

from __future__ import annotations

import json
import time
from typing import Any, Callable

import httpx
import pytest
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from backend.app.agent.policy import HITLPolicyGate, LoopGuard
from backend.app.config import get_settings
from backend.app.llm.router import (
    GeminiQuotaExhaustedError,
    LLMRouter,
    reset_gemini_rate_limiter,
)
from backend.app.tools.registry import ToolContext, ToolRegistry
from backend.app.tools.file_tool import register_file_tools
from backend.app.tools.http_tool import register_http_tools


def test_loop_guard_blocks_repeated_identical_calls() -> None:
    guard = LoopGuard()
    assert guard.check("browser_click", {"selector": "#btn-save"}) is None
    assert guard.check("browser_click", {"selector": "#btn-save"}) is None
    err = guard.check("browser_click", {"selector": "#btn-save"})
    assert err is not None
    assert "LoopGuard triggered" in err


def test_hitl_policy_gate_triggers_on_thresholds_and_delete() -> None:
    gate = HITLPolicyGate()

    # Below threshold -> safe
    ok_verdict = gate.evaluate(
        "http_request",
        {"method": "POST", "path": "/sandbox/erp/api/invoices", "json_body": {"amount": 3450.0, "vendor": "Apex"}},
        {},
    )
    assert ok_verdict.requires_approval is False

    # Above $5,000 -> requires approval
    high_verdict = gate.evaluate(
        "http_request",
        {"method": "POST", "path": "/sandbox/erp/api/invoices", "json_body": {"amount": 7850.0, "vendor": "Northstar"}},
        {},
    )
    assert high_verdict.requires_approval is True
    assert high_verdict.risk_level == "HIGH"

    # Browser click submit when working_memory pdf_data > $5,000 -> requires approval
    browser_high = gate.evaluate(
        "browser_click",
        {"selector": "#btn-save-invoice"},
        {"pdf_data": {"vendor": "Northstar", "invoice_no": "INV-NL-209", "amount": 7850.0}},
    )
    assert browser_high.requires_approval is True

    # Delete action -> requires approval
    del_verdict = gate.evaluate("http_request", {"method": "DELETE", "path": "/sandbox/erp/api/invoices/1"}, {})
    assert del_verdict.requires_approval is True


@pytest.mark.asyncio
async def test_file_and_http_tool_sandboxing(isolated_env: Any) -> None:
    reg = ToolRegistry()
    register_file_tools(reg)
    register_http_tools(reg)
    ctx = ToolContext(run_id="test-sec", step_index=1, base_url="http://127.0.0.1:8000", asgi_app=isolated_env)

    # Path traversal must be blocked
    trav = await reg.execute("file_read", ctx, {"path": "../../../../Windows/System32/drivers/etc/hosts"})
    assert trav.success is False
    assert "blocked" in trav.observation.lower()

    # Valid seeded PDF extraction via PyMuPDF
    pdf_res = await reg.execute("pdf_extract", ctx, {"path": "invoices/INV-AC-2026-104.pdf"})
    assert pdf_res.success is True
    assert "3,450.00" in pdf_res.observation
    assert "2026-12-20" in pdf_res.observation

    # Non-sandbox HTTP path must be blocked
    bad_http = await reg.execute("http_request", ctx, {"method": "GET", "path": "https://example.com/secret"})
    assert bad_http.success is False
    assert bad_http.error_type == "security_error"


def _make_genai_response(text: str, total_tokens: int) -> genai_types.GenerateContentResponse:
    return genai_types.GenerateContentResponse(
        candidates=[
            genai_types.Candidate(
                content=genai_types.Content(parts=[genai_types.Part(text=text)])
            )
        ],
        usage_metadata=genai_types.GenerateContentResponseUsageMetadata(total_token_count=total_tokens),
    )


def _patch_fake_genai(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[str, Any, genai_types.GenerateContentConfig], genai_types.GenerateContentResponse],
) -> None:
    """Install a lightweight fake google.genai.Client matching Client.aio.models.generate_content."""

    class _FakeModels:
        async def generate_content(
            self, *, model: str, contents: Any, config: genai_types.GenerateContentConfig
        ) -> genai_types.GenerateContentResponse:
            return handler(model, contents, config)

    class _FakeAio:
        def __init__(self) -> None:
            self.models = _FakeModels()

        async def aclose(self) -> None:
            return None

    class _FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            self.aio = _FakeAio()

    monkeypatch.setattr("backend.app.llm.router.genai.Client", _FakeClient)


@pytest.mark.asyncio
async def test_llm_router_gemini_json_and_schema_repair(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    reset_gemini_rate_limiter()
    monkeypatch.setenv("SANDBOX_DATA_DIR", str(tmp_path / "sb"))
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.8-flash")
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "LOW")
    monkeypatch.setenv("GEMINI_MIN_INTERVAL_SECONDS", "0")
    get_settings.cache_clear()

    seen_models: list[str] = []
    seen_levels: list[Any] = []

    def handler(model: str, contents: Any, config: genai_types.GenerateContentConfig) -> genai_types.GenerateContentResponse:
        seen_models.append(model)
        seen_levels.append(config.thinking_config.thinking_level if config.thinking_config else None)
        if len(seen_models) == 1:
            return _make_genai_response("{not valid json", 40)
        decision_json = json.dumps({
            "thought": "Reading policies first.",
            "plan": ["Read policy [in_progress]"],
            "action_type": "tool_call",
            "tool_name": "file_read",
            "tool_args": {"path": "company_policies.md"},
            "expected_outcome": "Policy text loaded",
        })
        return _make_genai_response(decision_json, 85)

    _patch_fake_genai(monkeypatch, handler)
    router = LLMRouter(get_settings())
    decision, tokens = await router.decide_next_step(
        requested_mode="llm",
        goal="Read company policies",
        tools_spec=[],
        history=[],
        working_memory={},
        episodic_lessons=[],
    )
    assert seen_models == ["gemini-3.8-flash", "gemini-3.8-flash"]
    assert seen_levels == [genai_types.ThinkingLevel.LOW, genai_types.ThinkingLevel.LOW]
    assert tokens == 125
    assert decision.tool_name == "file_read"
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_llm_router_gemini_retries_transient_errors_on_same_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    reset_gemini_rate_limiter()
    monkeypatch.setenv("SANDBOX_DATA_DIR", str(tmp_path / "sb_retry"))
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.8-flash")
    monkeypatch.setenv("GEMINI_MIN_INTERVAL_SECONDS", "0")
    monkeypatch.setattr("backend.app.llm.router.DEFAULT_TRANSIENT_BACKOFFS", (0.01, 0.01))
    get_settings.cache_clear()

    seen_models: list[str] = []

    def handler(model: str, contents: Any, config: genai_types.GenerateContentConfig) -> genai_types.GenerateContentResponse:
        seen_models.append(model)
        if len(seen_models) == 1:
            raise genai_errors.APIError(
                503,
                {"error": {"code": 503, "message": "Model temporarily experiencing high demand.", "status": "UNAVAILABLE"}},
            )
        if len(seen_models) == 2:
            raise httpx.ReadTimeout("simulated transient read timeout")
        decision_json = json.dumps({
            "thought": "Recovered on gemini-3.8-flash after transient 503/timeout.",
            "plan": ["Finish [in_progress]"],
            "action_type": "finish",
            "final_summary": "Done",
            "expected_outcome": "Done",
        })
        return _make_genai_response(decision_json, 64)

    _patch_fake_genai(monkeypatch, handler)
    router = LLMRouter(get_settings())
    decision, tokens = await router.decide_next_step(
        requested_mode="llm",
        goal="Verify transient recovery on gemini-3.8-flash only",
        tools_spec=[],
        history=[],
        working_memory={},
        episodic_lessons=[],
    )
    assert seen_models == ["gemini-3.8-flash", "gemini-3.8-flash", "gemini-3.8-flash"]
    assert decision.action_type == "finish"
    assert tokens == 64
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_llm_router_gemini_daily_quota_fails_fast_and_auto_fallbacks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    reset_gemini_rate_limiter()
    monkeypatch.setenv("SANDBOX_DATA_DIR", str(tmp_path / "sb_quota"))
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.8-flash")
    monkeypatch.setenv("GEMINI_MIN_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("DEMO_FALLBACK_ON_EMPTY_KEY", "true")
    get_settings.cache_clear()

    calls = 0

    def handler(model: str, contents: Any, config: genai_types.GenerateContentConfig) -> genai_types.GenerateContentResponse:
        nonlocal calls
        calls += 1
        raise genai_errors.APIError(
            429,
            {
                "error": {
                    "code": 429,
                    "message": "Quota exceeded for GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                    "status": "RESOURCE_EXHAUSTED",
                    "details": [
                        {
                            "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                            "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaValue": "20"}],
                        },
                        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "29356s"},
                    ],
                }
            },
        )

    _patch_fake_genai(monkeypatch, handler)
    router = LLMRouter(get_settings())

    with pytest.raises(GeminiQuotaExhaustedError) as exc_info:
        await router.decide_next_step(
            requested_mode="llm",
            goal="Explicit llm mode surfaces quota limit cleanly",
            tools_spec=[],
            history=[],
            working_memory={},
            episodic_lessons=[],
        )
    assert calls == 1  # Fail-fast: never burn retries on daily quota exhaustion
    assert "gemini-3.8-flash" in str(exc_info.value)
    assert "20 requests/day" in str(exc_info.value)

    calls = 0
    auto_decision, _ = await router.decide_next_step(
        requested_mode="auto",
        goal="Find the latest invoice from Apex Cloud Systems in CentrMail",
        tools_spec=[],
        history=[],
        working_memory={},
        episodic_lessons=[],
    )
    assert calls == 0  # Cooldown circuit breaker avoids slamming Google after daily RPD is exhausted
    assert "Auto-fallback to LiveReplay" in auto_decision.thought
    assert auto_decision.action_type == "tool_call"
    reset_gemini_rate_limiter()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_gemini_rate_limiter_enforces_min_interval(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    reset_gemini_rate_limiter()
    monkeypatch.setenv("SANDBOX_DATA_DIR", str(tmp_path / "sb_rate"))
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.8-flash")
    monkeypatch.setenv("GEMINI_MIN_INTERVAL_SECONDS", "0.18")
    get_settings.cache_clear()

    def handler(model: str, contents: Any, config: genai_types.GenerateContentConfig) -> genai_types.GenerateContentResponse:
        return _make_genai_response(
            json.dumps({
                "thought": "paced",
                "plan": [],
                "action_type": "finish",
                "final_summary": "ok",
                "expected_outcome": "ok",
            }),
            10,
        )

    _patch_fake_genai(monkeypatch, handler)
    router = LLMRouter(get_settings())

    t0 = time.monotonic()
    await router.decide_next_step("llm", "One", [], [], {}, [])
    await router.decide_next_step("llm", "Two", [], [], {}, [])
    elapsed = time.monotonic() - t0
    assert elapsed >= 0.15
    reset_gemini_rate_limiter()
    get_settings.cache_clear()
