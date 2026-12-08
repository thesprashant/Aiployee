"""Sandboxed workspace file and PyMuPDF PDF extraction tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import fitz  # PyMuPDF

from backend.app.agent.guardrails import scan_untrusted_content
from backend.app.config import get_settings
from backend.app.db.database import log_audit_event
from backend.app.knowledge.kb_service import gemini_vision_ocr
from backend.app.tools.registry import ToolContext, ToolDefinition, ToolExecutionResult


def _resolve_jailed_path(rel_or_name: str, write_mode: bool = False) -> Path:
    settings = get_settings()
    base = (settings.files_dir / "outputs") if write_mode else settings.files_dir
    base.mkdir(parents=True, exist_ok=True)
    cleaned = rel_or_name.strip().lstrip("/\\")
    candidate = (base / cleaned).resolve()
    root_resolved = base.resolve()
    if not (candidate == root_resolved or root_resolved in candidate.parents):
        raise PermissionError(f"Path traversal blocked outside sandbox directory: {rel_or_name}")
    return candidate


async def _file_list(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    subpath = str(args.get("subpath", ""))
    target = _resolve_jailed_path(subpath)
    if not target.exists():
        return ToolExecutionResult(success=False, observation=f"Directory not found: {subpath}", error_type="validation_error")
    entries = []
    for p in sorted(target.rglob("*")):
        if p.is_file():
            rel = p.relative_to(get_settings().files_dir).as_posix()
            entries.append({"path": rel, "size_bytes": p.stat().st_size})
    return ToolExecutionResult(
        success=True,
        observation=f"Found {len(entries)} files in sandbox workspace: " + ", ".join(e["path"] for e in entries),
        data={"files": entries},
    )


async def _file_read(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    rel_path = str(args.get("path", ""))
    target = _resolve_jailed_path(rel_path)
    if not target.exists() or not target.is_file():
        return ToolExecutionResult(success=False, observation=f"File not found: {rel_path}", error_type="validation_error")
    if target.suffix.lower() == ".pdf":
        return await _pdf_extract(ctx, args)
    text = target.read_text(encoding="utf-8", errors="replace")[:12000]
    return ToolExecutionResult(success=True, observation=text, data={"path": rel_path, "length": len(text)})


async def _pdf_extract(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    rel_path = str(args.get("path", ""))
    # Allow looking inside files_dir directly, invoices/, or uploads/
    settings = get_settings()
    target: Path | None = None
    for candidate_rel in (rel_path, f"invoices/{rel_path}", f"uploads/{rel_path}", f"downloads/{rel_path}"):
        try:
            p = _resolve_jailed_path(candidate_rel)
            if p.exists() and p.is_file():
                target = p
                break
        except PermissionError:
            raise
    if target is None:
        return ToolExecutionResult(
            success=False,
            observation=f"PDF file not found in sandbox workspace: {rel_path}",
            error_type="validation_error",
        )
    doc = fitz.open(target)
    pages_text = [page.get_text("text") for page in doc]
    full_text = "\n".join(pages_text).strip()
    ocr_used = False
    if len(full_text) < 25 and len(doc) > 0:
        pix = doc[0].get_pixmap(dpi=150)
        vision_text = await gemini_vision_ocr(pix.tobytes("png"), "image/png", f"scanned invoice PDF {target.name}")
        if vision_text:
            full_text = vision_text
            ocr_used = True
    doc.close()

    scan = scan_untrusted_content(f"pdf:{target.name}", full_text)
    if scan.flagged:
        await log_audit_event(
            actor="guardrail",
            portal="pdf",
            action="INJECTION_QUARANTINED",
            entity_id=target.name,
            details={"run_id": ctx.run_id, "patterns": scan.matched_patterns},
            workspace_id=ctx.workspace_id,
        )
    return ToolExecutionResult(
        success=True,
        observation=scan.wrapped_text[:12000] if scan.flagged else full_text[:12000],
        data={
            "path": target.relative_to(settings.files_dir).as_posix(),
            "pages": len(pages_text),
            "ocr_used": ocr_used,
            "injection_detected": scan.flagged,
            "injection_patterns": scan.matched_patterns,
        },
    )


async def _file_write(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    rel_path = str(args.get("path", ""))
    content = str(args.get("content", ""))
    if not rel_path:
        return ToolExecutionResult(success=False, observation="Missing 'path' argument.", error_type="validation_error")
    target = _resolve_jailed_path(rel_path, write_mode=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return ToolExecutionResult(
        success=True,
        observation=f"Wrote {len(content)} bytes to outputs/{target.name}",
        data={"path": f"outputs/{target.name}", "bytes": len(content)},
    )


def register_file_tools(registry: Any) -> None:
    registry.register(ToolDefinition(
        name="file_list",
        description="List files inside the sandboxed workspace directory.",
        parameters_schema={"type": "object", "properties": {"subpath": {"type": "string"}}},
        handler=_file_list,
    ))
    registry.register(ToolDefinition(
        name="file_read",
        description="Read text/CSV/Markdown/JSON files inside sandbox_data/files/.",
        parameters_schema={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        handler=_file_read,
    ))
    registry.register(ToolDefinition(
        name="pdf_extract",
        description="Extract structured text from a PDF file in sandbox_data/files/ using PyMuPDF.",
        parameters_schema={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        handler=_pdf_extract,
    ))
    registry.register(ToolDefinition(
        name="file_write",
        description="Write a summary or report file into sandbox_data/files/outputs/.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
        handler=_file_write,
    ))
