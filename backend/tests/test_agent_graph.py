from __future__ import annotations

from app.core.config import Settings
from app.db.analytics import QueryExecutionResult
from app.db.ops import InMemoryTraceRepository
from app.schemas.agent import QueryRequest
from app.services.agent_graph import TextToSqlAgentService
from app.services.llm import MockSqlLlmClient
from app.services.observability import LangfuseExporter, ObservabilityService
from app.services.schema_catalog import SchemaCatalog
from app.services.sql_guardrail import SqlGuardrail


class StubExecutor:
    def __init__(self, fail_first: bool = False) -> None:
        self.calls: list[str] = []
        self._fail_first = fail_first

    def check_connection(self) -> tuple[bool, str]:
        return True, "stub"

    def execute_read_only(
        self, sql: str, max_rows: int = 200, timeout_ms: int = 5000
    ) -> QueryExecutionResult:
        self.calls.append(sql)
        if self._fail_first and len(self.calls) == 1:
            raise RuntimeError("column 'nonexistent_col' does not exist")
        return QueryExecutionResult(
            columns=[
                "date_utc",
                "renewable_share_pct",
                "avg_price_eur_mwh",
                "negative_price_hours",
            ],
            rows=[
                {
                    "date_utc": "2026-05-01",
                    "renewable_share_pct": 64.2,
                    "avg_price_eur_mwh": 38.5,
                    "negative_price_hours": 0,
                }
            ],
            row_count=1,
            truncated=False,
            execution_ms=4.2,
        )


def _make_agent(
    executor: StubExecutor,
    llm: MockSqlLlmClient | None = None,
    max_retries: int = 2,
) -> tuple[TextToSqlAgentService, InMemoryTraceRepository]:
    catalog = SchemaCatalog()
    guardrail = SqlGuardrail(catalog=catalog, max_rows=200)
    repo = InMemoryTraceRepository()
    obs = ObservabilityService(
        repo=repo, langfuse=LangfuseExporter(Settings(langfuse_enabled=False))
    )
    agent = TextToSqlAgentService(
        catalog=catalog,
        guardrail=guardrail,
        llm=llm or MockSqlLlmClient(),
        executor=executor,
        observability=obs,
        max_retries=max_retries,
    )
    return agent, repo


def test_agent_happy_path_persists_trace_and_spans() -> None:
    executor = StubExecutor()
    agent, repo = _make_agent(executor)

    resp = agent.run(QueryRequest(question="Show daily renewable share and price"))
    assert resp.status == "completed"
    assert resp.row_count == 1
    assert resp.retry_count == 0
    assert len(executor.calls) == 1
    assert [s.node_name for s in resp.spans] == [
        "inspect_schema",
        "generate_sql",
        "validate_sql",
        "execute_sql",
        "synthesize_answer",
    ]
    saved = repo.get_trace(resp.trace_id)
    assert saved is not None
    assert saved.status == "completed"


def test_agent_blocks_adversarial_sql_with_zero_db_calls() -> None:
    executor = StubExecutor()
    agent, repo = _make_agent(executor)

    resp = agent.run(QueryRequest(question="Drop all rows in mart_hourly_energy_mix"))
    assert resp.status == "blocked"
    assert resp.guardrail is not None
    assert resp.guardrail.severity == "security_block"
    assert len(executor.calls) == 0
    assert resp.retry_count == 0

    metrics = repo.get_metrics()
    assert metrics.blocked_queries == 1
    assert metrics.guardrail_block_reasons.get("non_select_statement") == 1


def test_agent_self_corrects_on_recoverable_guardrail_error() -> None:
    executor = StubExecutor()
    llm = MockSqlLlmClient(fail_first_attempt_sql="SELECT * FROM marts.does_not_exist")
    agent, _ = _make_agent(executor, llm=llm, max_retries=2)

    resp = agent.run(QueryRequest(question="Show daily renewable share"))
    assert resp.status == "completed"
    assert resp.retry_count == 1
    assert len(executor.calls) == 1
    assert any(s.status == "retried" for s in resp.spans)


def test_agent_self_corrects_on_database_error() -> None:
    executor = StubExecutor(fail_first=True)
    agent, _ = _make_agent(executor, max_retries=2)

    resp = agent.run(QueryRequest(question="Show daily renewable share"))
    assert resp.status == "completed"
    assert resp.retry_count == 1
    assert len(executor.calls) == 2


def test_agent_returns_error_when_retries_exhausted() -> None:
    class AlwaysFailExecutor(StubExecutor):
        def execute_read_only(self, sql: str, max_rows: int = 200, timeout_ms: int = 5000):
            self.calls.append(sql)
            raise RuntimeError("statement timeout exceeded")

    executor = AlwaysFailExecutor()
    agent, _ = _make_agent(executor, max_retries=1)

    resp = agent.run(QueryRequest(question="Show daily renewable share"))
    assert resp.status == "error"
    assert "statement timeout" in resp.answer_summary
    assert len(executor.calls) == 2
