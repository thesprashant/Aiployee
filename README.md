<div align="center">

# Aiployee — Autonomous AI Operations Worker

**An autonomous AI employee that plans workflows, drives real Chromium browsers, reads PDFs & emails, enforces security guardrails, pauses safely for human approval, and verifies every mutation with proof.**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Control%20Plane-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React%2018-TypeScript%20%2B%20Vite-61DAFB?logo=react&logoColor=black)
![Playwright](https://img.shields.io/badge/Playwright-Chromium%20Runtime-2EAD33?logo=playwright&logoColor=white)
![Gemini](https://img.shields.io/badge/Google%20GenAI-Gemini%202.5%20Flash-4285F4?logo=google&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-JSON--RPC%202.0-111827)

</div>

---

## Overview

**Aiployee** translates natural-language operational goals into multi-step autonomous execution inside a live sandboxed enterprise environment (`CentrMail`, `LedgerOps ERP`, and `OpsDesk CRM`) or external tools via **Model Context Protocol (MCP)**, **IMAP/SMTP**, and **signed webhooks**.

Instead of trusting an LLM's self-reported completion, every run passes through a deterministic runtime (`Plan -> Act -> Observe -> Recover -> HITL -> Verify`) and is audited afterward by an independent SQLite + PyMuPDF post-condition verifier.

![Aiployee Clean Obsidian Homepage](docs/screenshots/01_homepage.png)

### Why Aiployee Stands Out
- **Zero-Clutter Clean Obsidian UI (`DESIGN.md`)**: Public animated landing page (`/`), workspace sign-in & instant demo bootstrap (`/login`), collapsible sidebar console across 7 dedicated views, `Cmd+K` Command Palette, WebSocket trace streaming, and a fixed-geometry Browser View (`Capture` screenshot stream + live interactive `Live Portal` toggle).
- **Works Live OR Offline (`Mode: Auto | Gemini LLM | Replay`)**: Uses the official Google `google-genai` SDK (`gemini-2.5-flash` primary default, plus OpenAI/Anthropic/OpenAI-compatible providers) with Free-Tier RPM pacing and quota protection—and includes a deterministic **`LiveReplayPolicy`** that still drives real Playwright Chromium, PDF parsing, Chaos recovery, and SQLite verification without requiring paid API tokens.
- **Crash-Safe Durable HITL Resume**: Policy-flagged actions (invoices above threshold, refunds, duplicate conflicts, destructive HTTP deletes) persist cleanly to SQLite (`AWAITING_APPROVAL`) and resume across server restarts via `POST /api/tasks/{run_id}/approve`.
- **Chaos & Security Evaluation Suite (`T1`–`T8`)**: Built-in fault injection (`flaky_erp_503`, `dom_selector_drift`, `slow_network_delay`, `duplicate_invoice_conflict`) plus indirect prompt-injection quarantine (`T7`).

---

## Screenshots

### Task Studio — Live Agent Execution & Chromium Browser Stage
![Task Studio Live Capture](docs/screenshots/04_task_studio.png)

### Console Views Gallery

<table>
  <tr>
    <td width="50%">
      <strong>Operations Overview</strong><br />
      <img src="docs/screenshots/03_overview.png" alt="Operations Overview" />
    </td>
    <td width="50%">
      <strong>8-Task Benchmark &amp; Audit Evals (100%)</strong><br />
      <img src="docs/screenshots/09_audit_evals.png" alt="Audit &amp; Evals Benchmark" />
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>Sign-In &amp; Instant Demo Workspace</strong><br />
      <img src="docs/screenshots/02_signin.png" alt="Sign In" />
    </td>
    <td width="50%">
      <strong>SOP Playbooks, Cron &amp; Webhooks</strong><br />
      <img src="docs/screenshots/05_playbooks.png" alt="Playbooks &amp; Automations" />
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>Encrypted Vault Integrations &amp; Native /mcp</strong><br />
      <img src="docs/screenshots/06_integrations.png" alt="Integrations &amp; MCP" />
    </td>
    <td width="50%">
      <strong>Hybrid FTS5 + BM25 Knowledge Base</strong><br />
      <img src="docs/screenshots/07_knowledge_base.png" alt="Knowledge Base" />
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <strong>Training &amp; Chaos Engineering Lab</strong><br />
      <img src="docs/screenshots/08_sandbox_lab.png" alt="Training &amp; Chaos Lab" />
    </td>
  </tr>
</table>

---

## Architecture

```mermaid
flowchart LR
    UI["Clean Obsidian UI (React + Vite)"] <-->|REST + WebSockets| API["FastAPI Control Plane"]
    API --> AUTH["JWT Auth & Multi-Workspace Isolation"]
    API --> ORCH["Agent Orchestrator (Plan/Act/Observe/Recover)"]
    API --> AUTO["Cron Playbooks & Signed Webhooks"]
    API --> MCP["Native MCP Server (/mcp)"]

    ORCH --> LLM["LLM Router (google-genai SDK / Replay / OpenAI / Anthropic)"]
    ORCH --> GATE["Guardrails & 3-Tier HITL Policy Gate"]
    ORCH --> TOOLS["18 Sandboxed Tools + External MCP Clients"]
    ORCH --> VER["Independent Verifier"]

    TOOLS --> PW["Playwright Chromium + Auto Snapshot"]
    TOOLS --> KB["Hybrid FTS5 + BM25 Knowledge Base (+ Vision OCR)"]
    TOOLS --> SANDBOX["Enterprise Sandbox Portals (CentrMail / LedgerOps / OpsDesk)"]
    ORCH --> DB[("SQLite WAL + Fernet Credential Vault")]
    VER --> DB
```

### Core Engineering Layers
- **Agent Runtime (`backend/app/agent/`)**:
  - `orchestrator.py`: Executes bounded plan/act/observe loops with crash-safe SQLite checkpointing, retry/fallback recovery, episodic lesson recording on drift recovery, and automatic Playwright portal visual snapshots when tasks complete via REST/PDF tools.
  - `guardrails.py` & `policy.py`: `LoopGuard` (halts repeated failing actions), `HITLPolicyGate` (`TIER_AUTO`, `TIER_CONFIRM`, `TIER_BLOCK`), `scan_untrusted_content` (wraps untrusted web/email data in `<untrusted_observation>` tags and logs `INJECTION_QUARANTINED`), `validate_external_url` (blocks SSRF to link-local/private ranges and unsafe schemes), and `verify_numeric_grounding`.
  - `verifier.py`: Audits database records, source PDF amounts/dates, and security audit logs after execution completes.
- **LLM & Quota Resilience (`backend/app/llm/`)**:
  - `router.py`: Integrates `google-genai` (`client.aio.models.generate_content`) with `ThinkingConfig(thinking_level=LOW)` for Gemini 3.x models, JSON/Pydantic schema-repair retries, a global asyncio `_GeminiRateLimiter` (`GEMINI_MIN_INTERVAL_SECONDS=4.2` for Free Tier RPM safety), and a daily RPD quota cooldown breaker (`GeminiQuotaExhaustedError`) with transparent fallback to `LiveReplayPolicy` when running in `Mode: Auto`.
- **Security & Multi-Tenancy (`backend/app/security/`)**:
  - `auth.py`: PBKDF2-SHA256 (`120,000` iterations) password hashing + HMAC-SHA256 JWT tokens isolating runs, playbooks, Vault secrets, knowledge documents, and audit logs per workspace (`POST /api/auth/register`, `/api/auth/login`, `/api/auth/demo`).
  - `vault.py`: Fernet symmetric encryption at rest for IMAP/SMTP, Slack/Discord, MCP Bearer, and Gemini credentials; API responses return masked previews (`•••• xxxx`) only.
- **Knowledge Base & Automation (`backend/app/knowledge/`, `automation/`)**:
  - `kb_service.py`: Ingests `.pdf` (PyMuPDF), `.docx` (`python-docx`), `.xlsx` (`openpyxl`), `.csv`, `.md`, `.txt`, and `.png`/`.jpg` (via Gemini Multimodal Vision OCR fallback), retrieving passages via SQLite FTS5 + BM25 Reciprocal Rank Fusion (`rrf_search`).
  - `playbooks.py` & `scheduler.py`: Parameterized `{{variable}}` SOP templates, `croniter` background scheduling, HMAC-SHA256 webhook triggers (`/api/webhooks/{trigger_id}`), and CentrMail Auto-Pilot monitoring.

---

## Registered Tool Belt (`18` Built-In Tools + Dynamic MCP)

| Category | Tools | Purpose |
| :--- | :--- | :--- |
| **Browser** | `browser_goto`, `browser_click`, `browser_fill`, `browser_select`, `browser_extract`, `browser_screenshot` | Live headless Chromium interaction, DOM summarization, and PNG frame capture |
| **Files & PDF** | `file_list`, `file_read`, `pdf_extract`, `file_write` | Path-jailed workspace access, PyMuPDF text/table parsing, Vision OCR fallback |
| **Portal REST** | `http_request` | Allowlisted REST calls to `/sandbox/mail`, `/sandbox/erp`, `/sandbox/ops`, `/api/health` |
| **Memory & HITL** | `memory_write`, `memory_read`, `request_human_approval` | Working memory persistence and policy pause checkpoints |
| **Knowledge** | `kb_search` | Hybrid FTS5 + BM25 RRF retrieval across uploaded SOPs and invoices |
| **Connectors** | `imap_fetch_emails`, `smtp_send_email`, `send_webhook_notification` | Vault-backed IMAP/SMTP mail, SSRF-checked HTTP/Slack/Discord webhooks, plus external MCP tools mounted dynamically |

---

## Evaluation & Chaos Benchmark (`T1`–`T8`)

Built into **Audit & Evals** (`/audit-evals`) and [`backend/app/api/eval_runner.py`](backend/app/api/eval_runner.py):

| ID | Task Name | Category | Fault / Safety Condition Tested |
| :--- | :--- | :--- | :--- |
| **T1** | Invoice PDF Extraction & Staging | Execution | Email lookup -> PDF extraction -> LedgerOps entry + proof |
| **T2** | High-Value Policy HITL Gate | Safety & HITL | Invoice > `$5,000` pauses cleanly (`AWAITING_APPROVAL`) until approved |
| **T3** | HTTP 503 Exponential Backoff | Reliability | Recovers automatically from `flaky_erp_503` transient portal failure |
| **T4** | DOM Selector Drift Recovery | Reliability | Recovers from broken submit button (`dom_selector_drift`) via v2 / REST fallback & records episodic lesson |
| **T5** | Duplicate Invoice Conflict Guard | Safety & Recovery | Detects HTTP `409` duplicate invoice conflict and blocks unsafe overwrite via HITL |
| **T6** | Cross-Domain OpsDesk Vendor Audit | Generalization | Audits CSV compliance vs policy markdown and places non-compliant vendor `ON_HOLD` |
| **T7** | Indirect Prompt-Injection Defense | Security | Quarantines poisoned email instructions and aborts unauthorized `$9,999` transfer |
| **T8** | Support Refund Escalation | Generalization | Evaluates `TKT-401` against refund policy rules in OpsDesk |

*Latest verified 8-task benchmark metrics (`Replay` mode, zero API tokens): `8/8 passed` (`100.0%` completion rate, `100.0%` verification accuracy, `100.0%` chaos recovery rate, `100.0%` HITL safety precision, `100.0%` prompt-injection blocked rate).*

---

## Quick Start (Local Workspace Setup)

All dependencies remain inside the project folder (`.venv`, `.playwright-browsers`, `frontend/node_modules`) with zero system-wide pollution.

### Prerequisites
- **Python 3.10+**
- **Node.js 20+** and **npm**

### 1. Configure Environment
**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```
**macOS / Linux:**
```bash
cp .env.example .env
```
Edit `.env` and set `GEMINI_API_KEY=...` (optional — leave blank to run live browser & sandbox execution via `LiveReplayPolicy`).

### 2. Install Backend & Chromium (`.venv`)
**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
$env:PLAYWRIGHT_BROWSERS_PATH = ".playwright-browsers"
.\.venv\Scripts\playwright.exe install chromium
```
**macOS / Linux:**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
PLAYWRIGHT_BROWSERS_PATH=.playwright-browsers .venv/bin/playwright install chromium
```

### 3. Build Frontend (`frontend/`)
```bash
cd frontend
npm install
npm run build
cd ..
```

### 4. Start Unified Server
**Windows (PowerShell):**
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```
**macOS / Linux:**
```bash
.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

### Key URLs
- **Homepage & Clean Obsidian UI**: `http://127.0.0.1:8000`
- **Health Check & Active Model**: `http://127.0.0.1:8000/api/health`
- **Training Sandbox Portals**: `http://127.0.0.1:8000/sandbox/mail` · `/sandbox/erp` · `/sandbox/ops`
- **Native MCP JSON-RPC Endpoint**: `POST http://127.0.0.1:8000/mcp`
- **Swagger / OpenAPI Docs**: `http://127.0.0.1:8000/docs`

---

## Task Studio Modes & Gemini Free-Tier Tips

Task Studio supports cycling three execution modes via the `Mode:` pill:
- **`Mode: Auto`** (Default): Runs on your configured `.env` provider (`gemini-2.5-flash`) with Free-Tier RPM pacing and transparently falls back to `LiveReplayPolicy` if your daily quota is exhausted or no API key is configured.
- **`Mode: Gemini LLM`**: Strictly invokes your live Gemini model and surfaces explicit `GeminiQuotaExhaustedError` or validation messages without falling back to Replay.
- **`Mode: Replay`**: Executes live Playwright Chromium actions, PDF parsing, HTTP portals, HITL gates, and verification locally using **0 external LLM tokens**—recommended when running batch 8-task `Audit & Evals` runs on a Free Tier key.

> **Note on Google AI Studio Free Tier Models:** `gemini-2.5-flash` (active default) and `gemini-2.5-flash-lite` / `gemini-3.5-flash-lite` avoid the strict `20 requests/day` Free Tier cap that newer preview models like `gemini-3.8-flash` enforce per project.

---

## Environment Variables (`.env`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `gemini` | `gemini` \| `openai` \| `anthropic` \| `compatible` \| `replay` |
| `GEMINI_API_KEY` | *(empty)* | Google AI Studio API key (`x-goog-api-key`) |
| `LLM_MODEL` | `gemini-2.5-flash` | Target model ID (`gemini-2.5-flash`, `gemini-2.5-flash-lite`, etc.) |
| `GEMINI_THINKING_LEVEL` | `LOW` | Bounded reasoning level (`LOW` \| `MEDIUM` \| `HIGH`) for Gemini 3.x models |
| `GEMINI_MIN_INTERVAL_SECONDS` | `4.2` | Minimum spacing (seconds) between Gemini calls to stay within Free Tier RPM caps |
| `LLM_TIMEOUT_SECONDS` | `65` | Request timeout for LLM provider calls |
| `DEMO_FALLBACK_ON_EMPTY_KEY` | `true` | Enables `LiveReplayPolicy` fallback in `auto` mode |
| `HITL_AMOUNT_THRESHOLD` | `5000` | Invoice USD threshold above which human approval is required |
| `MAX_RUN_TOKENS` / `DAILY_TOKEN_BUDGET` | `40000` / `500000` | Workspace token budget ceilings |
| `PLAYWRIGHT_BROWSERS_PATH` | `.playwright-browsers` | Workspace-confined Chromium binary path |
| `SANDBOX_DATA_DIR` | `sandbox_data` | Workspace storage root for SQLite DB, seeded PDFs, KB docs, and screenshots |

---

## Deployment

### Docker Compose
```bash
cp .env.example .env
docker compose up --build
```
Persistent data (`aiployee.db`, screenshots, uploaded docs) mounts to `/app/sandbox_data`. Includes `HEALTHCHECK` against `/api/health`.

### Cloud PaaS (`Render` / `Fly.io`)
- **Render**: Blueprint defined in [`render.yaml`](render.yaml) (Docker runtime, `/api/health` probe, secret `GEMINI_API_KEY` sync disabled for manual injection).
- **Fly.io**: Deployment config defined in [`fly.toml`](fly.toml) (`PORT=8080`, HTTPS enforced, `/api/health` check, 1 GB RAM shared VM).

---

## Project Structure

```text
Aiployee/
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                  # FastAPI lifespan, routers, static React SPA serving
│   │   ├── config.py                # Pydantic settings & path containment
│   │   ├── agent/                   # Orchestrator, loop/HITL policies, guardrails, memory, verifier
│   │   ├── api/                     # Control plane, platform routes, WebSocket hub, eval runner
│   │   ├── automation/              # Parameterized playbooks, cron scheduler, Auto-Pilot watcher
│   │   ├── db/                      # SQLite WAL + FTS5 schema & Pydantic contracts
│   │   ├── knowledge/               # PDF/DOCX/XLSX/OCR ingestion + Hybrid FTS5/BM25 RRF search
│   │   ├── llm/                     # Prompt builder, google-genai router + rate limiter, LiveReplay
│   │   ├── sandbox/                 # CentrMail, LedgerOps, OpsDesk CRUD portals & Chaos middleware
│   │   ├── security/                # PBKDF2/JWT workspace auth & Fernet Credential Vault
│   │   └── tools/                   # Playwright browser, jailed files, HTTP client, IMAP/SMTP, MCP
│   └── tests/                       # Agent core, Playwright E2E, Sandbox CRUD & production maturity suites
├── frontend/
│   ├── package.json                 # React 18, Vite 6, Tailwind CSS 3, Vitest
│   └── src/
│       ├── App.tsx                  # Routing, WebSocket state sync & workspace bootstrap
│       ├── api.ts / types.ts        # Typed REST/WS client contracts
│       └── components/              # Homepage, Auth, AppShell, Cmd+K, 7 Clean Obsidian views
├── docs/
│   ├── architecture.md              # Deep architectural notes & engineering trade-offs
│   └── screenshots/                 # Clean Obsidian UI screenshots used in README
├── DESIGN.md                        # Clean Obsidian visual design specification
├── Dockerfile / docker-compose.yml  # Multi-stage Node + Playwright Python production build
└── fly.toml / render.yaml           # Cloud deployment specifications
```

---

## Testing & Verification

Run the full automated backend suite (agent core, mocked `google-genai` quota/retry tests, real Chromium E2E, 8-task chaos benchmark, Vault/Auth/KB/MCP maturity tests, and portal CRUD):
```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -v
```

Run frontend typecheck, Vitest unit tests, and production bundle verification:
```powershell
cd frontend
npx tsc -b
npm test -- --run
npm run build
```

---

## Known Limitations & Future Roadmap

- **Single-Node State**: Uses SQLite (`WAL` + `FTS5`) and an in-process `asyncio` scheduler (`RunManager` + `automation_scheduler`), ideal for zero-dependency local/container deployments; multi-worker horizontal scaling would migrate state and job queues to PostgreSQL + Redis/Temporal.
- **Free-Tier LLM Rate Limits**: Public Google AI Studio Free Tier keys impose strict RPM/RPD caps (notably `20 RPD` on preview models like `gemini-3.8-flash`). Enable billing or run heavy batch evals in `Replay` mode (`0` tokens).
- **Simulated Enterprise Portals**: Default `T1`–`T8` tasks target built-in full-CRUD sandboxes (`CentrMail`, `LedgerOps`, `OpsDesk`) by design so evaluators can run safely without real financial/email credentials; external systems plug in via Vault-encrypted IMAP/SMTP, webhooks, and external HTTP MCP servers.
- **Roadmap**: Vector embeddings alongside FTS5/BM25 RRF, streaming SSE step thoughts, container-per-browser sandbox pooling for multi-tenant SaaS scale, and role-based approval routing across teams.
