"""Thread- and async-safe Chaos fault injection manager for the sandbox suite."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from contextvars import ContextVar
import threading
from typing import Any, AsyncIterator

from backend.app.db.models import ChaosConfig

_RUN_ID_CTX: ContextVar[str | None] = ContextVar("sandbox_chaos_run_id", default=None)

CHAOS_FIELDS = frozenset(
    {
        "flaky_erp_503",
        "dom_selector_drift",
        "slow_network_delay",
        "duplicate_invoice_conflict",
    }
)


class ChaosManager:
    """Manages global chaos toggles, per-run overrides, and one-shot fault triggers."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._global_state = ChaosConfig()
        self._run_overrides: dict[str, ChaosConfig] = {}
        self._active_run_id: str | None = None
        self._flaky_armed: dict[str, bool] = {"global": False}

    def _resolve_run_id(self, run_id: str | None = None) -> str | None:
        return run_id or _RUN_ID_CTX.get() or self._active_run_id

    def get_state(self, run_id: str | None = None) -> ChaosConfig:
        """Return effective ChaosConfig resolving per-run overrides over global toggles."""
        with self._lock:
            effective_run_id = self._resolve_run_id(run_id)
            if effective_run_id and effective_run_id in self._run_overrides:
                return self._run_overrides[effective_run_id].model_copy()
            return self._global_state.model_copy()

    def set_state(
        self,
        state: ChaosConfig | dict[str, Any] | None = None,
        *,
        run_id: str | None = None,
        **kwargs: Any,
    ) -> ChaosConfig:
        """Update global chaos state or a specific run's override configuration."""
        updates: dict[str, Any] = {}
        is_explicit_dict = False

        if isinstance(state, ChaosConfig):
            updates.update(state.model_dump())
        elif isinstance(state, dict):
            updates.update(state)
            is_explicit_dict = True
        elif state is not None:
            raise TypeError(f"Unsupported chaos state type: {type(state)!r}")

        if kwargs:
            updates.update(kwargs)
            is_explicit_dict = True

        filtered = {k: bool(v) for k, v in updates.items() if k in CHAOS_FIELDS}

        with self._lock:
            if run_id:
                base = self._run_overrides.get(run_id, self._global_state).model_dump()
                prev_flaky = bool(base.get("flaky_erp_503", False))
                new_cfg = ChaosConfig(**{**base, **filtered})
                self._run_overrides[run_id] = new_cfg
                if new_cfg.flaky_erp_503 and (
                    not prev_flaky or (is_explicit_dict and filtered.get("flaky_erp_503"))
                ):
                    self._flaky_armed[run_id] = True
                elif not new_cfg.flaky_erp_503:
                    self._flaky_armed[run_id] = False
                return new_cfg.model_copy()

            base = self._global_state.model_dump()
            prev_flaky = bool(base.get("flaky_erp_503", False))
            new_cfg = ChaosConfig(**{**base, **filtered})
            self._global_state = new_cfg
            if new_cfg.flaky_erp_503 and (
                not prev_flaky or (is_explicit_dict and filtered.get("flaky_erp_503"))
            ):
                self._flaky_armed["global"] = True
            elif not new_cfg.flaky_erp_503:
                self._flaky_armed["global"] = False
            return new_cfg.model_copy()

    def activate_run_overrides(
        self,
        run_id: str,
        overrides: dict[str, bool] | ChaosConfig | None = None,
    ) -> ChaosConfig:
        """Register and activate per-run chaos overrides for an executing agent run."""
        with self._lock:
            self._active_run_id = run_id
            base = self._global_state.model_dump()
            if isinstance(overrides, ChaosConfig):
                merged = {**base, **overrides.model_dump()}
            elif isinstance(overrides, dict):
                merged = {
                    **base,
                    **{k: bool(v) for k, v in overrides.items() if k in CHAOS_FIELDS},
                }
            else:
                merged = base
            cfg = ChaosConfig(**merged)
            self._run_overrides[run_id] = cfg
            self._flaky_armed[run_id] = bool(cfg.flaky_erp_503)
            return cfg.model_copy()

    def clear_run_overrides(self, run_id: str) -> None:
        """Remove per-run overrides and clear active run scope if matching."""
        with self._lock:
            self._run_overrides.pop(run_id, None)
            self._flaky_armed.pop(run_id, None)
            if self._active_run_id == run_id:
                self._active_run_id = None

    def arm_flaky_503(self, run_id: str | None = None) -> None:
        """Explicitly re-arm the one-shot 503 fault for global or run scope."""
        with self._lock:
            key = run_id or "global"
            self._flaky_armed[key] = True

    def consume_flaky_503_once(self, run_id: str | None = None) -> bool:
        """Return True on the first ERP POST while flaky_erp_503 is active, then disarm."""
        with self._lock:
            effective_run_id = self._resolve_run_id(run_id)
            if effective_run_id and effective_run_id in self._run_overrides:
                cfg = self._run_overrides[effective_run_id]
                key = effective_run_id
            else:
                cfg = self._global_state
                key = "global"

            if not cfg.flaky_erp_503:
                return False

            if self._flaky_armed.get(key, False):
                self._flaky_armed[key] = False
                return True
            return False

    def reset(self) -> ChaosConfig:
        """Reset all global chaos flags, per-run overrides, and one-shot triggers."""
        with self._lock:
            self._global_state = ChaosConfig()
            self._run_overrides.clear()
            self._active_run_id = None
            self._flaky_armed = {"global": False}
            return self._global_state.model_copy()


chaos_manager = ChaosManager()


def get_chaos_state(run_id: str | None = None) -> ChaosConfig:
    """Return the effective ChaosConfig (per-run overrides layered over global state)."""
    return chaos_manager.get_state(run_id=run_id)


def set_chaos_state(
    state: ChaosConfig | dict[str, Any] | None = None,
    *,
    run_id: str | None = None,
    **kwargs: Any,
) -> ChaosConfig:
    """Update global or per-run ChaosConfig toggles."""
    return chaos_manager.set_state(state, run_id=run_id, **kwargs)


def activate_run_chaos(
    run_id: str,
    overrides: dict[str, bool] | ChaosConfig | None = None,
) -> ChaosConfig:
    """Activate per-run chaos overrides for the specified run."""
    return chaos_manager.activate_run_overrides(run_id, overrides)


def clear_run_chaos(run_id: str) -> None:
    """Clear per-run chaos overrides for the specified run."""
    chaos_manager.clear_run_overrides(run_id)


def consume_flaky_503_once(run_id: str | None = None) -> bool:
    """Consume and return True once if flaky_erp_503 should fail this ERP POST."""
    return chaos_manager.consume_flaky_503_once(run_id=run_id)


def reset_chaos() -> ChaosConfig:
    """Reset all chaos flags to baseline disabled state."""
    return chaos_manager.reset()


async def apply_network_delay(
    run_id: str | None = None,
    delay_seconds: float = 1.2,
) -> float:
    """Sleep for `delay_seconds` if slow_network_delay chaos flag is active."""
    if get_chaos_state(run_id=run_id).slow_network_delay:
        await asyncio.sleep(delay_seconds)
        return delay_seconds
    return 0.0


@asynccontextmanager
async def run_chaos_context(
    run_id: str,
    overrides: dict[str, bool] | ChaosConfig | None = None,
) -> AsyncIterator[ChaosConfig]:
    """Async context manager binding per-run chaos overrides cleanly."""
    cfg = activate_run_chaos(run_id, overrides)
    token = _RUN_ID_CTX.set(run_id)
    try:
        yield cfg
    finally:
        _RUN_ID_CTX.reset(token)
        clear_run_chaos(run_id)
