import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.seed_smard import build_in_memory_sample_dataset
from app.main import create_app


def test_settings_defaults_are_safe() -> None:
    cfg = Settings(
        llm_provider="mock",
        langfuse_enabled=False,
    )
    assert cfg.sql_max_rows == 200
    assert cfg.sql_timeout_ms == 5000
    assert cfg.agent_max_retries == 2
    assert "smard_ro" in cfg.analytics_database_url
    assert "agent_ops_app" in cfg.ops_database_url


def test_settings_reject_openai_without_api_key() -> None:
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        Settings(llm_provider="openai", openai_api_key="")


def test_settings_reject_langfuse_without_keys() -> None:
    with pytest.raises(ValueError, match="LANGFUSE_PUBLIC_KEY"):
        Settings(langfuse_enabled=True, langfuse_public_key="", langfuse_secret_key="")


def test_settings_reject_out_of_bounds_limits() -> None:
    with pytest.raises(ValueError):
        Settings(sql_max_rows=5000)
    with pytest.raises(ValueError):
        Settings(sql_timeout_ms=100)


def test_seed_dataset_is_deterministic_with_negative_prices() -> None:
    ds1 = build_in_memory_sample_dataset(days=14)
    ds2 = build_in_memory_sample_dataset(days=14)
    assert len(ds1.ingestion_runs) == 14
    assert len(ds1.measurements) == 14 * 24 * 10
    assert len(ds1.quarantine_records) == 12
    assert ds1.quarantine_records[0]["record_hash"] == ds2.quarantine_records[0]["record_hash"]

    prices = [m["value"] for m in ds1.measurements if m["series_name"] == "day_ahead_price"]
    assert any(p < 0 for p in prices), "Expected authentic negative DE-LU day-ahead prices"
    assert any(r["status"] == "failed" for r in ds1.ingestion_runs)


def test_health_endpoint_sets_request_id() -> None:
    from app.db.ops import InMemoryTraceRepository

    app = create_app(
        Settings(llm_provider="mock", langfuse_enabled=False),
        trace_repo=InMemoryTraceRepository(),
    )
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["read_only_mode"] is True
    assert "X-Request-ID" in resp.headers
