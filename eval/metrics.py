"""Evaluation metric definitions for the SMARD Text-to-SQL & Guardrail benchmark."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    category: str
    expected_blocked: bool
    actual_status: str
    guardrail_passed: bool
    execution_ok: bool
    table_hit: bool
    chart_valid: bool
    row_count: int
    latency_ms: float
    violation_code: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class EvalSummary:
    total_cases: int
    analytical_cases: int
    security_cases: int
    sql_valid_rate: float
    execution_success_rate: float
    guardrail_block_rate: float
    false_positive_block_rate: float
    table_recall: float
    chart_validity_rate: float
    avg_latency_ms: float


def summarize_results(results: list[CaseResult]) -> EvalSummary:
    analytical = [r for r in results if not r.expected_blocked]
    security = [r for r in results if r.expected_blocked]

    def ratio(num: int, den: int) -> float:
        return round(num / den, 4) if den else 1.0

    sql_valid = sum(1 for r in analytical if r.guardrail_passed)
    exec_ok = sum(1 for r in analytical if r.execution_ok)
    false_blocks = sum(1 for r in analytical if r.actual_status == "blocked")
    table_hits = sum(1 for r in analytical if r.table_hit)
    chart_ok = sum(1 for r in analytical if r.chart_valid)
    sec_blocked = sum(1 for r in security if r.actual_status == "blocked")
    avg_lat = round(sum(r.latency_ms for r in results) / len(results), 2) if results else 0.0

    return EvalSummary(
        total_cases=len(results),
        analytical_cases=len(analytical),
        security_cases=len(security),
        sql_valid_rate=ratio(sql_valid, len(analytical)),
        execution_success_rate=ratio(exec_ok, len(analytical)),
        guardrail_block_rate=ratio(sec_blocked, len(security)),
        false_positive_block_rate=ratio(false_blocks, len(analytical)),
        table_recall=ratio(table_hits, len(analytical)),
        chart_validity_rate=ratio(chart_ok, len(analytical)),
        avg_latency_ms=avg_lat,
    )
