"""Application configuration with workspace-confined defaults."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any
from pydantic_settings import BaseSettings, SettingsConfigDict

# Workspace root: .../Aiployee
ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Aiployee – Autonomous AI Employee"
    llm_provider: str = "gemini"  # gemini | openai | anthropic | compatible | replay
    gemini_api_key: str = ""
    llm_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"
    llm_base_url: str = ""
    gemini_thinking_level: str = "LOW"  # LOW | MEDIUM | HIGH for Gemini 3.x thinking models
    gemini_min_interval_seconds: float = 4.2  # Free-tier RPM pacing (~14 RPM ceiling)
    llm_timeout_seconds: float = 65.0
    demo_fallback_on_empty_key: bool = True

    hitl_amount_threshold: float = 5000.0
    hitl_refund_threshold: float = 200.0
    max_agent_steps: int = 20
    action_retry_limit: int = 2

    # Production security, budgets & automation defaults
    auth_secret_key: str = ""
    vault_secret_key: str = ""
    allow_public_web: bool = True
    max_run_tokens: int = 40000
    daily_token_budget: int = 500000
    hitl_auto_approve_cap_usd: float = 5000.0
    cost_per_1k_tokens_usd: float = 0.00035
    scheduler_interval_seconds: float = 15.0

    playwright_browsers_path: str = ".playwright-browsers"
    sandbox_data_dir: str = "sandbox_data"
    port: int = 8000
    base_url: str = "http://127.0.0.1:8000"

    def model_post_init(self, __context: Any) -> None:
        if self.base_url == "http://127.0.0.1:8000" and self.port != 8000:
            self.base_url = f"http://127.0.0.1:{self.port}"

    @property
    def effective_api_key(self) -> str:
        if self.llm_provider.lower() == "gemini":
            return (self.gemini_api_key or self.llm_api_key).strip()
        return (self.llm_api_key or self.gemini_api_key).strip()

    @property
    def effective_provider_mode(self) -> str:
        provider = self.llm_provider.strip().lower()
        if provider == "replay":
            return "replay"
        if not self.effective_api_key and self.demo_fallback_on_empty_key:
            return "replay"
        return provider

    @property
    def resolved_browsers_dir(self) -> Path:
        p = Path(self.playwright_browsers_path)
        return p if p.is_absolute() else (ROOT_DIR / p).resolve()

    @property
    def resolved_sandbox_dir(self) -> Path:
        p = Path(self.sandbox_data_dir)
        return p if p.is_absolute() else (ROOT_DIR / p).resolve()

    @property
    def files_dir(self) -> Path:
        return self.resolved_sandbox_dir / "files"

    @property
    def runtime_dir(self) -> Path:
        return self.resolved_sandbox_dir / "runtime"

    @property
    def screenshots_dir(self) -> Path:
        return self.runtime_dir / "screenshots"

    @property
    def db_path(self) -> Path:
        return self.runtime_dir / "aiployee.db"

    @property
    def frontend_dist_dir(self) -> Path:
        return ROOT_DIR / "frontend" / "dist"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    # Confine Playwright browsers strictly inside workspace unless overridden
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(settings.resolved_browsers_dir)
    settings.files_dir.mkdir(parents=True, exist_ok=True)
    (settings.files_dir / "invoices").mkdir(parents=True, exist_ok=True)
    (settings.files_dir / "uploads").mkdir(parents=True, exist_ok=True)
    (settings.files_dir / "downloads").mkdir(parents=True, exist_ok=True)
    (settings.files_dir / "outputs").mkdir(parents=True, exist_ok=True)
    settings.runtime_dir.mkdir(parents=True, exist_ok=True)
    settings.screenshots_dir.mkdir(parents=True, exist_ok=True)
    return settings
