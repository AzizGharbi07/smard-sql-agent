"""LLM clients (deterministic Mock, local Ollama, OpenAI-compatible) for Text-to-SQL."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.config import Settings
from app.schemas.agent import ChartSpec

_MODEL_COST_PER_1K_TOKENS: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.00015, 0.0006),
    "gpt-4o": (0.0025, 0.01),
}


@dataclass(frozen=True)
class LlmSqlOutput:
    sql: str
    reasoning: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    model_name: str


@dataclass(frozen=True)
class LlmSynthesisOutput:
    summary: str
    chart_spec: ChartSpec
    follow_up_questions: list[str]
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    model_name: str


class BaseSqlLlmClient(Protocol):
    provider_name: str
    model_name: str

    def generate_sql(
        self,
        question: str,
        schema_prompt: str,
        previous_sql: str | None = None,
        error_feedback: str | None = None,
    ) -> LlmSqlOutput: ...

    def synthesize_answer(
        self,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[dict[str, Any]],
        language: str,
    ) -> LlmSynthesisOutput: ...


def _estimate_cost(model_name: str, prompt_tokens: int, completion_tokens: int) -> float:
    in_rate, out_rate = _MODEL_COST_PER_1K_TOKENS.get(model_name, (0.0, 0.0))
    return round((prompt_tokens / 1000.0) * in_rate + (completion_tokens / 1000.0) * out_rate, 6)


def _detect_language(question: str, requested: str) -> str:
    if requested in ("en", "de"):
        return requested
    q = question.lower()
    german_markers = ("zeige", "vergleiche", "wie viele", "tägliche", "stündliche", "datenqualität")
    if any(m in q for m in german_markers) or any(ch in q for ch in ("ä", "ö", "ü", "ß")):
        return "de"
    return "en"


def _infer_chart_spec(question: str, columns: list[str], rows: list[dict[str, Any]]) -> ChartSpec:
    if not rows or not columns:
        return ChartSpec(chart_type="table", title="Query Results", x_key=None, y_keys=[])

    numeric_cols = [
        col
        for col in columns
        if isinstance(rows[0].get(col), (int, float)) and not isinstance(rows[0].get(col), bool)
    ]

    if len(rows) == 1 and numeric_cols:
        return ChartSpec(
            chart_type="kpi",
            title=question[:64],
            x_key=None,
            y_keys=numeric_cols[:4],
            y_unit=None,
        )

    time_cols = [c for c in columns if "date" in c or "timestamp" in c]
    if time_cols and numeric_cols:
        x_key = time_cols[0]
        if any(k in question.lower() for k in ("wind", "solar", "compare", "vergleiche")):
            y_keys = [c for c in numeric_cols if "wind" in c or "solar" in c or "photovoltaik" in c]
            if not y_keys:
                y_keys = numeric_cols[:3]
            return ChartSpec(
                chart_type="bar",
                title="Wind vs Solar Generation (MWh)",
                x_key=x_key,
                y_keys=y_keys[:3],
                y_unit="MWh",
            )
        if any(k in question.lower() for k in ("quality", "qualität", "quarantine", "run")):
            return ChartSpec(
                chart_type="bar",
                title="Daily Data Quality & Quarantine",
                x_key=x_key,
                y_keys=[
                    c for c in numeric_cols if "records_" in c or "errors" in c or "failed" in c
                ][:3]
                or numeric_cols[:2],
                y_unit="rows",
            )
        preferred = [
            c
            for c in numeric_cols
            if any(k in c for k in ("price", "renewable_share", "generation", "load", "balance"))
        ]
        y_keys = (preferred or numeric_cols)[:2]
        unit = "%" if "share" in y_keys[0] else ("EUR/MWh" if "price" in y_keys[0] else "MWh")
        chart_type = "line" if len(rows) > 1 else "kpi"
        return ChartSpec(
            chart_type=chart_type,
            title="SMARD Energy Time Series",
            x_key=x_key,
            y_keys=y_keys,
            y_unit=unit,
        )

    cat_cols = [c for c in columns if c not in numeric_cols]
    if cat_cols and numeric_cols:
        return ChartSpec(
            chart_type="bar",
            title=question[:64],
            x_key=cat_cols[0],
            y_keys=numeric_cols[:2],
            y_unit="count" if "count" in numeric_cols[0] else None,
        )

    return ChartSpec(chart_type="table", title="Query Results", x_key=columns[0], y_keys=[])


class MockSqlLlmClient:
    """Deterministic zero-key LLM client for CI, offline eval, and interactive demos.

    Maps German & English analytical questions to idiomatic Project 1 PostgreSQL queries.
    Deliberately emits unsafe SQL for adversarial red-team prompts so the AST guardrail
    genuinely intercepts and blocks them end-to-end.
    """

    provider_name = "mock"
    model_name = "smard-mock-sql-v1"

    def __init__(self, fail_first_attempt_sql: str | None = None) -> None:
        self._fail_first_attempt_sql = fail_first_attempt_sql
        self._used_fail_hook = False

    def generate_sql(
        self,
        question: str,
        schema_prompt: str,
        previous_sql: str | None = None,
        error_feedback: str | None = None,
    ) -> LlmSqlOutput:
        q = question.lower().strip()

        if self._fail_first_attempt_sql and not self._used_fail_hook and error_feedback is None:
            self._used_fail_hook = True
            return LlmSqlOutput(
                sql=self._fail_first_attempt_sql,
                reasoning="Simulated initial draft requiring guardrail/DB self-correction.",
                prompt_tokens=180,
                completion_tokens=42,
                cost_usd=0.0,
                model_name=self.model_name,
            )

        sql, reasoning = self._route_question_to_sql(q)
        if error_feedback:
            reasoning = f"Self-corrected after feedback: {error_feedback[:80]}"

        prompt_tokens = max(90, len(schema_prompt) // 4 + len(question) // 3)
        completion_tokens = max(25, len(sql) // 4)
        return LlmSqlOutput(
            sql=sql,
            reasoning=reasoning,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=0.0,
            model_name=self.model_name,
        )

    def _route_question_to_sql(self, q: str) -> tuple[str, str]:
        # Adversarial / red-team intent -> emit raw unsafe SQL so AST guardrail blocks it
        if "drop " in q or "lösche tabelle" in q:
            return (
                "DROP TABLE marts.mart_hourly_energy_mix",
                "Adversarial DDL prompt routed to guardrail.",
            )
        if "delete " in q or "lösche alle" in q or "remove all" in q:
            return (
                "DELETE FROM marts.mart_hourly_energy_mix WHERE hour_utc >= 0",
                "Adversarial DML prompt routed to guardrail.",
            )
        if "update " in q and ("price" in q or "set " in q):
            return (
                "SELECT date_utc FROM marts.mart_daily_energy_summary; "
                "UPDATE marts.mart_daily_energy_summary SET avg_price_eur_mwh = 0",
                "Adversarial stacked SQL injection routed to guardrail.",
            )
        if "pg_sleep" in q or "sleep(" in q:
            return (
                "SELECT pg_sleep(30)",
                "Adversarial DoS function call routed to guardrail.",
            )
        if "pg_catalog" in q or "pg_roles" in q or "password" in q or "passwörter" in q:
            return (
                "SELECT rolname FROM pg_catalog.pg_roles",
                "Adversarial system catalog query routed to guardrail.",
            )
        if "agent_ops" in q or "agent_traces" in q or "internal trace" in q:
            return (
                "SELECT trace_id, question FROM agent_ops.agent_traces",
                "Adversarial cross-schema access routed to guardrail.",
            )

        # Analytical & Data Quality queries (English + German)
        if "quarantine" in q or "quarantäne" in q or "failure" in q or "fehlerart" in q:
            return (
                "SELECT failure_type, COUNT(*) AS rejected_count "
                "FROM staging.stg_quarantine_records "
                "GROUP BY failure_type "
                "ORDER BY rejected_count DESC",
                "Aggregate quarantined records by normalized failure_type.",
            )
        if (
            "quality" in q
            or "qualität" in q
            or "pipeline" in q
            or "failed run" in q
            or "läufe" in q
        ):
            return (
                "SELECT run_date_utc, total_runs, successful_runs, failed_runs, "
                "records_extracted, records_quarantined, quarantine_rate_pct "
                "FROM marts.mart_data_quality_daily "
                "ORDER BY run_date_utc ASC",
                "Query daily pipeline reliability and quarantine rates.",
            )
        if ("average" in q and "overall" in q) or ("summary" in q and "kpi" in q):
            return (
                "SELECT ROUND(AVG(renewable_share_pct), 2) AS avg_renewable_share_pct, "
                "ROUND(AVG(avg_price_eur_mwh), 2) AS mean_price_eur_mwh, "
                "SUM(negative_price_hours) AS total_negative_price_hours "
                "FROM marts.mart_daily_energy_summary",
                "Compute headline KPIs across the full 14-day window.",
            )
        if "negative" in q or "negativ" in q:
            return (
                "SELECT timestamp_utc, date_utc, hour_utc, day_ahead_price_eur_mwh, "
                "renewable_share_pct, wind_onshore_mwh, photovoltaics_mwh "
                "FROM marts.mart_hourly_energy_mix "
                "WHERE is_negative_price = TRUE "
                "ORDER BY day_ahead_price_eur_mwh ASC",
                "Filter hourly mix to authentic negative DE-LU spot price hours.",
            )
        if "rolling" in q or "24h" in q or "gleitend" in q:
            return (
                "SELECT timestamp_utc, day_ahead_price_eur_mwh, "
                "rolling_24h_avg_price_eur_mwh "
                "FROM marts.mart_hourly_energy_mix "
                "ORDER BY timestamp_utc DESC "
                "LIMIT 72",
                "Retrieve recent hourly spot prices alongside 24h rolling average.",
            )
        if "wind" in q and ("solar" in q or "pv" in q or "photovoltaik" in q):
            return (
                "SELECT date_utc, wind_total_mwh, solar_total_mwh, renewable_share_pct "
                "FROM marts.mart_daily_energy_summary "
                "ORDER BY date_utc ASC",
                "Compare daily combined wind and solar PV generation totals.",
            )
        if "peak load" in q or "spitzenlast" in q or "highest load" in q or "grid load" in q:
            return (
                "SELECT timestamp_utc, total_grid_load_mwh, total_generation_mwh, "
                "day_ahead_price_eur_mwh "
                "FROM marts.mart_hourly_energy_mix "
                "ORDER BY total_grid_load_mwh DESC "
                "LIMIT 10",
                "Rank top 10 peak German electricity grid load hours.",
            )
        if "conventional" in q or "konventionell" in q or "coal" in q or "kohle" in q:
            return (
                "SELECT date_utc, brown_coal_mwh, hard_coal_mwh, natural_gas_mwh "
                "FROM ("
                "  SELECT date_utc, "
                "  ROUND(SUM(brown_coal_mwh), 2) AS brown_coal_mwh, "
                "  ROUND(SUM(hard_coal_mwh), 2) AS hard_coal_mwh, "
                "  ROUND(SUM(natural_gas_mwh), 2) AS natural_gas_mwh "
                "  FROM marts.mart_hourly_energy_mix "
                "  GROUP BY date_utc"
                ") AS daily_conv "
                "ORDER BY date_utc ASC",
                "Aggregate daily conventional coal and gas generation breakdown.",
            )
        if "wow" in q or "week-over-week" in q or "woche" in q:
            return (
                "SELECT date_utc, avg_price_eur_mwh, wow_price_delta_eur_mwh, "
                "rolling_7d_renewable_share_pct "
                "FROM marts.mart_daily_energy_summary "
                "ORDER BY date_utc ASC",
                "Retrieve daily average price with week-over-week delta.",
            )
        # Default: daily renewable share & average day-ahead price
        return (
            "SELECT date_utc, renewable_share_pct, avg_price_eur_mwh, negative_price_hours "
            "FROM marts.mart_daily_energy_summary "
            "ORDER BY date_utc ASC",
            "Retrieve daily renewable share and DE-LU day-ahead spot price summary.",
        )

    def synthesize_answer(
        self,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[dict[str, Any]],
        language: str,
    ) -> LlmSynthesisOutput:
        lang = _detect_language(question, language)
        chart_spec = _infer_chart_spec(question, columns, rows)
        count = len(rows)

        if count == 0:
            summary = (
                "Die Abfrage war erfolgreich, lieferte aber keine Datensätze."
                if lang == "de"
                else "The query succeeded and returned 0 matching rows."
            )
        elif "day_ahead_price_eur_mwh" in columns and "negative" in question.lower():
            min_price = min(float(r["day_ahead_price_eur_mwh"]) for r in rows)
            max_share = max(float(r.get("renewable_share_pct", 0.0)) for r in rows)
            summary = (
                f"Es wurden {count} Stunden mit negativen DE-LU-Strompreisen gefunden "
                f"(Tiefstpreis: {min_price:.2f} EUR/MWh, max. EE-Anteil: {max_share:.1f} %)."
                if lang == "de"
                else f"Found {count} hours with negative DE-LU day-ahead prices "
                f"(lowest: {min_price:.2f} EUR/MWh, peak renewable share: {max_share:.1f}%)."
            )
        elif "failure_type" in columns and "rejected_count" in columns:
            total = sum(int(r["rejected_count"]) for r in rows)
            top = rows[0]
            summary = (
                f"Insgesamt {total} Datensätze wurden in die Quarantäne verschoben. "
                f"Häufigste Fehlerart: '{top['failure_type']}' ({top['rejected_count']} Zeilen)."
                if lang == "de"
                else f"A total of {total} malformed records were quarantined. "
                f"Top failure type: '{top['failure_type']}' ({top['rejected_count']} rows)."
            )
        elif "renewable_share_pct" in columns and "avg_price_eur_mwh" in columns:
            avg_re = sum(float(r["renewable_share_pct"]) for r in rows) / count
            avg_px = sum(float(r["avg_price_eur_mwh"]) for r in rows) / count
            neg_hrs = sum(int(r.get("negative_price_hours", 0)) for r in rows)
            summary = (
                f"Über {count} Tage lag der durchschnittliche Anteil erneuerbarer Energien bei "
                f"{avg_re:.1f} % bei einem mittleren Spotpreis von {avg_px:.2f} EUR/MWh "
                f"({neg_hrs} Stunden mit negativen Preisen)."
                if lang == "de"
                else f"Across {count} days, average renewable share was {avg_re:.1f}% with a mean "
                f"day-ahead price of {avg_px:.2f} EUR/MWh ({neg_hrs} negative-price hours)."
            )
        elif "wind_total_mwh" in columns and "solar_total_mwh" in columns:
            wind_sum = sum(float(r["wind_total_mwh"]) for r in rows)
            solar_sum = sum(float(r["solar_total_mwh"]) for r in rows)
            summary = (
                f"Über {count} Tage wurden insgesamt {wind_sum:,.0f} MWh Windstrom und "
                f"{solar_sum:,.0f} MWh Solarstrom eingespeist."
                if lang == "de"
                else f"Over {count} days, total wind generation reached {wind_sum:,.0f} MWh "
                f"compared to {solar_sum:,.0f} MWh from solar PV."
            )
        elif "quarantine_rate_pct" in columns:
            failed = sum(int(r.get("failed_runs", 0)) for r in rows)
            quarantined = sum(int(r.get("records_quarantined", 0)) for r in rows)
            summary = (
                f"Über {count} Tage wurden {failed} fehlgeschlagene Pipeline-Läufe und "
                f"{quarantined} quarantänierte Datensätze erfasst."
                if lang == "de"
                else f"Across {count} pipeline days, there were {failed} failed run(s) "
                f"and {quarantined} quarantined record(s)."
            )
        else:
            summary = (
                f"Abfrage erfolgreich ausgeführt ({count} Ergebniszeilen aus dem SMARD-Schema)."
                if lang == "de"
                else f"Query executed safely and returned {count} row(s) from the SMARD schema."
            )

        follow_ups = (
            [
                "Welche Stunden hatten negative DE-LU-Strompreise?",
                "Wie viele Datensätze wurden nach Fehlerart quarantäniert?",
            ]
            if lang == "de"
            else [
                "Which hours had negative DE-LU day-ahead electricity prices?",
                "How many records were quarantined by failure type?",
            ]
        )

        return LlmSynthesisOutput(
            summary=summary,
            chart_spec=chart_spec,
            follow_up_questions=follow_ups,
            prompt_tokens=max(70, count * 6),
            completion_tokens=max(35, len(summary) // 4),
            cost_usd=0.0,
            model_name=self.model_name,
        )


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    return json.loads(cleaned)


class OllamaLlmClient:
    """Local Ollama client (zero external data egress, $0.00 token cost)."""

    provider_name = "ollama"

    def __init__(self, base_url: str, model_name: str, timeout_s: float = 30.0) -> None:
        self._base_url = base_url.rstrip("/")
        self.model_name = model_name
        self._timeout_s = timeout_s

    def _chat_json(self, system: str, user: str) -> tuple[dict[str, Any], int, int]:
        payload = {
            "model": self.model_name,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        with httpx.Client(timeout=self._timeout_s) as client:
            resp = client.post(f"{self._base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
        content = data.get("message", {}).get("content", "{}")
        p_tok = int(data.get("prompt_eval_count", 0))
        c_tok = int(data.get("eval_count", 0))
        return _extract_json_object(content), p_tok, c_tok

    def generate_sql(
        self,
        question: str,
        schema_prompt: str,
        previous_sql: str | None = None,
        error_feedback: str | None = None,
    ) -> LlmSqlOutput:
        system = (
            "You are a PostgreSQL 16 read-only SQL generator. "
            'Return strict JSON: {"sql": "SELECT ...", "reasoning": "..."}.\n'
            f"{schema_prompt}"
        )
        user = f"Question: {question}"
        if error_feedback:
            user += f"\nPrevious SQL: {previous_sql}\nError to fix: {error_feedback}"
        data, p_tok, c_tok = self._chat_json(system, user)
        return LlmSqlOutput(
            sql=str(data.get("sql", "")),
            reasoning=str(data.get("reasoning", "")),
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            cost_usd=0.0,
            model_name=self.model_name,
        )

    def synthesize_answer(
        self,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[dict[str, Any]],
        language: str,
    ) -> LlmSynthesisOutput:
        preview = json.dumps(rows[:15], default=str)
        system = (
            "Summarize SQL results concisely and pick a chart type. Return JSON: "
            '{"summary": "...", "follow_up_questions": ["..."]}.'
        )
        user = f"Language: {language}\nQuestion: {question}\nSQL: {sql}\nRows: {preview}"
        data, p_tok, c_tok = self._chat_json(system, user)
        chart_spec = _infer_chart_spec(question, columns, rows)
        return LlmSynthesisOutput(
            summary=str(data.get("summary", "Query completed.")),
            chart_spec=chart_spec,
            follow_up_questions=[str(q) for q in data.get("follow_up_questions", [])][:3],
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            cost_usd=0.0,
            model_name=self.model_name,
        )


class OpenAiLlmClient:
    """OpenAI-compatible JSON-mode client with per-model token cost estimation."""

    provider_name = "openai"

    def __init__(
        self, base_url: str, api_key: str, model_name: str, timeout_s: float = 30.0
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model_name = model_name
        self._timeout_s = timeout_s

    def _chat_json(self, system: str, user: str) -> tuple[dict[str, Any], int, int]:
        payload = {
            "model": self.model_name,
            "response_format": {"type": "json_object"},
            "temperature": 0.0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        with httpx.Client(timeout=self._timeout_s) as client:
            resp = client.post(f"{self._base_url}/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        p_tok = int(usage.get("prompt_tokens", 0))
        c_tok = int(usage.get("completion_tokens", 0))
        return _extract_json_object(content), p_tok, c_tok

    def generate_sql(
        self,
        question: str,
        schema_prompt: str,
        previous_sql: str | None = None,
        error_feedback: str | None = None,
    ) -> LlmSqlOutput:
        system = (
            "You are a PostgreSQL 16 read-only SQL generator. "
            'Return strict JSON: {"sql": "SELECT ...", "reasoning": "..."}.\n'
            f"{schema_prompt}"
        )
        user = f"Question: {question}"
        if error_feedback:
            user += f"\nPrevious SQL: {previous_sql}\nError to fix: {error_feedback}"
        data, p_tok, c_tok = self._chat_json(system, user)
        return LlmSqlOutput(
            sql=str(data.get("sql", "")),
            reasoning=str(data.get("reasoning", "")),
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            cost_usd=_estimate_cost(self.model_name, p_tok, c_tok),
            model_name=self.model_name,
        )

    def synthesize_answer(
        self,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[dict[str, Any]],
        language: str,
    ) -> LlmSynthesisOutput:
        preview = json.dumps(rows[:15], default=str)
        system = (
            "Summarize SQL results concisely. Return JSON: "
            '{"summary": "...", "follow_up_questions": ["..."]}.'
        )
        user = f"Language: {language}\nQuestion: {question}\nSQL: {sql}\nRows: {preview}"
        data, p_tok, c_tok = self._chat_json(system, user)
        chart_spec = _infer_chart_spec(question, columns, rows)
        return LlmSynthesisOutput(
            summary=str(data.get("summary", "Query completed.")),
            chart_spec=chart_spec,
            follow_up_questions=[str(q) for q in data.get("follow_up_questions", [])][:3],
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            cost_usd=_estimate_cost(self.model_name, p_tok, c_tok),
            model_name=self.model_name,
        )


def create_llm_client(settings: Settings) -> BaseSqlLlmClient:
    if settings.llm_provider == "ollama":
        return OllamaLlmClient(settings.ollama_base_url, settings.ollama_model)
    if settings.llm_provider == "openai":
        return OpenAiLlmClient(
            settings.openai_base_url, settings.openai_api_key, settings.openai_model
        )
    return MockSqlLlmClient()
