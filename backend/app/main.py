"""FastAPI application entry point serving Control Plane API, Platform APIs, MCP, WebSockets, Sandboxes, and React SPA."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.app.agent.orchestrator import run_manager
from backend.app.api.platform_routes import platform_router
from backend.app.api.routes import api_router
from backend.app.api.ws import ws_router
from backend.app.automation.playbooks import seed_default_playbooks
from backend.app.automation.scheduler import automation_scheduler
from backend.app.config import get_settings
from backend.app.db.database import init_db
from backend.app.knowledge.kb_service import seed_default_knowledge
from backend.app.sandbox import sandbox_router, seed_sandbox
from backend.app.security.auth import ensure_demo_workspace
from backend.app.tools.mcp_tool import mcp_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings()
    await init_db()
    await seed_sandbox(force=False)
    await ensure_demo_workspace()
    await seed_default_knowledge("ws-demo")
    await seed_default_playbooks("ws-demo")
    run_manager.asgi_app = app
    automation_scheduler.start()
    try:
        yield
    finally:
        await automation_scheduler.stop()
        await run_manager.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="2.0.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)
    app.include_router(platform_router)
    app.include_router(ws_router)
    app.include_router(sandbox_router)
    app.include_router(mcp_router)

    dist_dir = settings.frontend_dist_dir
    if (dist_dir / "assets").exists():
        app.mount("/assets", StaticFiles(directory=str(dist_dir / "assets")), name="frontend-assets")

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        if full_path.startswith(("api/", "ws/", "sandbox/", "mcp")):
            raise HTTPException(status_code=404, detail="Endpoint not found")
        index_file = dist_dir / "index.html"
        if index_file.exists():
            candidate = (dist_dir / full_path).resolve()
            if full_path and dist_dir.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(index_file)
        return {
            "app": settings.app_name,
            "message": "Frontend build not found yet. Run 'cd frontend && npm run build' or access /docs and /sandbox/mail.",
        }

    return app


app = create_app()
