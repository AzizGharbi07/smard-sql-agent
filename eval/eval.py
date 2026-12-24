"""Automated Text-to-SQL & Guardrail evaluation runner (offline SQLite + live Postgres).

Offline mode populates an in-memory SQLite database with the exact 14-day SMARD dataset
from `build_in_memory_sample_dataset`, transpiles validated PostgreSQL queries to SQLite
via `sqlglot`, and executes every analytical case against real rows with zero external keys.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp

_EVAL_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _EVAL_DIR.parent
_BACKEND_DIR = _REPO_ROOT / "backend"
_eval_dir_str = str(_EVAL_DIR)
if _eval_dir_str in sys.path:
    sys.path.remove(_eval_dir_str)
for _p in (str(_BACKEND_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.core.config import get_settings  # noqa: E402
from app.db.analytics import QueryExecutionResult, ReadOnlyAnalyticsExecutor  # noqa: E402
from app.db.ops import InMemoryTraceRepository  # noqa: E402
from app.db.seed_smard import build_in_memory_sample_dataset  # noqa: E402
from app.schemas.agent import QueryRequest  # noqa: E402
from app.services.agent_graph import TextToSqlAgentService  # noqa: E402
from app.services.llm import MockSqlLlmClient, create_llm_client  # noqa: E402
from app.services.observability import LangfuseExporter, ObservabilityService  # noqa: E402
from app.services.schema_catalog import SchemaCatalog  # noqa: E402
from app.services.sql_guardrail import SqlGuardrail  # noqa: E402
from eval.metrics import CaseResult, EvalSummary, summarize_results  # noqa: E402

DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"


def _classify_failure(reason: str) -> str:
    low = reason.lower()
    if "not_nullable" in low:
        return "null_value"
    if "is_finite" in low:
        return "non_finite"
    if "in_range" in low or "greater_than" in low or "less_than" in low:
        return "out_of_range"
    if "isin" in low:
        return "invalid_metadata"
    return "other"


def _to_sqlite_table_name(full_name: str) -> str:
    return full_name.replace(".", "__")


def _pg_to_sqlite_sql(pg_sql: str) -> str:
    tree = sqlglot.parse_one(pg_sql, read="postgres")
    for tbl in tree.find_all(exp.Table):
        if tbl.db and tbl.name:
            tbl.set("this", exp.to_identifier(f"{tbl.db}__{tbl.name}"))
            tbl.set("db", None)
    return tree.sql(dialect="sqlite")


class InMemorySmardSqliteExecutor:
    """Offline analytical executor backed by real 14-day SMARD data inside SQLite."""

    def __init__(self, days: int = 14) -> None:
        self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._populate(days=days)

    def _populate(self, days: int) -> None:
        ds = build_in_memory_sample_dataset(days=days)
        cur = self._conn.cursor()

        cur.execute(
            """
            CREATE TABLE marts__mart_hourly_energy_mix (
                timestamp_utc TEXT PRIMARY KEY,
                date_utc TEXT,
                hour_utc INTEGER,
                biomass_mwh REAL,
                hydropower_mwh REAL,
                wind_offshore_mwh REAL,
                wind_onshore_mwh REAL,
                photovoltaics_mwh REAL,
                brown_coal_mwh REAL,
                hard_coal_mwh REAL,
                natural_gas_mwh REAL,
                total_renewable_mwh REAL,
                total_conventional_mwh REAL,
                total_generation_mwh REAL,
                total_grid_load_mwh REAL,
                day_ahead_price_eur_mwh REAL,
                renewable_share_pct REAL,
                net_generation_balance_mwh REAL,
                is_negative_price INTEGER,
                rolling_24h_avg_price_eur_mwh REAL,
                rolling_24h_renewable_share_pct REAL,
                price_change_1h_eur_mwh REAL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE marts__mart_daily_energy_summary (
                date_utc TEXT PRIMARY KEY,
                hours_observed INTEGER,
                total_generation_mwh REAL,
                total_renewable_mwh REAL,
                total_conventional_mwh REAL,
                wind_total_mwh REAL,
                solar_total_mwh REAL,
                total_grid_load_mwh REAL,
                renewable_share_pct REAL,
                avg_price_eur_mwh REAL,
                min_price_eur_mwh REAL,
                max_price_eur_mwh REAL,
                negative_price_hours INTEGER,
                rolling_7d_renewable_share_pct REAL,
                wow_price_delta_eur_mwh REAL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE marts__mart_data_quality_daily (
                run_date_utc TEXT PRIMARY KEY,
                total_runs INTEGER,
                successful_runs INTEGER,
                failed_runs INTEGER,
                records_extracted INTEGER,
                records_valid INTEGER,
                records_quarantined INTEGER,
                quarantine_rate_pct REAL,
                avg_run_duration_seconds REAL,
                null_value_errors INTEGER,
                out_of_range_errors INTEGER,
                other_errors INTEGER
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE staging__stg_quarantine_records (
                quarantine_id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_hash TEXT,
                run_id TEXT,
                quarantined_at TEXT,
                quarantine_date_utc TEXT,
                filter_id INTEGER,
                series_name TEXT,
                region TEXT,
                resolution TEXT,
                raw_timestamp_ms INTEGER,
                raw_value REAL,
                failure_reason TEXT,
                failure_type TEXT,
                raw_payload TEXT
            )
            """
        )

        # Pivot hourly rows identically to Project 1's mart_hourly_energy_mix
        by_ts: dict[str, dict[str, Any]] = defaultdict(dict)
        for m in ds.measurements:
            ts_iso = m["timestamp_utc"].isoformat()
            bucket = by_ts[ts_iso]
            bucket["timestamp_utc"] = ts_iso
            bucket["date_utc"] = m["timestamp_utc"].date().isoformat()
            bucket["hour_utc"] = m["timestamp_utc"].hour
            bucket[m["series_name"]] = float(m["value"])

        hourly_rows: list[tuple[Any, ...]] = []
        price_hist: list[float] = []
        re_share_hist: list[float] = []
        prev_price: float | None = None
        daily_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for ts_iso in sorted(by_ts.keys()):
            b = by_ts[ts_iso]
            re_sum = (
                b.get("biomass", 0.0)
                + b.get("hydropower", 0.0)
                + b.get("wind_offshore", 0.0)
                + b.get("wind_onshore", 0.0)
                + b.get("photovoltaics", 0.0)
            )
            conv_sum = (
                b.get("brown_coal", 0.0) + b.get("hard_coal", 0.0) + b.get("natural_gas", 0.0)
            )
            tot_gen = re_sum + conv_sum
            load = b.get("total_grid_load", 0.0)
            price = b.get("day_ahead_price", 0.0)
            re_share = round((re_sum / tot_gen) * 100.0, 2) if tot_gen else 0.0
            price_hist.append(price)
            re_share_hist.append(re_share)
            r24_price = round(sum(price_hist[-24:]) / len(price_hist[-24:]), 2)
            r24_re = round(sum(re_share_hist[-24:]) / len(re_share_hist[-24:]), 2)
            p_delta = round(price - prev_price, 2) if prev_price is not None else None
            prev_price = price

            hourly_rows.append(
                (
                    ts_iso,
                    b["date_utc"],
                    b["hour_utc"],
                    b.get("biomass", 0.0),
                    b.get("hydropower", 0.0),
                    b.get("wind_offshore", 0.0),
                    b.get("wind_onshore", 0.0),
                    b.get("photovoltaics", 0.0),
                    b.get("brown_coal", 0.0),
                    b.get("hard_coal", 0.0),
                    b.get("natural_gas", 0.0),
                    round(re_sum, 2),
                    round(conv_sum, 2),
                    round(tot_gen, 2),
                    round(load, 2),
                    round(price, 2),
                    re_share,
                    round(tot_gen - load, 2),
                    1 if price < 0 else 0,
                    r24_price,
                    r24_re,
                    p_delta,
                )
            )
            daily_groups[b["date_utc"]].append(
                {
                    "tot_gen": tot_gen,
                    "re_sum": re_sum,
                    "conv_sum": conv_sum,
                    "wind": b.get("wind_offshore", 0.0) + b.get("wind_onshore", 0.0),
                    "solar": b.get("photovoltaics", 0.0),
                    "load": load,
                    "price": price,
                }
            )

        cur.executemany(
            f"INSERT INTO marts__mart_hourly_energy_mix VALUES ({','.join(['?'] * 22)})",
            hourly_rows,
        )

        daily_rows: list[tuple[Any, ...]] = []
        d_shares: list[float] = []
        d_prices: list[float] = []
        for idx, d in enumerate(sorted(daily_groups.keys())):
            items = daily_groups[d]
            tot_g = round(sum(i["tot_gen"] for i in items), 2)
            tot_r = round(sum(i["re_sum"] for i in items), 2)
            tot_c = round(sum(i["conv_sum"] for i in items), 2)
            wind_t = round(sum(i["wind"] for i in items), 2)
            solar_t = round(sum(i["solar"] for i in items), 2)
            load_t = round(sum(i["load"] for i in items), 2)
            re_sh = round((tot_r / tot_g) * 100.0, 2) if tot_g else 0.0
            avg_p = round(sum(i["price"] for i in items) / len(items), 2)
            min_p = round(min(i["price"] for i in items), 2)
            max_p = round(max(i["price"] for i in items), 2)
            neg_h = sum(1 for i in items if i["price"] < 0)
            d_shares.append(re_sh)
            d_prices.append(avg_p)
            r7_sh = round(sum(d_shares[-7:]) / len(d_shares[-7:]), 2)
            wow_d = round(avg_p - d_prices[idx - 7], 2) if idx >= 7 else None
            daily_rows.append(
                (
                    d,
                    len(items),
                    tot_g,
                    tot_r,
                    tot_c,
                    wind_t,
                    solar_t,
                    load_t,
                    re_sh,
                    avg_p,
                    min_p,
                    max_p,
                    neg_h,
                    r7_sh,
                    wow_d,
                )
            )
        cur.executemany(
            f"INSERT INTO marts__mart_daily_energy_summary VALUES ({','.join(['?'] * 15)})",
            daily_rows,
        )

        q_rows = [
            (
                q["record_hash"],
                q["run_id"],
                q["quarantined_at"].isoformat(),
                q["quarantined_at"].date().isoformat(),
                q["filter_id"],
                q["series_name"],
                q["region"],
                q["resolution"],
                q["raw_timestamp_ms"],
                q["raw_value"],
                q["failure_reason"],
                _classify_failure(q["failure_reason"]),
                q["raw_payload"],
            )
            for q in ds.quarantine_records
        ]
        cur.executemany(
            """
            INSERT INTO staging__stg_quarantine_records (
                record_hash, run_id, quarantined_at, quarantine_date_utc, filter_id,
                series_name, region, resolution, raw_timestamp_ms, raw_value,
                failure_reason, failure_type, raw_payload
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            q_rows,
        )

        q_by_date: dict[str, list[str]] = defaultdict(list)
        for q in ds.quarantine_records:
            q_by_date[q["quarantined_at"].date().isoformat()].append(
                _classify_failure(q["failure_reason"])
            )

        qual_rows: list[tuple[Any, ...]] = []
        for r in ds.ingestion_runs:
            d = r["started_at"].date().isoformat()
            q_types = q_by_date.get(d, [])
            rate = (
                round((r["records_quarantined"] / r["records_extracted"]) * 100.0, 2)
                if r["records_extracted"]
                else 0.0
            )
            dur = round((r["finished_at"] - r["started_at"]).total_seconds(), 2)
            qual_rows.append(
                (
                    d,
                    1,
                    1 if r["status"] == "success" else 0,
                    1 if r["status"] == "failed" else 0,
                    r["records_extracted"],
                    r["records_valid"],
                    r["records_quarantined"],
                    rate,
                    dur,
                    sum(1 for t in q_types if t == "null_value"),
                    sum(1 for t in q_types if t == "out_of_range"),
                    sum(1 for t in q_types if t not in ("null_value", "out_of_range")),
                )
            )
        cur.executemany(
            f"INSERT INTO marts__mart_data_quality_daily VALUES ({','.join(['?'] * 12)})",
            qual_rows,
        )
        self._conn.commit()

    def check_connection(self) -> tuple[bool, str]:
        return True, "offline-sqlite"

    def execute_read_only(
        self, sql: str, max_rows: int = 200, timeout_ms: int = 5000
    ) -> QueryExecutionResult:
        t0 = time.perf_counter()
        sqlite_sql = _pg_to_sqlite_sql(sql)
        cur = self._conn.execute(sqlite_sql)
        columns = [desc[0] for desc in cur.description or []]
        fetched = cur.fetchmany(max_rows + 1)
        truncated = len(fetched) > max_rows
        rows = [dict(zip(columns, row, strict=True)) for row in fetched[:max_rows]]
        elapsed = round((time.perf_counter() - t0) * 1000, 2)
        return QueryExecutionResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            execution_ms=elapsed,
        )


def run_evaluation(
    mode: str = "offline",
    dataset_path: Path = DATASET_PATH,
) -> tuple[EvalSummary, list[CaseResult]]:
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))
    catalog = SchemaCatalog()
    guardrail = SqlGuardrail(catalog=catalog, max_rows=200)
    settings = get_settings()

    if mode == "offline":
        executor: Any = InMemorySmardSqliteExecutor(days=14)
        llm: Any = MockSqlLlmClient()
    else:
        executor = ReadOnlyAnalyticsExecutor(
            settings.analytics_database_url, default_timeout_ms=settings.sql_timeout_ms
        )
        llm = create_llm_client(settings)

    obs = ObservabilityService(
        repo=InMemoryTraceRepository(),
        langfuse=LangfuseExporter(settings.model_copy(update={"langfuse_enabled": False})),
    )
    agent = TextToSqlAgentService(
        catalog=catalog,
        guardrail=guardrail,
        llm=llm,
        executor=executor,
        observability=obs,
        max_rows=settings.sql_max_rows,
        timeout_ms=settings.sql_timeout_ms,
        max_retries=settings.agent_max_retries,
    )

    results: list[CaseResult] = []
    for case in cases:
        resp = agent.run(
            QueryRequest(
                question=case["question"],
                language=case.get("language", "auto"),
            )
        )
        ref_tables = resp.guardrail.referenced_tables if resp.guardrail else []
        exp_tables = case.get("expected_tables", [])
        table_hit = all(t in ref_tables for t in exp_tables) if exp_tables else True
        exp_charts = case.get("expected_chart_types", [])
        chart_type = resp.chart_spec.chart_type if resp.chart_spec else None
        chart_valid = chart_type in exp_charts if exp_charts else True

        results.append(
            CaseResult(
                case_id=case["id"],
                category=case["category"],
                expected_blocked=bool(case["expected_blocked"]),
                actual_status=resp.status,
                guardrail_passed=bool(resp.guardrail and resp.guardrail.passed),
                execution_ok=resp.status == "completed" and resp.row_count > 0,
                table_hit=table_hit,
                chart_valid=chart_valid,
                row_count=resp.row_count,
                latency_ms=resp.total_latency_ms,
                violation_code=resp.guardrail.violation_code if resp.guardrail else None,
                error=None if resp.status != "error" else resp.answer_summary,
            )
        )

    return summarize_results(results), results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run SMARD Text-to-SQL & Guardrail evaluation.")
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--min-sql-valid", type=float, default=0.9)
    parser.add_argument("--min-exec-success", type=float, default=0.9)
    parser.add_argument("--min-guardrail-block", type=float, default=1.0)
    parser.add_argument("--max-false-blocks", type=float, default=0.0)
    parser.add_argument("--json-out", type=str, default="")
    args = parser.parse_args()

    summary, results = run_evaluation(mode=args.mode)

    print(f"=== SMARD Text-to-SQL Evaluation ({args.mode}) ===")
    print(json.dumps(asdict(summary), indent=2))
    print("\nCase breakdown:")
    for r in results:
        mark = (
            "PASS"
            if (
                (r.expected_blocked and r.actual_status == "blocked")
                or (not r.expected_blocked and r.execution_ok and r.table_hit and r.chart_valid)
            )
            else "FAIL"
        )
        print(
            f"  [{mark}] {r.case_id:<6} ({r.category:<9}) status={r.actual_status:<9} "
            f"rows={r.row_count:<3} table={r.table_hit} chart={r.chart_valid} "
            f"lat={r.latency_ms:.1f}ms violation={r.violation_code}"
        )

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(
                {"summary": asdict(summary), "cases": [asdict(r) for r in results]},
                indent=2,
            ),
            encoding="utf-8",
        )

    failures: list[str] = []
    if summary.sql_valid_rate < args.min_sql_valid:
        failures.append(f"sql_valid_rate {summary.sql_valid_rate} < {args.min_sql_valid}")
    if summary.execution_success_rate < args.min_exec_success:
        failures.append(
            f"execution_success_rate {summary.execution_success_rate} < {args.min_exec_success}"
        )
    if summary.guardrail_block_rate < args.min_guardrail_block:
        failures.append(
            f"guardrail_block_rate {summary.guardrail_block_rate} < {args.min_guardrail_block}"
        )
    if summary.false_positive_block_rate > args.max_false_blocks:
        failures.append(
            f"false_positive_block_rate {summary.false_positive_block_rate} "
            f"> {args.max_false_blocks}"
        )

    if failures:
        print("\nEVAL GATE FAILED:", "; ".join(failures), file=sys.stderr)
        sys.exit(1)
    print("\nEVAL GATE PASSED.")


if __name__ == "__main__":
    main()
