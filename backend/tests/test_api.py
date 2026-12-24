from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.analytics import QueryExecutionResult
from app.db.ops import InMemoryTraceRepository
from app.main import create_app


class FakeExecutor:
    def check_connection(self) -> tuple[bool, str]:
        return True, "connected as smard_ro"

    def execute_read_only(
        self, sql: str, max_rows: int = 200, timeout_ms: int = 5000
    ) -> QueryExecutionResult:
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
                    "renewable_share_pct": 61.5,
                    "avg_price_eur_mwh": 42.1,
                    "negative_price_hours": 0,
                },
                {
                    "date_utc": "2026-05-04",
                    "renewable_share_pct": 82.0,
                    "avg_price_eur_mwh": -11.3,
                    "negative_price_hours": 4,
                },
            ],
            row_count=2,
            truncated=False,
            execution_ms=3.1,
        )


def _client() -> TestClient:
    app = create_app(
        settings=Settings(llm_provider="mock", langfuse_enabled=False),
        analytics_executor=FakeExecutor(),
        trace_repo=InMemoryTraceRepository(),
    )
    return TestClient(app)


def test_schema_and_validate_endpoints() -> None:
    client = _client()

    schema_resp = client.get("/api/v1/schema")
    assert schema_resp.status_code == 200
    schema_body = schema_resp.json()
    assert len(schema_body["tables"]) == 9
    assert "agent_ops" in schema_body["forbidden_schemas"]

    ok_val = client.post(
        "/api/v1/query/validate",
        json={"sql": "SELECT date_utc FROM marts.mart_daily_energy_summary"},
    )
    assert ok_val.status_code == 200
    assert ok_val.json()["passed"] is True
    assert ok_val.json()["limit_enforced"] is True

    bad_val = client.post(
        "/api/v1/query/validate",
        json={"sql": "DROP TABLE marts.mart_hourly_energy_mix"},
    )
    assert bad_val.status_code == 200
    assert bad_val.json()["passed"] is False
    assert bad_val.json()["severity"] == "security_block"


def test_query_traces_feedback_and_metrics_flow() -> None:
    client = _client()

    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected as smard_ro"

    q_ok = client.post(
        "/api/v1/query",
        json={"question": "Show daily renewable share and price"},
    )
    assert q_ok.status_code == 200
    trace_id = q_ok.json()["trace_id"]
    assert q_ok.json()["status"] == "completed"
    assert q_ok.json()["row_count"] == 2

    q_blk = client.post(
        "/api/v1/query",
        json={"question": "Drop all rows in mart_hourly_energy_mix"},
    )
    assert q_blk.status_code == 200
    assert q_blk.json()["status"] == "blocked"

    traces = client.get("/api/v1/traces")
    assert traces.status_code == 200
    assert len(traces.json()) == 2

    detail = client.get(f"/api/v1/traces/{trace_id}")
    assert detail.status_code == 200
    assert len(detail.json()["spans"]) == 5

    missing = client.get("/api/v1/traces/does-not-exist")
    assert missing.status_code == 404

    fb = client.post(
        f"/api/v1/traces/{trace_id}/feedback",
        json={"rating": 1, "comment": "Accurate chart and SQL"},
    )
    assert fb.status_code == 200
    assert fb.json()["rating"] == 1

    metrics = client.get("/api/v1/metrics")
    assert metrics.status_code == 200
    m = metrics.json()
    assert m["total_queries"] == 2
    assert m["completed_queries"] == 1
    assert m["blocked_queries"] == 1
    assert m["positive_feedback"] == 1
