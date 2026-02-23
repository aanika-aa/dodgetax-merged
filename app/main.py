"""DodgeTax — FastAPI application entry point.

Merges Mahmoud's modular async architecture with aanika's 17 enterprise
compliance features into a single production-ready API.
"""

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import v1_router
from app.config import settings

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
DATA_DIR = BASE_DIR / "data"


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

def setup_logging() -> None:
    log_format = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper()),
        format=log_format,
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Background rule refresh
# ---------------------------------------------------------------------------

async def _rule_refresh_loop(interval_hours: int) -> None:
    """Background loop that periodically refreshes exemption rules."""
    from app.services.rule_refresh import run_pipeline

    interval_seconds = interval_hours * 3600
    logger.info(
        f"Rule refresh enabled: running every {interval_hours}h ({interval_seconds}s)"
    )

    while True:
        try:
            logger.info("Starting scheduled rule refresh")
            report = await run_pipeline()
            logger.info(
                f"Rule refresh complete: {report.states_processed} states processed, "
                f"+{report.total_added} added, ~{report.total_updated} updated"
            )
        except Exception:
            logger.exception("Rule refresh failed")

        await asyncio.sleep(interval_seconds)


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info(f"Starting {settings.app_name} v3.0 (env={settings.app_env})")

    # Start background rule refresh task if configured
    refresh_task = None
    if settings.rule_refresh_interval_hours > 0:
        refresh_task = asyncio.create_task(
            _rule_refresh_loop(settings.rule_refresh_interval_hours)
        )
        logger.info(
            f"Background rule refresh task started "
            f"(interval: {settings.rule_refresh_interval_hours}h)"
        )

    yield

    # Cancel background task on shutdown
    if refresh_task and not refresh_task.done():
        refresh_task.cancel()
        try:
            await refresh_task
        except asyncio.CancelledError:
            logger.info("Rule refresh task cancelled")


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        version="3.0.0",
        description=(
            "Vehicle tax exemption discovery & optimization API — "
            "17 enterprise compliance features, 50-state coverage, "
            "immutable audit ledger, AI-powered rule refresh."
        ),
        lifespan=lifespan,
    )

    # CORS
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # V1 API routes
    application.include_router(v1_router, prefix="/api/v1")

    # -----------------------------------------------------------------------
    # Health
    # -----------------------------------------------------------------------
    @application.get("/health")
    async def health():
        return {
            "status": "ok",
            "service": settings.app_name,
            "version": "3.0.0",
            "features": [
                "traceability_graph",
                "regulatory_hierarchy",
                "conflict_resolution",
                "compliance_modes",
                "litigation_risk",
                "immutable_audit_ledger",
                "sunset_enforcement",
                "simulation_sandbox",
                "document_sufficiency",
                "audit_export",
                "drift_monitoring",
                "override_logging",
                "cross_state_reciprocity",
                "multi_jurisdiction",
                "position_memo",
                "safe_harbor",
                "self_audit",
            ],
        }

    # -----------------------------------------------------------------------
    # Frontend dashboard
    # -----------------------------------------------------------------------
    @application.get("/", response_class=HTMLResponse)
    async def root():
        index_path = FRONTEND_DIR / "index.html"
        if index_path.exists():
            return HTMLResponse(content=index_path.read_text())
        return HTMLResponse(
            content=(
                "<h1>DodgeTax API v3.0</h1>"
                "<p>API docs at <a href='/docs'>/docs</a></p>"
                "<p>Frontend not found — place index.html in <code>frontend/</code>.</p>"
            )
        )

    return application


app = create_app()
