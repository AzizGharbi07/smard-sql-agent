"""Read-only PostgreSQL analytics executor enforcing transaction & timeout sandboxes."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


@dataclass(frozen=True)
class QueryExecutionResult:
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool
    execution_ms: float


class AnalyticsExecutor(Protocol):
    """Protocol implemented by Postgres read-only executor and offline test/eval adapters."""

    def execute_read_only(
        self, sql: str, max_rows: int = 200, timeout_ms: int = 5000
    ) -> QueryExecutionResult: ...

    def check_connection(self) -> tuple[bool, str]: ...


def _to_json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


class ReadOnlyAnalyticsExecutor:
    """Executes validated SQL strictly as `smard_ro` inside a READ ONLY transaction."""

    def __init__(self, database_url: str, default_timeout_ms: int = 5000) -> None:
        self._engine: Engine = create_engine(
            database_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
        )
        self._default_timeout_ms = default_timeout_ms

    def dispose(self) -> None:
        self._engine.dispose()

    def check_connection(self) -> tuple[bool, str]:
        try:
            with self._engine.connect() as conn:
                role = conn.execute(text("SELECT current_user")).scalar_one()
                return True, f"connected as {role}"
        except Exception as exc:  # pragma: no cover - requires live DB failure
            return False, str(exc)

    def execute_read_only(
        self, sql: str, max_rows: int = 200, timeout_ms: int | None = None
    ) -> QueryExecutionResult:
        effective_timeout = max(100, min(int(timeout_ms or self._default_timeout_ms), 30000))
        start = time.perf_counter()

        with self._engine.connect() as conn:
            trans = conn.begin()
            try:
                conn.execute(text("SET LOCAL TRANSACTION READ ONLY"))
                conn.execute(text(f"SET LOCAL statement_timeout = '{effective_timeout}ms'"))
                conn.execute(text("SET LOCAL search_path = marts, staging"))

                result = conn.execute(text(sql))
                columns = list(result.keys())
                raw_rows = result.fetchmany(max_rows + 1)
                truncated = len(raw_rows) > max_rows
                trimmed = raw_rows[:max_rows]

                rows = [
                    {col: _to_json_safe(val) for col, val in zip(columns, row, strict=True)}
                    for row in trimmed
                ]
            finally:
                trans.rollback()

        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return QueryExecutionResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            execution_ms=elapsed_ms,
        )
