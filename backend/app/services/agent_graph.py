"""LangGraph state machine for guardrailed Text-to-SQL with self-correction and tracing."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any, Literal, TypedDict

import structlog
from langgraph.graph import END, START, StateGraph

from app.db.analytics import AnalyticsExecutor
from app.schemas.agent import ChartSpec, QueryRequest, QueryResponse, StepSpan
from app.schemas.schema_info import SqlGuardrailReport
from app.services.llm import BaseSqlLlmClient
from app.services.observability import ObservabilityService
from app.services.schema_catalog import SchemaCatalog
from app.services.sql_guardrail import SqlGuardrail

logger = structlog.get_logger(__name__)


class AgentState(TypedDict, total=False):
    trace_id: str
    question: str
    language: str
    max_rows: int
    selected_tables: list[str]
    schema_prompt: str
    generated_sql: str | None
    validated_sql: str | None
    guardrail: SqlGuardrailReport | None
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool
    answer_summary: str
    chart_spec: ChartSpec | None
    follow_up_questions: list[str]
    error_feedback: str | None
    attempt: int
    max_retries: int
    status: Literal["completed", "blocked", "error"]
    spans: list[StepSpan]
    prompt_tokens: int
    completion_tokens: int
    total_cost_usd: float


def _make_span(
    step_order: int,
    node_name: str,
    status: Literal["ok", "blocked", "error", "retried"],
    start_perf: float,
    started_at: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cost_usd: float = 0.0,
    metadata: dict[str, Any] | None = None,
    error_message: str | None = None,
) -> StepSpan:
    return StepSpan(
        span_id=str(uuid.uuid4()),
        step_order=step_order,
        node_name=node_name,
        status=status,
        started_at=started_at,
        latency_ms=round((time.perf_counter() - start_perf) * 1000, 2),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cost_usd=cost_usd,
        metadata=metadata or {},
        error_message=error_message,
    )


class TextToSqlAgentService:
    """Compiles and executes the LangGraph Text-to-SQL agent workflow."""

    def __init__(
        self,
        catalog: SchemaCatalog,
        guardrail: SqlGuardrail,
        llm: BaseSqlLlmClient,
        executor: AnalyticsExecutor,
        observability: ObservabilityService,
        max_rows: int = 200,
        timeout_ms: int = 5000,
        max_retries: int = 2,
    ) -> None:
        self._catalog = catalog
        self._guardrail = guardrail
        self._llm = llm
        self._executor = executor
        self._observability = observability
        self._max_rows = max_rows
        self._timeout_ms = timeout_ms
        self._max_retries = max_retries
        self._graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(AgentState)

        graph.add_node("inspect_schema", self._inspect_schema)
        graph.add_node("generate_sql", self._generate_sql)
        graph.add_node("validate_sql", self._validate_sql)
        graph.add_node("execute_sql", self._execute_sql)
        graph.add_node("synthesize_answer", self._synthesize_answer)
        graph.add_node("handle_blocked", self._handle_blocked)
        graph.add_node("handle_error", self._handle_error)

        graph.add_edge(START, "inspect_schema")
        graph.add_edge("inspect_schema", "generate_sql")
        graph.add_edge("generate_sql", "validate_sql")

        graph.add_conditional_edges(
            "validate_sql",
            self._route_after_validate,
            {
                "execute": "execute_sql",
                "blocked": "handle_blocked",
                "retry": "generate_sql",
                "error": "handle_error",
            },
        )
        graph.add_conditional_edges(
            "execute_sql",
            self._route_after_execute,
            {
                "synthesize": "synthesize_answer",
                "retry": "generate_sql",
                "error": "handle_error",
            },
        )

        graph.add_edge("synthesize_answer", END)
        graph.add_edge("handle_blocked", END)
        graph.add_edge("handle_error", END)

        return graph.compile()

    def _inspect_schema(self, state: AgentState) -> dict[str, Any]:
        started = datetime.now(UTC).isoformat()
        t0 = time.perf_counter()
        tables = self._catalog.select_relevant_tables(state["question"])
        prompt = self._catalog.render_prompt_schema(tables)
        spans = list(state.get("spans", []))
        spans.append(
            _make_span(
                step_order=len(spans) + 1,
                node_name="inspect_schema",
                status="ok",
                start_perf=t0,
                started_at=started,
                metadata={"selected_tables": tables},
            )
        )
        return {"selected_tables": tables, "schema_prompt": prompt, "spans": spans}

    def _generate_sql(self, state: AgentState) -> dict[str, Any]:
        started = datetime.now(UTC).isoformat()
        t0 = time.perf_counter()
        spans = list(state.get("spans", []))
        attempt = int(state.get("attempt", 0))
        error_fb = state.get("error_feedback")

        out = self._llm.generate_sql(
            question=state["question"],
            schema_prompt=state["schema_prompt"],
            previous_sql=state.get("generated_sql"),
            error_feedback=error_fb,
        )
        spans.append(
            _make_span(
                step_order=len(spans) + 1,
                node_name="generate_sql",
                status="retried" if attempt > 0 else "ok",
                start_perf=t0,
                started_at=started,
                prompt_tokens=out.prompt_tokens,
                completion_tokens=out.completion_tokens,
                cost_usd=out.cost_usd,
                metadata={"attempt": attempt + 1, "reasoning": out.reasoning},
            )
        )
        return {
            "generated_sql": out.sql,
            "prompt_tokens": state.get("prompt_tokens", 0) + out.prompt_tokens,
            "completion_tokens": state.get("completion_tokens", 0) + out.completion_tokens,
            "total_cost_usd": round(state.get("total_cost_usd", 0.0) + out.cost_usd, 6),
            "spans": spans,
        }

    def _validate_sql(self, state: AgentState) -> dict[str, Any]:
        started = datetime.now(UTC).isoformat()
        t0 = time.perf_counter()
        spans = list(state.get("spans", []))
        report = self._guardrail.validate(state.get("generated_sql") or "", state.get("max_rows"))

        if report.passed:
            span_status: Literal["ok", "blocked", "error", "retried"] = "ok"
            next_attempt = state.get("attempt", 0)
            error_fb = None
        elif report.severity == "security_block":
            span_status = "blocked"
            next_attempt = state.get("attempt", 0)
            error_fb = report.reason
        else:
            span_status = "error"
            next_attempt = state.get("attempt", 0) + 1
            error_fb = report.reason

        spans.append(
            _make_span(
                step_order=len(spans) + 1,
                node_name="validate_sql",
                status=span_status,
                start_perf=t0,
                started_at=started,
                metadata={
                    "passed": report.passed,
                    "severity": report.severity,
                    "violation_code": report.violation_code,
                    "limit_enforced": report.limit_enforced,
                    "applied_limit": report.applied_limit,
                    "referenced_tables": report.referenced_tables,
                },
                error_message=None if report.passed else report.reason,
            )
        )
        return {
            "guardrail": report,
            "validated_sql": report.validated_sql,
            "error_feedback": error_fb,
            "attempt": next_attempt,
            "spans": spans,
        }

    def _route_after_validate(self, state: AgentState) -> str:
        report = state.get("guardrail")
        if report and report.passed:
            return "execute"
        if report and report.severity == "security_block":
            return "blocked"
        if state.get("attempt", 0) <= state.get("max_retries", 0):
            return "retry"
        return "error"

    def _execute_sql(self, state: AgentState) -> dict[str, Any]:
        started = datetime.now(UTC).isoformat()
        t0 = time.perf_counter()
        spans = list(state.get("spans", []))
        sql = state.get("validated_sql") or ""
        try:
            res = self._executor.execute_read_only(
                sql=sql,
                max_rows=state.get("max_rows", self._max_rows),
                timeout_ms=self._timeout_ms,
            )
            spans.append(
                _make_span(
                    step_order=len(spans) + 1,
                    node_name="execute_sql",
                    status="ok",
                    start_perf=t0,
                    started_at=started,
                    metadata={
                        "row_count": res.row_count,
                        "truncated": res.truncated,
                        "db_execution_ms": res.execution_ms,
                    },
                )
            )
            return {
                "columns": res.columns,
                "rows": res.rows,
                "row_count": res.row_count,
                "truncated": res.truncated,
                "error_feedback": None,
                "spans": spans,
            }
        except Exception as exc:
            err_msg = str(exc)
            spans.append(
                _make_span(
                    step_order=len(spans) + 1,
                    node_name="execute_sql",
                    status="error",
                    start_perf=t0,
                    started_at=started,
                    error_message=err_msg,
                )
            )
            return {
                "error_feedback": err_msg,
                "attempt": state.get("attempt", 0) + 1,
                "spans": spans,
            }

    def _route_after_execute(self, state: AgentState) -> str:
        if not state.get("error_feedback"):
            return "synthesize"
        if state.get("attempt", 0) <= state.get("max_retries", 0):
            return "retry"
        return "error"

    def _synthesize_answer(self, state: AgentState) -> dict[str, Any]:
        started = datetime.now(UTC).isoformat()
        t0 = time.perf_counter()
        spans = list(state.get("spans", []))

        synth = self._llm.synthesize_answer(
            question=state["question"],
            sql=state.get("validated_sql") or "",
            columns=state.get("columns", []),
            rows=state.get("rows", []),
            language=state.get("language", "auto"),
        )
        spans.append(
            _make_span(
                step_order=len(spans) + 1,
                node_name="synthesize_answer",
                status="ok",
                start_perf=t0,
                started_at=started,
                prompt_tokens=synth.prompt_tokens,
                completion_tokens=synth.completion_tokens,
                cost_usd=synth.cost_usd,
                metadata={"chart_type": synth.chart_spec.chart_type},
            )
        )
        return {
            "status": "completed",
            "answer_summary": synth.summary,
            "chart_spec": synth.chart_spec,
            "follow_up_questions": synth.follow_up_questions,
            "prompt_tokens": state.get("prompt_tokens", 0) + synth.prompt_tokens,
            "completion_tokens": state.get("completion_tokens", 0) + synth.completion_tokens,
            "total_cost_usd": round(state.get("total_cost_usd", 0.0) + synth.cost_usd, 6),
            "spans": spans,
        }

    def _handle_blocked(self, state: AgentState) -> dict[str, Any]:
        report = state.get("guardrail")
        reason = report.reason if report else "Blocked by SQL AST guardrail."
        return {
            "status": "blocked",
            "answer_summary": f"Blocked by SQL guardrail before database execution: {reason}",
            "columns": [],
            "rows": [],
            "row_count": 0,
            "truncated": False,
        }

    def _handle_error(self, state: AgentState) -> dict[str, Any]:
        reason = state.get("error_feedback") or "Unable to produce a valid SQL query."
        return {
            "status": "error",
            "answer_summary": f"Query failed after exhausting retries: {reason}",
            "columns": [],
            "rows": [],
            "row_count": 0,
            "truncated": False,
        }

    def run(self, request: QueryRequest) -> QueryResponse:
        trace_id = str(uuid.uuid4())
        effective_max_rows = min(request.max_rows or self._max_rows, self._max_rows)
        t_total = time.perf_counter()

        initial_state: AgentState = {
            "trace_id": trace_id,
            "question": request.question,
            "language": request.language,
            "max_rows": effective_max_rows,
            "attempt": 0,
            "max_retries": self._max_retries,
            "spans": [],
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_cost_usd": 0.0,
        }

        final_state = self._graph.invoke(initial_state)
        total_latency_ms = round((time.perf_counter() - t_total) * 1000, 2)

        response = QueryResponse(
            trace_id=trace_id,
            status=final_state.get("status", "error"),
            question=request.question,
            language=request.language,
            answer_summary=final_state.get("answer_summary", ""),
            generated_sql=final_state.get("generated_sql"),
            validated_sql=final_state.get("validated_sql"),
            guardrail=final_state.get("guardrail"),
            columns=final_state.get("columns", []),
            rows=final_state.get("rows", []),
            row_count=final_state.get("row_count", 0),
            truncated=final_state.get("truncated", False),
            chart_spec=final_state.get("chart_spec"),
            follow_up_questions=final_state.get("follow_up_questions", []),
            spans=final_state.get("spans", []),
            retry_count=final_state.get("attempt", 0),
            total_latency_ms=total_latency_ms,
            prompt_tokens=final_state.get("prompt_tokens", 0),
            completion_tokens=final_state.get("completion_tokens", 0),
            total_cost_usd=final_state.get("total_cost_usd", 0.0),
            llm_provider=self._llm.provider_name,
            model_name=self._llm.model_name,
        )
        persisted = self._observability.record(response)
        logger.info(
            "agent_query_finished",
            trace_id=persisted.trace_id,
            status=persisted.status,
            retry_count=persisted.retry_count,
            row_count=persisted.row_count,
            latency_ms=persisted.total_latency_ms,
            cost_usd=persisted.total_cost_usd,
        )
        return persisted
