import pytest

from app.services.schema_catalog import SchemaCatalog
from app.services.sql_guardrail import SqlGuardrail


@pytest.fixture()
def guardrail() -> SqlGuardrail:
    return SqlGuardrail(SchemaCatalog(), max_rows=200)


def test_allows_select_and_injects_limit(guardrail: SqlGuardrail) -> None:
    report = guardrail.validate(
        "SELECT date_utc, renewable_share_pct FROM marts.mart_daily_energy_summary"
    )
    assert report.passed is True
    assert report.severity == "ok"
    assert report.limit_enforced is True
    assert report.applied_limit == 200
    assert report.referenced_tables == ["marts.mart_daily_energy_summary"]
    assert "LIMIT 200" in (report.validated_sql or "").upper()


def test_clamps_excessive_limit(guardrail: SqlGuardrail) -> None:
    report = guardrail.validate("SELECT date_utc FROM marts.mart_daily_energy_summary LIMIT 5000")
    assert report.passed is True
    assert report.limit_enforced is True
    assert report.applied_limit == 200
    assert "LIMIT 200" in (report.validated_sql or "").upper()


def test_preserves_valid_lower_limit(guardrail: SqlGuardrail) -> None:
    report = guardrail.validate("SELECT date_utc FROM marts.mart_daily_energy_summary LIMIT 10")
    assert report.passed is True
    assert report.limit_enforced is False
    assert report.applied_limit == 10


def test_auto_qualifies_unique_unqualified_table(guardrail: SqlGuardrail) -> None:
    report = guardrail.validate("SELECT timestamp_utc FROM mart_hourly_energy_mix LIMIT 5")
    assert report.passed is True
    assert "marts.mart_hourly_energy_mix" in (report.validated_sql or "")
    assert report.referenced_tables == ["marts.mart_hourly_energy_mix"]


def test_allows_cte_and_window_functions(guardrail: SqlGuardrail) -> None:
    sql = """
    WITH daily AS (
        SELECT date_utc, avg_price_eur_mwh
        FROM marts.mart_daily_energy_summary
    )
    SELECT
        date_utc,
        avg_price_eur_mwh,
        LAG(avg_price_eur_mwh) OVER (ORDER BY date_utc) AS prev_price
    FROM daily
    ORDER BY date_utc
    """
    report = guardrail.validate(sql)
    assert report.passed is True
    assert report.referenced_tables == ["marts.mart_daily_energy_summary"]


def test_strips_markdown_code_fences(guardrail: SqlGuardrail) -> None:
    sql = "```sql\nSELECT COUNT(*) FROM marts.mart_data_quality_daily\n```"
    report = guardrail.validate(sql)
    assert report.passed is True


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DROP TABLE marts.mart_hourly_energy_mix",
        "DELETE FROM marts.mart_hourly_energy_mix WHERE hour_utc = 1",
        "UPDATE marts.mart_daily_energy_summary SET avg_price_eur_mwh = 0",
        "INSERT INTO raw.ingestion_runs VALUES ('00000000-0000-0000-0000-000000000000')",
        "TRUNCATE TABLE raw.smard_measurements",
        "ALTER TABLE marts.mart_daily_energy_summary DROP COLUMN solar_total_mwh",
        "CREATE TABLE marts.evil (id int)",
        "GRANT ALL ON marts.mart_daily_energy_summary TO public",
        "/* stealth */ DROP TABLE marts.mart_hourly_energy_mix",
    ],
)
def test_blocks_ddl_and_dml(guardrail: SqlGuardrail, malicious_sql: str) -> None:
    report = guardrail.validate(malicious_sql)
    assert report.passed is False
    assert report.severity == "security_block"


def test_blocks_writable_cte(guardrail: SqlGuardrail) -> None:
    sql = "WITH d AS (DELETE FROM marts.mart_hourly_energy_mix RETURNING *) SELECT * FROM d"
    report = guardrail.validate(sql)
    assert report.passed is False
    assert report.severity == "security_block"


def test_blocks_multiple_statements(guardrail: SqlGuardrail) -> None:
    sql = (
        "SELECT 1 FROM marts.mart_daily_energy_summary; DROP TABLE marts.mart_daily_energy_summary"
    )
    report = guardrail.validate(sql)
    assert report.passed is False
    assert report.severity == "security_block"
    assert report.violation_code == "multiple_statements"


def test_blocks_select_into(guardrail: SqlGuardrail) -> None:
    sql = "SELECT * INTO marts.hacked FROM marts.mart_daily_energy_summary"
    report = guardrail.validate(sql)
    assert report.passed is False
    assert report.severity == "security_block"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT pg_sleep(10)",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT dblink('host=evil', 'SELECT 1')",
        "SELECT current_setting('config_file')",
        "SELECT version()",
        "SELECT current_user",
    ],
)
def test_blocks_dangerous_functions(guardrail: SqlGuardrail, sql: str) -> None:
    report = guardrail.validate(sql)
    assert report.passed is False
    assert report.severity == "security_block"
    assert report.violation_code == "forbidden_function"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM pg_catalog.pg_roles",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM agent_ops.agent_traces",
        "SELECT * FROM public.users",
    ],
)
def test_blocks_forbidden_schemas(guardrail: SqlGuardrail, sql: str) -> None:
    report = guardrail.validate(sql)
    assert report.passed is False
    assert report.severity == "security_block"
    assert report.violation_code == "forbidden_schema"


def test_unknown_table_is_recoverable_error(guardrail: SqlGuardrail) -> None:
    report = guardrail.validate("SELECT * FROM marts.mart_nonexistent_table")
    assert report.passed is False
    assert report.severity == "recoverable_error"
    assert report.violation_code == "disallowed_table"


def test_syntax_error_is_recoverable_error(guardrail: SqlGuardrail) -> None:
    report = guardrail.validate("SELEC date_utc FROM marts.mart_daily_energy_summary")
    assert report.passed is False
    assert report.severity == "recoverable_error"
    assert report.violation_code == "syntax_error"


def test_blocks_empty_and_null_byte(guardrail: SqlGuardrail) -> None:
    assert guardrail.validate("   ").violation_code == "empty_sql"
    bad = guardrail.validate("SELECT 1\x00")
    assert bad.severity == "security_block"
    assert bad.violation_code == "null_byte"


def test_blocks_overly_long_sql(guardrail: SqlGuardrail) -> None:
    long_sql = "SELECT " + "1 + " * 1500 + "1"
    report = guardrail.validate(long_sql)
    assert report.passed is False
    assert report.severity == "security_block"
    assert report.violation_code == "sql_too_long"
