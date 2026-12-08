"""Sandboxed enterprise portal suite (CentrMail, LedgerOps ERP, OpsDesk, Chaos, Seeder)."""

from __future__ import annotations

from fastapi import APIRouter

from backend.app.sandbox.chaos import (
    ChaosManager,
    activate_run_chaos,
    apply_network_delay,
    chaos_manager,
    clear_run_chaos,
    consume_flaky_503_once,
    get_chaos_state,
    reset_chaos,
    run_chaos_context,
    set_chaos_state,
)
from backend.app.sandbox.erp_app import erp_router
from backend.app.sandbox.mail_app import mail_router
from backend.app.sandbox.ops_app import ops_router
from backend.app.sandbox.seed_data import generate_invoice_pdf_bytes, seed_sandbox

sandbox_router = APIRouter()
sandbox_router.include_router(mail_router)
sandbox_router.include_router(erp_router)
sandbox_router.include_router(ops_router)

__all__ = [
    "sandbox_router",
    "mail_router",
    "erp_router",
    "ops_router",
    "seed_sandbox",
    "generate_invoice_pdf_bytes",
    "ChaosManager",
    "chaos_manager",
    "get_chaos_state",
    "set_chaos_state",
    "activate_run_chaos",
    "clear_run_chaos",
    "consume_flaky_503_once",
    "apply_network_delay",
    "reset_chaos",
    "run_chaos_context",
]
