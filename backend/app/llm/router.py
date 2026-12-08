"""Provider-agnostic async LLM router using the official google-genai SDK, Free Tier pacing, OpenAI, Anthropic, and Demo Replay."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import weakref
from typing import Any, Awaitable, Callable, TypeVar
from urllib.parse import urlparse

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import ValidationError

from backend.app.config import Settings, get_settings
from backend.app.llm.prompts import AgentDecision, build_system_prompt
from backend.app.llm.replay import LiveReplayPolicy

logger = logging.getLogger(__name__)

T = TypeVar("T")
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
DEFAULT_TRANSIENT_BACKOFFS = (2.5, 6.0)


class GeminiQuotaExhaustedError(RuntimeError):
    """Raised when Gemini daily Free Tier quota (RPD) is exhausted so callers avoid futile retries."""


class _GeminiRateLimiter:
    """Serializes Gemini calls, enforces Free Tier RPM pacing, and caches daily quota cooldowns."""

    def __init__(self) -> None:
        self._locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = weakref.WeakKeyDictionary()
        self._last_call_ts: float = 0.0
        self._quota_cooldowns: dict[tuple[str, str], tuple[float, str]] = {}

    def reset(self) -> None:
        self._last_call_ts = 0.0
        self._quota_cooldowns.clear()

    @staticmethod
    def _quota_key(api_key: str, model: str) -> tuple[str, str]:
        return hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:12], model

    def check_daily_quota(self, api_key: str, model: str) -> None:
        key = self._quota_key(api_key, model)
        entry = self._quota_cooldowns.get(key)
        if entry is None:
            return
        expires_at, message = entry
        if time.monotonic() < expires_at:
            raise GeminiQuotaExhaustedError(message)
        self._quota_cooldowns.pop(key, None)

    def trip_daily_quota(self, api_key: str, model: str, retry_delay_s: float, message: str) -> None:
        cooldown = max(60.0, min(retry_delay_s or 3600.0, 3600.0))
        self._quota_cooldowns[self._quota_key(api_key, model)] = (time.monotonic() + cooldown, message)

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = self._locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[loop] = lock
        return lock

    async def run(self, min_interval: float, fn: Callable[[], Awaitable[T]]) -> T:
        async with self._get_lock():
            if min_interval > 0 and self._last_call_ts > 0:
                wait_for = min_interval - (time.monotonic() - self._last_call_ts)
                if wait_for > 0:
                    await asyncio.sleep(wait_for)
            self._last_call_ts = time.monotonic()
            try:
                return await fn()
            finally:
                self._last_call_ts = time.monotonic()


_gemini_rate_limiter = _GeminiRateLimiter()


def reset_gemini_rate_limiter() -> None:
    """Reset the shared Gemini rate limiter state (intended for test isolation)."""
    _gemini_rate_limiter.reset()


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _format_wait_duration(seconds: float) -> str:
    secs = max(1, int(round(seconds)))
    hours, rem = divmod(secs, 3600)
    mins, rem_secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {mins}m"
    if mins > 0:
        return f"{mins}m {rem_secs}s"
    return f"{secs}s"


def _parse_gemini_api_error(exc: genai_errors.APIError, model: str) -> tuple[bool, bool, float, str]:
    """Classify a google-genai APIError as (is_daily_quota, is_retryable, retry_delay_s, human_message)."""
    code = int(getattr(exc, "code", 0) or 0)
    msg = str(getattr(exc, "message", "") or str(exc))
    details_raw = getattr(exc, "details", None)
    details_json = json.dumps(details_raw) if details_raw else ""
    combined = f"{msg}\n{details_json}"
    combined_lower = combined.lower()

    delay_match = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', details_json)
    retry_delay = float(delay_match.group(1)) if delay_match else 0.0

    is_daily = code == 429 and (
        "perday" in combined_lower
        or "requestsperday" in combined_lower
        or retry_delay > 60.0
    )
    if is_daily:
        val_match = re.search(r'"quotaValue"\s*:\s*"(\d+)"', details_json)
        limit_part = f" (limit: {val_match.group(1)} requests/day)" if val_match else ""
        wait_part = f" Retry in ~{_format_wait_duration(retry_delay)}." if retry_delay > 0 else ""
        return (
            True,
            False,
            retry_delay,
            (
                f"Gemini Free Tier daily quota exhausted for '{model}'{limit_part}.{wait_part} "
                f"Enable billing in Google AI Studio for higher RPD, or switch Task Studio mode to 'Replay'."
            ),
        )

    if code == 429 or code in RETRYABLE_STATUS_CODES:
        bounded_delay = min(max(retry_delay + 0.5, 2.0), 16.0) if retry_delay > 0 else 0.0
        return (
            False,
            True,
            bounded_delay,
            f"Gemini transient HTTP {code} on '{model}': {msg[:180]}",
        )

    return (
        False,
        False,
        0.0,
        f"Gemini HTTP {code} on '{model}': {msg[:220]}",
    )


def _resolve_thinking_config(model: str, level_name: str) -> genai_types.ThinkingConfig | None:
    """Configure low-latency bounded thinking on Gemini 3.x models without disabling thinking."""
    if "gemini-3" not in model.lower():
        return None
    normalized = (level_name or "LOW").strip().upper()
    if normalized not in {"LOW", "MEDIUM", "HIGH"}:
        # gemini-3.8-flash rejects MINIMAL (400) and stalls on thinkingBudget=0; clamp safely to LOW.
        normalized = "LOW"
    level_enum = getattr(genai_types.ThinkingLevel, normalized)
    return genai_types.ThinkingConfig(thinking_level=level_enum)


async def call_gemini_generate(
    *,
    settings: Settings,
    model: str,
    contents: Any,
    system_instruction: str | None = None,
    response_mime_type: str | None = "application/json",
    temperature: float = 0.1,
    max_output_tokens: int = 4096,
) -> tuple[str, int]:
    """Call Google Gemini via official google-genai SDK with Free Tier pacing and quota-aware retries."""
    api_key = settings.effective_api_key
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured in .env.")

    timeout_ms = max(5_000, int(round(settings.llm_timeout_seconds * 1000)))
    config = genai_types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        system_instruction=system_instruction,
        response_mime_type=response_mime_type,
        thinking_config=_resolve_thinking_config(model, settings.gemini_thinking_level),
    )

    max_attempts = 3
    last_exc: Exception | None = None
    _gemini_rate_limiter.check_daily_quota(api_key, model)

    for attempt in range(max_attempts):
        async def _once() -> tuple[str, int]:
            # Set SDK retry attempts=1 so daily 429 quota exhaustion fails fast without burning quota.
            client = genai.Client(
                api_key=api_key,
                http_options=genai_types.HttpOptions(
                    timeout=timeout_ms,
                    retry_options=genai_types.HttpRetryOptions(attempts=1),
                ),
            )
            try:
                response = await client.aio.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )
            finally:
                aio_obj = getattr(client, "aio", None)
                aclose = getattr(aio_obj, "aclose", None)
                if callable(aclose):
                    await aclose()

            text = (getattr(response, "text", None) or "").strip()
            if not text:
                candidates = getattr(response, "candidates", None) or []
                if candidates:
                    parts = getattr(getattr(candidates[0], "content", None), "parts", None) or []
                    text = "".join(str(getattr(p, "text", "") or "") for p in parts).strip()
            if not text:
                raise RuntimeError(f"Gemini '{model}' returned an empty response.")

            usage = getattr(response, "usage_metadata", None)
            tokens = int(getattr(usage, "total_token_count", 0) or 0)
            return text, tokens

        try:
            return await _gemini_rate_limiter.run(settings.gemini_min_interval_seconds, _once)
        except genai_errors.APIError as exc:
            is_daily, is_retryable, delay_s, msg = _parse_gemini_api_error(exc, model)
            if is_daily:
                _gemini_rate_limiter.trip_daily_quota(api_key, model, delay_s, msg)
                raise GeminiQuotaExhaustedError(msg) from exc
            if not is_retryable or attempt + 1 >= max_attempts:
                raise RuntimeError(msg) from exc
            sleep_s = delay_s or DEFAULT_TRANSIENT_BACKOFFS[min(attempt, len(DEFAULT_TRANSIENT_BACKOFFS) - 1)]
            logger.warning("%s; retrying %s in %.1fs (attempt %s/%s)", msg, model, sleep_s, attempt + 1, max_attempts)
            last_exc = exc
            await asyncio.sleep(sleep_s)
        except (httpx.TimeoutException, httpx.ConnectError, TimeoutError, ConnectionError) as exc:
            last_exc = exc
            if attempt + 1 >= max_attempts:
                raise RuntimeError(
                    f"Gemini '{model}' request timed out/disconnected after {max_attempts} attempts ({type(exc).__name__})."
                ) from exc
            sleep_s = DEFAULT_TRANSIENT_BACKOFFS[min(attempt, len(DEFAULT_TRANSIENT_BACKOFFS) - 1)]
            logger.warning(
                "Gemini network/timeout on %s (%s); retrying in %.1fs (attempt %s/%s)",
                model,
                type(exc).__name__,
                sleep_s,
                attempt + 1,
                max_attempts,
            )
            await asyncio.sleep(sleep_s)

    raise RuntimeError(f"Gemini '{model}' failed after {max_attempts} attempts: {last_exc}")


class LLMRouter:
    """Routes agent decision requests to Gemini (official SDK), OpenAI/Compatible, Anthropic, or LiveReplay."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.replay = LiveReplayPolicy()

    def resolve_mode(self, requested_mode: str) -> tuple[str, str]:
        req = (requested_mode or "auto").lower()
        if req == "replay":
            return "replay", "live-replay-engine"
        if req == "llm":
            if not self.settings.effective_api_key:
                raise ValueError(
                    "LLM mode requested but GEMINI_API_KEY / LLM_API_KEY is not set in .env."
                )
            return self.settings.llm_provider.lower(), self.settings.llm_model
        # auto mode
        eff = self.settings.effective_provider_mode
        if eff == "replay":
            return "replay", "live-replay-engine"
        return eff, self.settings.llm_model

    async def decide_next_step(
        self,
        requested_mode: str,
        goal: str,
        tools_spec: list[dict[str, Any]],
        history: list[dict[str, Any]],
        working_memory: dict[str, Any],
        episodic_lessons: list[str],
    ) -> tuple[AgentDecision, int]:
        mode, model = self.resolve_mode(requested_mode)
        if mode == "replay":
            return await self.replay.decide(
                goal=goal,
                history=history,
                working_memory=working_memory,
                base_url=self.settings.base_url,
                episodic_lessons=episodic_lessons,
            )

        system_prompt = build_system_prompt(
            tools_spec=tools_spec,
            hitl_threshold=self.settings.hitl_amount_threshold,
            refund_threshold=self.settings.hitl_refund_threshold,
            base_url=self.settings.base_url,
        )
        user_payload = {
            "goal": goal,
            "working_memory": working_memory,
            "episodic_lessons": episodic_lessons[-4:],
            "recent_steps": [
                {
                    "step": h.get("step_index"),
                    "state": h.get("state"),
                    "tool": h.get("tool_name"),
                    "args": h.get("tool_args"),
                    "success": h.get("success"),
                    "observation": str(h.get("observation_text", ""))[:1800],
                }
                for h in history[-6:]
            ],
        }
        messages_text = json.dumps(user_payload, separators=(",", ":"))
        total_tokens = 0
        repair_note = ""

        try:
            for _attempt in range(3):
                prompt_text = (
                    messages_text
                    if not repair_note
                    else f"{messages_text}\n\nSCHEMA REPAIR REQUIRED:\n{repair_note}"
                )
                raw_text, tokens = await self._call_provider(mode, model, system_prompt, prompt_text)
                total_tokens += tokens
                try:
                    parsed = json.loads(_strip_json_fences(raw_text))
                    decision = AgentDecision.model_validate(parsed)
                    return decision, total_tokens
                except (json.JSONDecodeError, ValidationError) as exc:
                    repair_note = (
                        f"Previous response failed JSON/Pydantic validation: {exc}. "
                        "Return ONLY valid JSON matching AgentDecision."
                    )

            raise RuntimeError(
                f"LLM failed to produce valid AgentDecision JSON after 3 attempts (provider={mode}, model={model})."
            )
        except (GeminiQuotaExhaustedError, genai_errors.APIError, httpx.HTTPError, RuntimeError, ValueError) as exc:
            if (requested_mode or "auto").lower() == "auto" and self.settings.demo_fallback_on_empty_key:
                logger.warning(
                    "LLM failure in auto mode (provider=%s, model=%s): %s. Falling back cleanly to LiveReplay.",
                    mode,
                    model,
                    exc,
                )
                replay_decision, replay_tokens = await self.replay.decide(
                    goal=goal,
                    history=history,
                    working_memory=working_memory,
                    base_url=self.settings.base_url,
                    episodic_lessons=episodic_lessons,
                )
                replay_decision.thought = (
                    f"[Auto-fallback to LiveReplay ({model}): {exc}] {replay_decision.thought}"
                )
                return replay_decision, total_tokens + replay_tokens
            raise

    async def _call_provider(
        self, provider: str, model: str, system_prompt: str, user_text: str
    ) -> tuple[str, int]:
        if provider == "gemini":
            return await call_gemini_generate(
                settings=self.settings,
                model=model,
                contents=user_text,
                system_instruction=system_prompt,
                response_mime_type="application/json",
                temperature=0.1,
                max_output_tokens=4096,
            )

        api_key = self.settings.effective_api_key
        timeout = httpx.Timeout(self.settings.llm_timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout) as client:
            if provider in ("openai", "compatible"):
                base = (self.settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
                parsed_base = urlparse(base)
                if parsed_base.scheme not in ("http", "https"):
                    raise ValueError(f"Unsupported LLM_BASE_URL scheme: {base}")
                headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
                payload = {
                    "model": model,
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_text},
                    ],
                }
                resp = await client.post(f"{base}/chat/completions", headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                text = data["choices"][0]["message"]["content"]
                tokens = int(data.get("usage", {}).get("total_tokens", 0))
                return text, tokens

            if provider == "anthropic":
                headers = {
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                }
                payload = {
                    "model": model,
                    "max_tokens": 2048,
                    "temperature": 0.1,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_text}],
                }
                resp = await client.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
                usage = data.get("usage", {})
                tokens = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
                return text, tokens

            raise ValueError(f"Unsupported LLM_PROVIDER: {provider}")
