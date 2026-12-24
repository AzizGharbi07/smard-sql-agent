"""Live PostgreSQL 16 integration tests (run in CI with Postgres service container)."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.db.analytics import ReadOnlyAnalyticsExecutor
from app.db.ops import OpsTraceRepository
from app.db.seed_smard import seed_postgres
from app.schemas.agent import QueryRequest
from app.services.agent_graph import TextToSqlAgentService
from app.services.llm import MockSqlLlmClient
from app.services.observability import LangfuseExporter, ObservabilityService
from app.services.schema_catalog import SchemaCatalog
from app.services.sql_guardrail import SqlGuardrail

pytestmark = pytest.mark.integration


def _urls() -> tuple[str, str, str]:
    admin = os.environ.get(
        "ADMIN_DATABASE_URL",
        "postgresql+psycopg://smard_app:smard_dev_password@localhost:5432/smard_elt",
    )
    ro = os.environ.get(
        "ANALYTICS_DATABASE_URL",
        "postgresql+psycopg://smard_ro:smard_ro_password@localhost:5432/smard_elt",
    )
    ops = os.environ.get(
        "OPS_DATABASE_URL",
        "postgresql+psycopg://agent_ops_app:agent_ops_password@localhost:5432/smard_elt",
    )
    return admin, ro, ops


def test_seed_is_idempotent() -> None:
    admin_url, _, _ = _urls()
    first = seed_postgres(admin_url, days=14)
    second = seed_postgres(admin_url, days=14)
    assert first == second
    assert first["mart_hourly_rows"] == 14 * 24
    assert first["mart_daily_rows"] == 14
    assert first["quarantine_records"] == 12


def test_smard_ro_cannot_write_or_access_agent_ops() -> None:
    admin_url, ro_url, _ = _urls()
    seed_postgres(admin_url, days=14)
    engine = create_engine(ro_url)
    try:
        with engine.connect() as conn:
            for forbidden in (
                "DELETE FROM marts.mart_hourly_energy_mix",
                "DROP TABLE marts.mart_daily_energy_summary",
                "SELECT * FROM agent_ops.agent_traces",
            ):
                with pytest.raises(SQLAlchemyError):
                    conn.execute(text(forbidden))
                    conn.rollback()
                conn.rollback()
    finally:
        engine.dispose()


def test_statement_timeout_aborts_slow_query() -> None:
    _, ro_url, _ = _urls()
    executor = ReadOnlyAnalyticsExecutor(ro_url, default_timeout_ms=200)
    try:
        with pytest.raises(SQLAlchemyError):
            executor.execute_read_only("SELECT pg_sleep(2)", max_rows=1, timeout_ms=200)
    finally:
        executor.dispose()


def test_end_to_end_agent_with_live_postgres_and_ops_persistence() -> None:
    admin_url, ro_url, ops_url = _urls()
    seed_postgres(admin_url, days=14)

    catalog = SchemaCatalog()
    guardrail = SqlGuardrail(catalog=catalog, max_rows=200)
    executor = ReadOnlyAnalyticsExecutor(ro_url, default_timeout_ms=5000)
    repo = OpsTraceRepository(ops_url)
    obs = ObservabilityService(
        repo=repo, langfuse=LangfuseExporter(Settings(langfuse_enabled=False))
    )
    agent = TextToSqlAgentService(
        catalog=catalog,
        guardrail=guardrail,
        llm=MockSqlLlmClient(),
        executor=executor,
        observability=obs,
    )
    try:
        resp = agent.run(QueryRequest(question="Which hours had negative day-ahead prices?"))
        assert resp.status == "completed"
        assert resp.row_count > 0

        stored = repo.get_trace(resp.trace_id)
        assert stored is not None
        assert len(stored.spans) == 5

        blocked = agent.run(QueryRequest(question="Drop all rows in mart_hourly_energy_mix"))
        assert blocked.status == "blocked"
    finally:
        executor.dispose()
        repo.dispose()
