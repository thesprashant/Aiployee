"""Shared pytest fixtures providing isolated sandbox SQLite/files and live uvicorn server."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from pathlib import Path
from typing import Iterator

import pytest
import pytest_asyncio
import uvicorn

from backend.app.config import ROOT_DIR, get_settings
from backend.app.db.database import init_db
from backend.app.main import create_app
from backend.app.sandbox import reset_chaos, seed_sandbox


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest_asyncio.fixture
async def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate sandbox_data SQLite & files per test inside tmp_path."""
    sandbox_dir = tmp_path / "sandbox_data"
    monkeypatch.setenv("SANDBOX_DATA_DIR", str(sandbox_dir))
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(ROOT_DIR / ".playwright-browsers"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("DEMO_FALLBACK_ON_EMPTY_KEY", "true")
    get_settings.cache_clear()
    reset_chaos()
    await init_db()
    await seed_sandbox(force=True)
    app = create_app()
    from backend.app.agent.orchestrator import run_manager
    run_manager.asgi_app = app
    yield app
    await run_manager.shutdown()
    reset_chaos()
    get_settings.cache_clear()


@pytest.fixture
def live_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Start an ephemeral real Uvicorn server on localhost for Playwright E2E tests."""
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    sandbox_dir = tmp_path / "live_sandbox_data"

    monkeypatch.setenv("SANDBOX_DATA_DIR", str(sandbox_dir))
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(ROOT_DIR / ".playwright-browsers"))
    monkeypatch.setenv("PORT", str(port))
    monkeypatch.setenv("BASE_URL", base_url)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("DEMO_FALLBACK_ON_EMPTY_KEY", "true")
    get_settings.cache_clear()
    reset_chaos()

    app = create_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Wait until /api/health responds
    import urllib.request

    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1.5) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.15)
    else:
        raise RuntimeError("Live uvicorn test server failed to start within 15s")

    yield base_url

    server.should_exit = True
    thread.join(timeout=5.0)
    reset_chaos()
    get_settings.cache_clear()
