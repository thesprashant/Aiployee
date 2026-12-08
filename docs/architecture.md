# Architecture & Engineering Decisions (v2.0)

## 1. System Overview

Aiployee unifies a zero-clutter **Clean Obsidian React SPA (`DESIGN.md`)**, **FastAPI Control Plane**, **Multi-Workspace Auth & Encrypted Vault**, **Guardrails Engine**, **Hybrid FTS5 + BM25 Knowledge Base**, **Playwright Chromium Runtime**, **Native/External MCP**, **Cron Playbook Scheduler**, and an **Independent Post-Condition Verifier** inside a single portable container:

- **Control Plane UI (`frontend/src/`)**: Built directly from Google Stitch Clean Obsidian exports (`HomepageView` `/` -> `AuthView` `/login` -> `AppShell` hosting `Overview`, `Task Studio`, `Playbooks`, `Integrations & MCP`, `Knowledge Base`, `Training & Chaos Lab`, and `Audit & Evals`) with `Cmd+K` jump navigation and WebSocket streaming (`/ws/runs/{run_id}`).
- **Security & Governance (`backend/app/security/`, `guardrails.py`, `policy.py`)**:
  - `auth.py`: PBKDF2-SHA256 password hashing + HS256 JWT tokens isolating `runs`, `playbooks`, `integrations`, `knowledge_documents`, `audit_logs`, and `workspace_settings` per workspace (with 1-click Demo Workspace bootstrap `/api/auth/demo`).
  - `vault.py`: Fernet symmetric encryption at rest for IMAP/SMTP, Slack/Discord, MCP Bearer tokens, and API credentials; APIs expose `masked_preview` values only.
  - `guardrails.py`: Indirect prompt-injection sanitization (`<untrusted_observation>` tagging + `INJECTION_QUARANTINED` audit logs), numeric grounding cross-checks, and SSRF validation (`validate_external_url`).
  - `policy.py`: `LoopGuard` + 3-Tier Policy (`TIER_AUTO`, `TIER_CONFIRM`, `TIER_BLOCK`) enforcing HITL gates and workspace token/USD ceilings.
- **Agent Orchestrator (`backend/app/agent/orchestrator.py`)**: Async state machine supporting **crash-safe durable HITL resume** (`_resume_run_from_db` rehydrating SQLite steps & working memory after restarts), bounded exponential backoff retries, active episodic lesson injection, and token/cost accounting.
- **Knowledge & Connectors (`backend/app/knowledge/`, `tools/`)**:
  - `kb_service.py`: Multi-format parsing (`.pdf` PyMuPDF, `.docx` python-docx, `.xlsx` openpyxl, `.csv`, `.md`, `.png`/`.jpg` Gemini Vision OCR fallback) fused via **FTS5 + BM25 + Token Overlap Reciprocal Rank Fusion (`rrf_search`)**.
  - `integration_tool.py` & `mcp_tool.py`: Real IMAP/SMTP tools, HMAC-signed HTTP/Slack/Discord webhooks, external MCP client mounting, and Aiployee's native `POST /mcp` JSON-RPC endpoint.
- **Automation Engine (`backend/app/automation/`)**: Parameterized SOP Playbooks (`{{var}}`), async `15s` `croniter` scheduler, HMAC-verified inbound webhooks (`/api/webhooks/{trigger_id}`), and CentrMail Auto-Pilot watcher.
- **Training & Chaos Lab (`backend/app/sandbox/`)**: Full-CRUD `CentrMail`, `LedgerOps`, and `OpsDesk` portals with live Chaos fault injection (`flaky_erp_503`, `dom_selector_drift`, `slow_network_delay`, `duplicate_invoice_conflict`) and baseline reset.

---

## 2. Key Technical & Design Decisions

1. **Zero-Friction Default, Scale-Ready Modularity**: Running SQLite (`WAL` + `FTS5`) + in-process async scheduling/workers delivers 1-command local and Docker startup (`uvicorn` / `docker compose up`) without mandatory Redis, Qdrant, Postgres, or Temporal clusters—while keeping storage, auth, and tool abstractions cleanly decoupled.
2. **Independent Post-Condition Verification (`verifier.py`)**: Every task completion is audited directly against `aiployee.db`, PyMuPDF source documents, and guardrail `audit_logs` (`T7` injection blocking) rather than trusting LLM self-reports.
3. **Live-Execution Demo Replay (`replay.py`)**: When `GEMINI_API_KEY` is omitted, `LiveReplayPolicy` still executes authentic Playwright Chromium actions, PDF extraction, Knowledge retrieval, Chaos retries, and HITL pauses end-to-end.
4. **Progressive-Disclosure Clean Obsidian UX**: Moving Chaos switches & portal links into `Sandbox Lab`, consolidating presetted flows behind `/` in Task Studio, and replacing cluttered 3-column scrollboxes with a `42% / 58%` 2-pane split maintains executive clarity and low cognitive load.

---

## 3. Components, Models & Frameworks Used

- **Backend**: Python 3.10, FastAPI, Uvicorn, Pydantic v2, `google-genai` (with Free Tier RPM pacing and daily quota circuit-breaker), `aiosqlite` (SQLite WAL + FTS5 + busy timeout), `httpx`, `playwright` (Chromium with auto portal visual capture), `pymupdf`, `python-docx`, `openpyxl`, `cryptography` (Fernet), `croniter`, `pytest`, `pytest-asyncio`.
- **Frontend**: React 18, TypeScript, Vite 6, Tailwind CSS 3 (`DESIGN.md` Clean Obsidian tokens), Vitest, Testing Library.
- **LLM Support**: Google Gemini (`gemini-2.5-flash` primary default via official `google-genai` SDK + Multimodal Vision OCR, plus `gemini-2.5-flash-lite` / `gemini-3.x` thinking level support), OpenAI, Anthropic, and OpenAI-compatible/Ollama endpoints.
