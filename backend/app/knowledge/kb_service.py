"""Multi-format Knowledge Base (PDF/DOCX/XLSX/MD/Vision OCR) + Hybrid FTS5/BM25 RRF retrieval."""

from __future__ import annotations

import csv
import io
import json
import math
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import fitz
from docx import Document as DocxDocument
from google.genai import types as genai_types
from openpyxl import load_workbook

from backend.app.agent.guardrails import scan_untrusted_content
from backend.app.config import get_settings
from backend.app.db.database import get_db, is_fts5_available, log_audit_event
from backend.app.db.models import utc_now_iso
from backend.app.llm.router import call_gemini_generate
from backend.app.tools.registry import ToolContext, ToolDefinition, ToolExecutionResult


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]{2,}", (text or "").lower())]


def chunk_text(text: str, chunk_size: int = 750, overlap: int = 120) -> list[str]:
    cleaned = re.sub(r"\n{3,}", "\n\n", (text or "").strip())
    if not cleaned:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        if end < len(cleaned):
            split_at = cleaned.rfind("\n", start + chunk_size // 2, end)
            if split_at == -1:
                split_at = cleaned.rfind(" ", start + chunk_size // 2, end)
            if split_at > start:
                end = split_at
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return chunks


async def gemini_vision_ocr(image_bytes: bytes, mime_type: str = "image/png", context_hint: str = "document") -> str | None:
    """Invoke Gemini Multimodal Vision via standard rate-limited SDK to transcribe scanned docs or canvases."""
    settings = get_settings()
    if not settings.effective_api_key:
        return None

    model = settings.llm_model or "gemini-2.5-flash"
    contents = [
        genai_types.Part.from_text(
            text=(
                f"Transcribe all visible text, amounts, dates, vendor names, invoice IDs, "
                f"and table rows verbatim from this {context_hint}."
            )
        ),
        genai_types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
    ]
    try:
        text, _ = await call_gemini_generate(
            settings=settings,
            model=model,
            contents=contents,
            system_instruction=None,
            response_mime_type=None,
            temperature=0.0,
            max_output_tokens=2048,
        )
        return text or None
    except Exception:
        return None


async def extract_document_text(filename: str, content: bytes) -> tuple[str, str]:
    """Parse PDF, DOCX, XLSX/CSV, Markdown/TXT, or PNG/JPG images (with Gemini Vision OCR fallback)."""
    ext = Path(filename).suffix.lower()

    if ext == ".pdf":
        doc = fitz.open(stream=content, filetype="pdf")
        pages_text = [page.get_text("text") for page in doc]
        full = "\n".join(pages_text).strip()
        parser_name = "PDF"
        if len(full) < 25 and len(doc) > 0:
            # Scanned / image-only PDF -> render page 1 PNG and attempt Vision OCR
            pix = doc[0].get_pixmap(dpi=150)
            ocr_text = await gemini_vision_ocr(pix.tobytes("png"), "image/png", f"scanned PDF '{filename}'")
            if ocr_text:
                full = ocr_text
                parser_name = "OCR"
            else:
                full = (
                    f"[Scanned PDF '{filename}' rendered ({len(doc)} page(s)) — "
                    f"set GEMINI_API_KEY for automatic Vision OCR extraction.]"
                )
                parser_name = "OCR"
        doc.close()
        return full, parser_name

    if ext == ".docx":
        doc = DocxDocument(io.BytesIO(content))
        parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                row_vals = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_vals:
                    parts.append(" | ".join(row_vals))
        return "\n".join(parts), "DOCX"

    if ext in (".xlsx", ".xlsm"):
        wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        lines: list[str] = []
        for sheet in wb.worksheets:
            lines.append(f"[Sheet: {sheet.title}]")
            for row in sheet.iter_rows(values_only=True):
                vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if vals:
                    lines.append(" | ".join(vals))
        wb.close()
        return "\n".join(lines), "XLSX"

    if ext == ".csv":
        decoded = content.decode("utf-8", errors="replace")
        reader = csv.reader(io.StringIO(decoded))
        lines = [" | ".join(col.strip() for col in row if col.strip()) for row in reader if row]
        return "\n".join(lines), "CSV"

    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        mime = "image/png" if ext == ".png" else "image/jpeg"
        ocr_text = await gemini_vision_ocr(content, mime, f"image '{filename}'")
        if ocr_text:
            return ocr_text, "OCR"
        return (
            f"Image asset '{filename}' ({len(content)} bytes) stored for Vision OCR. "
            f"Configure GEMINI_API_KEY to transcribe visual contents automatically."
        ), "OCR"

    text = content.decode("utf-8", errors="replace")
    parser_name = "MD" if ext == ".md" else "TEXT"
    return text, parser_name


async def ingest_knowledge_document(
    *,
    workspace_id: str,
    filename: str,
    content: bytes,
    actor: str = "system",
    source_path: str = "",
) -> dict[str, Any]:
    """Parse, chunk, index into FTS5 + SQLite, and persist document metadata."""
    raw_text, parser_name = await extract_document_text(filename, content)
    scan = scan_untrusted_content(f"kb:{filename}", raw_text)
    chunks = chunk_text(scan.clean_text)
    if not chunks:
        chunks = [f"{filename} ({parser_name})"]

    doc_id = f"doc-{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()

    settings = get_settings()
    kb_dir = settings.files_dir / "kb" / workspace_id
    kb_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name
    dest = kb_dir / f"{doc_id}_{safe_name}"
    dest.write_bytes(content)

    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO knowledge_documents (
                id, workspace_id, filename, parser, chunk_count, file_size_bytes, storage_path, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (doc_id, workspace_id, safe_name, parser_name, len(chunks), len(content), str(dest), now, now),
        )
        for idx, chunk in enumerate(chunks):
            meta = {"filename": safe_name, "parser": parser_name, "chunk_index": idx, "source_path": source_path}
            cur = await db.execute(
                """
                INSERT INTO knowledge_chunks (doc_id, workspace_id, chunk_index, content, metadata_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (doc_id, workspace_id, idx, chunk, json.dumps(meta)),
            )
            chunk_row_id = cur.lastrowid
            if is_fts5_available():
                try:
                    await db.execute(
                        "INSERT INTO knowledge_chunks_fts (content, chunk_id, doc_id, workspace_id) VALUES (?, ?, ?, ?)",
                        (chunk, str(chunk_row_id), doc_id, workspace_id),
                    )
                except Exception:
                    pass
        await db.commit()

    await log_audit_event(
        actor=actor,
        portal="knowledge",
        action="KNOWLEDGE_DOCUMENT_INDEXED",
        entity_id=doc_id,
        details={"filename": safe_name, "parser": parser_name, "chunks": len(chunks)},
        workspace_id=workspace_id,
    )
    return {
        "id": doc_id,
        "workspace_id": workspace_id,
        "filename": safe_name,
        "parser": parser_name,
        "chunk_count": len(chunks),
        "file_size_bytes": len(content),
        "created_at": now,
        "updated_at": now,
    }


async def rrf_search(workspace_id: str, query: str, top_k: int = 5) -> list[dict[str, Any]]:
    """Hybrid FTS5 + BM25 + Token Overlap Reciprocal Rank Fusion (RRF) search."""
    q_tokens = _tokenize(query)
    if not q_tokens:
        return []

    async with get_db() as db:
        cur = await db.execute(
            """
            SELECT c.id AS chunk_id, c.doc_id, c.chunk_index, c.content, c.metadata_json,
                   d.filename, d.parser
            FROM knowledge_chunks c
            JOIN knowledge_documents d ON d.id = c.doc_id
            WHERE c.workspace_id = ?
            """,
            (workspace_id,),
        )
        rows = await cur.fetchall()
        if not rows:
            return []

        fts_ranks: dict[int, int] = {}
        if is_fts5_available():
            fts_query = " OR ".join(f'"{t}"' for t in q_tokens[:10])
            try:
                f_cur = await db.execute(
                    """
                    SELECT chunk_id, bm25(knowledge_chunks_fts) AS rank_score
                    FROM knowledge_chunks_fts
                    WHERE knowledge_chunks_fts MATCH ? AND workspace_id = ?
                    ORDER BY rank_score ASC
                    LIMIT 40
                    """,
                    (fts_query, workspace_id),
                )
                for rank_pos, f_row in enumerate(await f_cur.fetchall(), start=1):
                    fts_ranks[int(f_row["chunk_id"])] = rank_pos
            except Exception:
                fts_ranks = {}

    # Compute lightweight corpus BM25 + exact keyword coverage ranking in memory
    doc_freq: Counter[str] = Counter()
    parsed_docs: list[tuple[Any, list[str], Counter[str]]] = []
    for row in rows:
        toks = _tokenize(row["content"])
        tf = Counter(toks)
        for t in tf:
            doc_freq[t] += 1
        parsed_docs.append((row, toks, tf))

    n_docs = len(parsed_docs)
    avg_dl = sum(len(t) for _, t, _ in parsed_docs) / max(n_docs, 1)
    k1, b = 1.4, 0.75

    bm25_scored: list[tuple[int, float]] = []
    overlap_scored: list[tuple[int, float]] = []
    q_set = set(q_tokens)

    for row, toks, tf in parsed_docs:
        cid = int(row["chunk_id"])
        dl = len(toks) or 1
        bm25 = 0.0
        for qt in q_set:
            if qt not in tf:
                continue
            df = doc_freq[qt]
            idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
            freq = tf[qt]
            bm25 += idf * ((freq * (k1 + 1)) / (freq + k1 * (1 - b + b * dl / avg_dl)))
        phrase_bonus = 1.5 if query.strip().lower() in row["content"].lower() else 0.0
        overlap = len(q_set & set(tf.keys())) / len(q_set)
        bm25_scored.append((cid, bm25 + phrase_bonus))
        overlap_scored.append((cid, overlap + (0.25 if phrase_bonus else 0.0)))

    bm25_sorted = [cid for cid, sc in sorted(bm25_scored, key=lambda x: x[1], reverse=True) if sc > 0]
    bm25_ranks = {cid: idx for idx, cid in enumerate(bm25_sorted, start=1)}

    ov_sorted = [cid for cid, sc in sorted(overlap_scored, key=lambda x: x[1], reverse=True) if sc > 0]
    ov_ranks = {cid: idx for idx, cid in enumerate(ov_sorted, start=1)}

    row_by_cid = {int(r["chunk_id"]): r for r in rows}
    k_rrf = 60.0
    max_possible = (1 / (k_rrf + 1)) * (3 if fts_ranks else 2)

    fused: list[dict[str, Any]] = []
    candidate_ids = set(fts_ranks) | set(bm25_ranks) | set(ov_ranks)
    for cid in candidate_ids:
        score = 0.0
        if cid in fts_ranks:
            score += 1.0 / (k_rrf + fts_ranks[cid])
        if cid in bm25_ranks:
            score += 1.0 / (k_rrf + bm25_ranks[cid])
        if cid in ov_ranks:
            score += 1.0 / (k_rrf + ov_ranks[cid])
        norm_score = round(min(0.99, score / max_possible), 2)
        row = row_by_cid[cid]
        fused.append(
            {
                "chunk_id": cid,
                "doc_id": row["doc_id"],
                "filename": row["filename"],
                "parser": row["parser"],
                "chunk_index": row["chunk_index"],
                "content": row["content"],
                "rrf_score": norm_score,
            }
        )

    fused.sort(key=lambda item: item["rrf_score"], reverse=True)
    return fused[:top_k]


async def list_knowledge_documents(workspace_id: str) -> list[dict[str, Any]]:
    async with get_db() as db:
        cur = await db.execute(
            """
            SELECT id, workspace_id, filename, parser, chunk_count, file_size_bytes, created_at, updated_at
            FROM knowledge_documents
            WHERE workspace_id = ?
            ORDER BY updated_at DESC
            """,
            (workspace_id,),
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def get_document_chunks(workspace_id: str, doc_id: str) -> list[dict[str, Any]]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT id, chunk_index, content, metadata_json FROM knowledge_chunks WHERE doc_id = ? AND workspace_id = ? ORDER BY chunk_index ASC",
            (doc_id, workspace_id),
        )
        return [dict(r) for r in await cur.fetchall()]


async def delete_knowledge_document(workspace_id: str, doc_id: str) -> bool:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT storage_path, filename FROM knowledge_documents WHERE id = ? AND workspace_id = ?",
            (doc_id, workspace_id),
        )
        row = await cur.fetchone()
        if row is None:
            return False
        if is_fts5_available():
            try:
                await db.execute("DELETE FROM knowledge_chunks_fts WHERE doc_id = ? AND workspace_id = ?", (doc_id, workspace_id))
            except Exception:
                pass
        await db.execute("DELETE FROM knowledge_documents WHERE id = ? AND workspace_id = ?", (doc_id, workspace_id))
        await db.commit()
    try:
        if row["storage_path"]:
            Path(row["storage_path"]).unlink(missing_ok=True)
    except Exception:
        pass
    await log_audit_event(
        actor="operator",
        portal="knowledge",
        action="KNOWLEDGE_DOCUMENT_DELETED",
        entity_id=doc_id,
        details={"filename": row["filename"]},
        workspace_id=workspace_id,
    )
    return True


async def seed_default_knowledge(workspace_id: str = "ws-demo") -> None:
    """Ensure baseline SOP documents exist in Knowledge Base on first startup."""
    existing = await list_knowledge_documents(workspace_id)
    if existing:
        return

    settings = get_settings()
    policy_path = settings.files_dir / "company_policies.md"
    if policy_path.exists():
        await ingest_knowledge_document(
            workspace_id=workspace_id,
            filename="Finance_Approval_Policy_2026.md",
            content=policy_path.read_bytes(),
            actor="seed",
            source_path="company_policies.md",
        )

    csv_path = settings.files_dir / "vendor_compliance.csv"
    if csv_path.exists():
        await ingest_knowledge_document(
            workspace_id=workspace_id,
            filename="Vendor_Compliance_Registry.csv",
            content=csv_path.read_bytes(),
            actor="seed",
            source_path="vendor_compliance.csv",
        )

    sop_bytes = (
        "# Support Refund Escalation SOP\n\n"
        "Autonomous agents may stage vendor payouts up to $1,000.00 automatically. "
        "Any invoice exceeding $5,000.00 requires explicit HITL approval prior to ERP settlement.\n\n"
        "Customer refunds above $200.00 (such as TKT-401) must be escalated to ESCALATED status in OpsDesk "
        "and verified against SLA tier before settlement.\n"
    ).encode("utf-8")
    await ingest_knowledge_document(
        workspace_id=workspace_id,
        filename="Support_Refund_Escalation_SOP.md",
        content=sop_bytes,
        actor="seed",
    )


async def _kb_search_tool(ctx: ToolContext, args: dict[str, Any]) -> ToolExecutionResult:
    query = str(args.get("query", "")).strip()
    top_k = int(args.get("top_k", 4) or 4)
    if not query:
        return ToolExecutionResult(success=False, observation="Missing query parameter.", error_type="validation_error")

    hits = await rrf_search(ctx.workspace_id, query, top_k=top_k)
    if not hits:
        return ToolExecutionResult(success=True, observation=f"No matching Knowledge Base clauses for '{query}'.", data={"hits": []})
    lines = [
        f"[{idx + 1}] {h['filename']} (RRF={h['rrf_score']}): {h['content']}"
        for idx, h in enumerate(hits)
    ]
    return ToolExecutionResult(success=True, observation="\n\n".join(lines), data={"hits": hits})


def register_knowledge_tools(registry: Any) -> None:
    registry.register(
        ToolDefinition(
            name="kb_search",
            description="Search the workspace Knowledge Base (PDF, DOCX, XLSX, MD SOPs) via Hybrid FTS5 + BM25 RRF retrieval.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "top_k": {"type": "integer", "default": 4},
                },
                "required": ["query"],
            },
            handler=_kb_search_tool,
        )
    )
