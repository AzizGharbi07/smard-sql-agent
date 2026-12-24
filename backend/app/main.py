from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import health, observability, query, schema
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.analytics import AnalyticsExecutor, ReadOnlyAnalyticsExecutor
from app.db.ops import OpsTraceRepository, TraceRepository
from app.services.agent_graph import TextToSqlAgentService
from app.services.llm import BaseSqlLlmClient, create_llm_client
from app.services.observability import LangfuseExporter, ObservabilityService
from app.services.schema_catalog import SchemaCatalog
from app.services.sql_guardrail import SqlGuardrail

logger = structlog.get_logger(__name__)


def create_app(
    settings: Settings | None = None,
    analytics_executor: AnalyticsExecutor | None = None,
    trace_repo: TraceRepository | None = None,
    llm_client: BaseSqlLlmClient | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application with injectable test doubles."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level, cfg.log_format)

    catalog = SchemaCatalog()
    guardrail = SqlGuardrail(catalog=catalog, max_rows=cfg.sql_max_rows)
    executor = analytics_executor or ReadOnlyAnalyticsExecutor(
        cfg.analytics_database_url, default_timeout_ms=cfg.sql_timeout_ms
    )
    repo = trace_repo or OpsTraceRepository(cfg.ops_database_url)
    llm = llm_client or create_llm_client(cfg)
    langfuse = LangfuseExporter(cfg)
    obs_service = ObservabilityService(repo=repo, langfuse=langfuse)
    agent_service = TextToSqlAgentService(
        catalog=catalog,
        guardrail=guardrail,
        llm=llm,
        executor=executor,
        observability=obs_service,
        max_rows=cfg.sql_max_rows,
        timeout_ms=cfg.sql_timeout_ms,
        max_retries=cfg.agent_max_retries,
    )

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
        if analytics_executor is None and hasattr(executor, "dispose"):
            executor.dispose()
        if trace_repo is None and hasattr(repo, "dispose"):
            repo.dispose()
        logger.info("app_stopped", app_name=cfg.app_name)

    app = FastAPI(
        title="SMARD Guardrailed Text-to-SQL & Observability Agent",
        version="1.0.0",
        description=(
            "Safe, deterministic, and observable LangGraph Text-to-SQL agent "
            "connected to Project 1's German electricity (SMARD) PostgreSQL database."
        ),
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.catalog = catalog
    app.state.guardrail = guardrail
    app.state.analytics_executor = executor
    app.state.observability = obs_service
    app.state.agent_service = agent_service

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
    app.include_router(observability.router)
    return app


app = create_app()
