from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import health, query, schema
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.services.schema_catalog import SchemaCatalog
from app.services.sql_guardrail import SqlGuardrail

logger = structlog.get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level, cfg.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(
            "app_started",
            app_name=cfg.app_name,
            llm_provider=cfg.llm_provider,
            sql_max_rows=cfg.sql_max_rows,
            langfuse_enabled=cfg.langfuse_enabled,
        )
        yield
        logger.info("app_stopped", app_name=cfg.app_name)

    app = FastAPI(
        title="SMARD Guardrailed Text-to-SQL & Observability Agent",
        version="0.1.0",
        description=(
            "Safe, deterministic, and observable LangGraph Text-to-SQL agent "
            "connected to Project 1's German electricity (SMARD) PostgreSQL database."
        ),
        lifespan=lifespan,
    )
    catalog = SchemaCatalog()
    guardrail = SqlGuardrail(catalog=catalog, max_rows=cfg.sql_max_rows)
    app.state.settings = cfg
    app.state.catalog = catalog
    app.state.guardrail = guardrail

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    app.include_router(health.router)
    app.include_router(schema.router)
    app.include_router(query.router)
    return app


app = create_app()
