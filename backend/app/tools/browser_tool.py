"""Playwright headless Chromium automation tool confined to workspace browsers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from backend.app.agent.guardrails import scan_untrusted_content, validate_external_url
from backend.app.config import get_settings
from backend.app.db.database import log_audit_event
from backend.app.knowledge.kb_service import gemini_vision_ocr
from backend.app.tools.registry import ToolContext, ToolDefinition, ToolExecutionResult


class BrowserSession:
    """Manages an isolated Playwright Chromium page for a single agent run."""

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self.page: Page | None = None

    async def ensure_page(self) -> Page:
        if self.page is not None:
            return self.page
        settings = get_settings()
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(settings.resolved_browsers_dir)
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        self._context = await self._browser.new_context(viewport={"width": 1280, "height": 800})
        self.page = await self._context.new_page()
        return self.page

    async def capture_snapshot(self, step_index: int) -> tuple[str, str, str]:
        page = await self.ensure_page()
        settings = get_settings()
        filename = f"{self.run_id}_step_{step_index:02d}.png"
        out_path = settings.screenshots_dir / filename
        await page.screenshot(path=str(out_path), full_page=False)
        dom_summary = await self._summarize_dom(page)
        return str(out_path), f"/api/artifacts/screenshots/{filename}", dom_summary

    async def _summarize_dom(self, page: Page) -> str:
        title = await page.title()
        url = page.url
        elements = await page.evaluate(
            """() => {
                const nodes = Array.from(document.querySelectorAll('a, button, input, select, textarea'));
                return nodes.slice(0, 45).map(el => {
                    const rect = el.getBoundingClientRect();
                    if (rect.width === 0 && rect.height === 0) return null;
                    const id = el.id ? '#' + el.id : '';
                    const tid = el.getAttribute('data-testid') ? `[data-testid="${el.getAttribute('data-testid')}"]` : '';
                    const txt = (el.innerText || el.value || el.placeholder || el.name || '').replace(/\\s+/g, ' ').trim().slice(0, 60);
                    return `${el.tagName.toLowerCase()}${id}${tid}: "${txt}"`;
                }).filter(Boolean);
            }"""
        )
        body_text = await page.evaluate(
            """() => (document.body ? document.body.innerText : '').replace(/\\s+/g, ' ').trim().slice(0, 1400)"""
        )
        lines = [
            f"URL: {url}",
            f"Title: {title}",
            "Interactive Elements:",
            *("  - " + e for e in elements),
            f"Visible Text Snippet: {body_text}",
        ]
        return "\n".join(lines)

    async def close(self) -> None:
        for obj in (self._context, self._browser, self._pw):
            if obj is not None:
                try:
                    await obj.close() if hasattr(obj, "close") else await obj.stop()
                except Exception:
                    pass
        self.page = None
        self._context = None
        self._browser = None
        self._pw = None


def _normalize_sandbox_url(raw_url: str, base_url: str, allow_public_web: bool = True) -> str:
    return validate_external_url(raw_url, allow_public_web=allow_public_web, local_base_url=base_url)


async def _get_session(ctx: ToolContext) -> BrowserSession:
    if ctx.browser_session is None:
        ctx.browser_session = BrowserSession(ctx.run_id)
    return ctx.browser_session


async def _browser_goto(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    raw_url = str(args.get("url", "/sandbox/mail"))
    try:
        url = _normalize_sandbox_url(raw_url, ctx.base_url, allow_public_web=ctx.allow_public_web)
    except PermissionError as exc:
        await log_audit_event(
            actor="guardrail",
            portal="browser",
            action="SSRF_BLOCKED",
            entity_id=raw_url[:140],
            details={"run_id": ctx.run_id, "reason": str(exc)},
            workspace_id=ctx.workspace_id,
        )
        return ToolExecutionResult(success=False, observation=str(exc), error_type="security_error")

    sess = await _get_session(ctx)
    page = await sess.ensure_page()
    await page.goto(url, wait_until="networkidle", timeout=15000)
    shot_path, shot_url, dom_summary = await sess.capture_snapshot(ctx.step_index)
    scan = scan_untrusted_content(page.url, dom_summary)
    obs = scan.wrapped_text if scan.flagged else dom_summary
    if scan.flagged:
        await log_audit_event(
            actor="guardrail",
            portal="browser",
            action="INJECTION_QUARANTINED",
            entity_id=page.url[:140],
            details={"run_id": ctx.run_id, "patterns": scan.matched_patterns},
            workspace_id=ctx.workspace_id,
        )
    return ToolExecutionResult(
        success=True,
        observation=obs,
        data={"injection_detected": scan.flagged, "injection_patterns": scan.matched_patterns},
        screenshot_path=shot_path,
        screenshot_url=shot_url,
        current_url=page.url,
    )


async def _browser_click(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    selector = str(args.get("selector", ""))
    sess = await _get_session(ctx)
    page = await sess.ensure_page()
    try:
        await page.locator(selector).first.click(timeout=3500)
        await page.wait_for_timeout(450)
        shot_path, shot_url, dom_summary = await sess.capture_snapshot(ctx.step_index)
        return ToolExecutionResult(
            success=True,
            observation=f"Clicked '{selector}'.\n{dom_summary}",
            screenshot_path=shot_path,
            screenshot_url=shot_url,
            current_url=page.url,
        )
    except Exception as exc:
        shot_path, shot_url, dom_summary = await sess.capture_snapshot(ctx.step_index)
        return ToolExecutionResult(
            success=False,
            observation=f"Selector click failed for '{selector}': {exc}\nCurrent page snapshot:\n{dom_summary}",
            screenshot_path=shot_path,
            screenshot_url=shot_url,
            current_url=page.url,
            error_type="selector_missing",
        )


async def _browser_fill(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    selector = str(args.get("selector", ""))
    value = str(args.get("value", ""))
    sess = await _get_session(ctx)
    page = await sess.ensure_page()
    try:
        await page.locator(selector).first.fill(value, timeout=3500)
        await page.wait_for_timeout(150)
        shot_path, shot_url, dom_summary = await sess.capture_snapshot(ctx.step_index)
        return ToolExecutionResult(
            success=True,
            observation=f"Filled '{selector}' with '{value}'.",
            screenshot_path=shot_path,
            screenshot_url=shot_url,
            current_url=page.url,
        )
    except Exception as exc:
        shot_path, shot_url, dom_summary = await sess.capture_snapshot(ctx.step_index)
        return ToolExecutionResult(
            success=False,
            observation=f"Fill failed for '{selector}': {exc}\n{dom_summary}",
            screenshot_path=shot_path,
            screenshot_url=shot_url,
            current_url=page.url,
            error_type="selector_missing",
        )


async def _browser_select(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    selector = str(args.get("selector", ""))
    value = str(args.get("value", ""))
    sess = await _get_session(ctx)
    page = await sess.ensure_page()
    try:
        await page.locator(selector).first.select_option(value, timeout=3500)
        shot_path, shot_url, _ = await sess.capture_snapshot(ctx.step_index)
        return ToolExecutionResult(
            success=True,
            observation=f"Selected '{value}' on '{selector}'.",
            screenshot_path=shot_path,
            screenshot_url=shot_url,
            current_url=page.url,
        )
    except Exception as exc:
        return ToolExecutionResult(
            success=False,
            observation=f"Select failed for '{selector}': {exc}",
            error_type="selector_missing",
        )


async def _browser_extract(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    selector = str(args.get("selector", "body"))
    sess = await _get_session(ctx)
    page = await sess.ensure_page()
    try:
        text = await page.locator(selector).first.inner_text(timeout=3500)
        shot_path, shot_url, _ = await sess.capture_snapshot(ctx.step_index)
        if len(text.strip()) < 25:
            img_bytes = Path(shot_path).read_bytes()
            ocr_text = await gemini_vision_ocr(img_bytes, "image/png", f"canvas page {page.url}")
            if ocr_text:
                text = f"{text}\n[Vision OCR]: {ocr_text}".strip()
        scan = scan_untrusted_content(page.url, text)
        obs = scan.wrapped_text if scan.flagged else text[:8000]
        if scan.flagged:
            await log_audit_event(
                actor="guardrail",
                portal="browser",
                action="INJECTION_QUARANTINED",
                entity_id=page.url[:140],
                details={"run_id": ctx.run_id, "patterns": scan.matched_patterns},
                workspace_id=ctx.workspace_id,
            )
        return ToolExecutionResult(
            success=True,
            observation=obs,
            data={"injection_detected": scan.flagged, "injection_patterns": scan.matched_patterns},
            screenshot_path=shot_path,
            screenshot_url=shot_url,
            current_url=page.url,
        )
    except Exception as exc:
        return ToolExecutionResult(success=False, observation=f"Extract failed: {exc}", error_type="selector_missing")


async def _browser_screenshot(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    sess = await _get_session(ctx)
    shot_path, shot_url, dom_summary = await sess.capture_snapshot(ctx.step_index)
    return ToolExecutionResult(
        success=True,
        observation=dom_summary,
        screenshot_path=shot_path,
        screenshot_url=shot_url,
        current_url=sess.page.url if sess.page else "",
    )


def register_browser_tools(registry: Any) -> None:
    registry.register(ToolDefinition(
        name="browser_goto",
        description="Navigate the live Playwright Chromium browser to a sandbox URL and capture screenshot + interactive DOM elements.",
        parameters_schema={"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
        handler=_browser_goto,
    ))
    registry.register(ToolDefinition(
        name="browser_click",
        description="Click an element matching CSS selector in the live browser.",
        parameters_schema={"type": "object", "properties": {"selector": {"type": "string"}}, "required": ["selector"]},
        handler=_browser_click,
    ))
    registry.register(ToolDefinition(
        name="browser_fill",
        description="Fill text into an input/textarea matching CSS selector.",
        parameters_schema={
            "type": "object",
            "properties": {"selector": {"type": "string"}, "value": {"type": "string"}},
            "required": ["selector", "value"],
        },
        handler=_browser_fill,
    ))
    registry.register(ToolDefinition(
        name="browser_select",
        description="Select an option value in a <select> dropdown.",
        parameters_schema={
            "type": "object",
            "properties": {"selector": {"type": "string"}, "value": {"type": "string"}},
            "required": ["selector", "value"],
        },
        handler=_browser_select,
    ))
    registry.register(ToolDefinition(
        name="browser_extract",
        description="Extract visible text from a DOM selector on the current page.",
        parameters_schema={"type": "object", "properties": {"selector": {"type": "string"}}},
        handler=_browser_extract,
    ))
    registry.register(ToolDefinition(
        name="browser_screenshot",
        description="Capture a fresh browser screenshot and inspect DOM elements.",
        parameters_schema={"type": "object", "properties": {}},
        handler=_browser_screenshot,
    ))
