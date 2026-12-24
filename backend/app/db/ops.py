"""Observability trace repositories (PostgreSQL `agent_ops` + in-memory test store)."""

from __future__ import annotations

import json
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.schemas.agent import ChartSpec, QueryResponse, StepSpan
from app.schemas.observability import (
    FeedbackItem,
    ObservabilityMetricsResponse,
    TraceDetail,
    TraceSummary,
)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def _compute_metrics(
    traces: list[TraceSummary], feedback: list[FeedbackItem]
) -> ObservabilityMetricsResponse:
    total = len(traces)
    completed = sum(1 for t in traces if t.status == "completed")
    blocked = sum(1 for t in traces if t.status == "blocked")
    errored = sum(1 for t in traces if t.status == "error")
    latencies = [t.total_latency_ms for t in traces]
    reasons = Counter(
        t.blocked_reason for t in traces if t.status == "blocked" and t.blocked_reason
    )
    pos_fb = sum(1 for f in feedback if f.rating == 1)
    neg_fb = sum(1 for f in feedback if f.rating == -1)

    return ObservabilityMetricsResponse(
        total_queries=total,
        completed_queries=completed,
        blocked_queries=blocked,
        error_queries=errored,
        avg_latency_ms=round(sum(latencies) / total, 2) if total else 0.0,
        p95_latency_ms=_percentile(latencies, 95),
        total_prompt_tokens=sum(t.prompt_tokens for t in traces),
        total_completion_tokens=sum(t.completion_tokens for t in traces),
        total_cost_usd=round(sum(t.total_cost_usd for t in traces), 6),
        avg_retries=round(sum(t.retry_count for t in traces) / total, 2) if total else 0.0,
        positive_feedback=pos_fb,
        negative_feedback=neg_fb,
        guardrail_block_reasons=dict(reasons),
    )


class TraceRepository(Protocol):
    def save_trace(self, response: QueryResponse) -> None: ...

    def list_traces(self, limit: int = 50, status: str | None = None) -> list[TraceSummary]: ...

    def get_trace(self, trace_id: str) -> TraceDetail | None: ...

    def add_feedback(
        self, trace_id: str, rating: int, comment: str | None = None
    ) -> FeedbackItem | None: ...

    def get_metrics(self) -> ObservabilityMetricsResponse: ...


class InMemoryTraceRepository:
    """Thread-safe-enough in-memory store for deterministic unit tests and offline eval."""

    def __init__(self) -> None:
        self._traces: dict[str, TraceDetail] = {}
        self._feedback: list[FeedbackItem] = []

    def save_trace(self, response: QueryResponse) -> None:
        now_iso = datetime.now(UTC).isoformat()
        detail = TraceDetail(
            trace_id=response.trace_id,
            created_at=now_iso,
            question=response.question,
            language=response.language,
            status=response.status,
            llm_provider=response.llm_provider,
            model_name=response.model_name,
            guardrail_passed=bool(response.guardrail and response.guardrail.passed),
            blocked_reason=response.guardrail.violation_code
            if response.status == "blocked" and response.guardrail
            else None,
            row_count=response.row_count,
            retry_count=response.retry_count,
            total_latency_ms=response.total_latency_ms,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            total_cost_usd=response.total_cost_usd,
            langfuse_trace_url=response.langfuse_trace_url,
            generated_sql=response.generated_sql,
            validated_sql=response.validated_sql,
            answer_summary=response.answer_summary,
            chart_spec=response.chart_spec,
            spans=list(response.spans),
            feedback=[],
        )
        self._traces[response.trace_id] = detail

    def list_traces(self, limit: int = 50, status: str | None = None) -> list[TraceSummary]:
        items = list(self._traces.values())
        if status:
            items = [t for t in items if t.status == status]
        items.sort(key=lambda t: t.created_at, reverse=True)
        return [
            TraceSummary(
                **t.model_dump(
                    exclude={
                        "generated_sql",
                        "validated_sql",
                        "answer_summary",
                        "chart_spec",
                        "spans",
                        "feedback",
                    }
                )
            )
            for t in items[:limit]
        ]

    def get_trace(self, trace_id: str) -> TraceDetail | None:
        return self._traces.get(trace_id)

    def add_feedback(
        self, trace_id: str, rating: int, comment: str | None = None
    ) -> FeedbackItem | None:
        trace = self._traces.get(trace_id)
        if trace is None:
            return None
        item = FeedbackItem(
            feedback_id=str(uuid.uuid4()),
            trace_id=trace_id,
            rating=1 if rating >= 0 else -1,
            comment=comment,
            created_at=datetime.now(UTC).isoformat(),
        )
        trace.feedback.append(item)
        self._feedback.append(item)
        return item

    def get_metrics(self) -> ObservabilityMetricsResponse:
        summaries = self.list_traces(limit=10000)
        return _compute_metrics(summaries, self._feedback)


class OpsTraceRepository:
    """PostgreSQL `agent_ops` persistence using least-privilege `agent_ops_app` role."""

    def __init__(self, database_url: str) -> None:
        self._engine: Engine = create_engine(database_url, pool_pre_ping=True, pool_size=5)

    def dispose(self) -> None:
        self._engine.dispose()

    def save_trace(self, response: QueryResponse) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO agent_ops.agent_traces (
                        trace_id, question, language, status, llm_provider, model_name,
                        generated_sql, validated_sql, guardrail_passed, blocked_reason,
                        row_count, retry_count, total_latency_ms, prompt_tokens,
                        completion_tokens, total_cost_usd, answer_summary, chart_spec,
                        langfuse_trace_url
                    ) VALUES (
                        CAST(:trace_id AS uuid), :question, :language, :status, :llm_provider,
                        :model_name, :generated_sql, :validated_sql, :guardrail_passed,
                        :blocked_reason, :row_count, :retry_count, :total_latency_ms,
                        :prompt_tokens, :completion_tokens, :total_cost_usd, :answer_summary,
                        CAST(:chart_spec AS jsonb), :langfuse_trace_url
                    )
                    """
                ),
                {
                    "trace_id": response.trace_id,
                    "question": response.question,
                    "language": response.language,
                    "status": response.status,
                    "llm_provider": response.llm_provider,
                    "model_name": response.model_name,
                    "generated_sql": response.generated_sql,
                    "validated_sql": response.validated_sql,
                    "guardrail_passed": bool(response.guardrail and response.guardrail.passed),
                    "blocked_reason": (
                        response.guardrail.violation_code
                        if response.status == "blocked" and response.guardrail
                        else None
                    ),
                    "row_count": response.row_count,
                    "retry_count": response.retry_count,
                    "total_latency_ms": response.total_latency_ms,
                    "prompt_tokens": response.prompt_tokens,
                    "completion_tokens": response.completion_tokens,
                    "total_cost_usd": response.total_cost_usd,
                    "answer_summary": response.answer_summary,
                    "chart_spec": (
                        json.dumps(response.chart_spec.model_dump())
                        if response.chart_spec
                        else None
                    ),
                    "langfuse_trace_url": response.langfuse_trace_url,
                },
            )

            if response.spans:
                conn.execute(
                    text(
                        """
                        INSERT INTO agent_ops.trace_spans (
                            span_id, trace_id, step_order, node_name, status, started_at,
                            latency_ms, prompt_tokens, completion_tokens, cost_usd,
                            metadata, error_message
                        ) VALUES (
                            CAST(:span_id AS uuid), CAST(:trace_id AS uuid), :step_order,
                            :node_name, :status, :started_at, :latency_ms, :prompt_tokens,
                            :completion_tokens, :cost_usd, CAST(:metadata AS jsonb), :error_message
                        )
                        """
                    ),
                    [
                        {
                            "span_id": s.span_id,
                            "trace_id": response.trace_id,
                            "step_order": s.step_order,
                            "node_name": s.node_name,
                            "status": s.status,
                            "started_at": s.started_at,
                            "latency_ms": s.latency_ms,
                            "prompt_tokens": s.prompt_tokens,
                            "completion_tokens": s.completion_tokens,
                            "cost_usd": s.cost_usd,
                            "metadata": json.dumps(s.metadata),
                            "error_message": s.error_message,
                        }
                        for s in response.spans
                    ],
                )

    def list_traces(self, limit: int = 50, status: str | None = None) -> list[TraceSummary]:
        where_clause = "WHERE status = :status" if status else ""
        params: dict[str, object] = {"limit": max(1, min(limit, 500))}
        if status:
            params["status"] = status

        sql = f"""
            SELECT trace_id, created_at, question, language, status, llm_provider, model_name,
                   guardrail_passed, blocked_reason, row_count, retry_count, total_latency_ms,
                   prompt_tokens, completion_tokens, total_cost_usd, langfuse_trace_url
            FROM agent_ops.agent_traces
            {where_clause}
            ORDER BY created_at DESC
            LIMIT :limit
        """
        with self._engine.connect() as conn:
            rows = conn.execute(text(sql), params).mappings().all()
        return [
            TraceSummary(
                trace_id=str(r["trace_id"]),
                created_at=r["created_at"].isoformat(),
                question=r["question"],
                language=r["language"],
                status=r["status"],
                llm_provider=r["llm_provider"],
                model_name=r["model_name"],
                guardrail_passed=bool(r["guardrail_passed"]),
                blocked_reason=r["blocked_reason"],
                row_count=int(r["row_count"]),
                retry_count=int(r["retry_count"]),
                total_latency_ms=float(r["total_latency_ms"]),
                prompt_tokens=int(r["prompt_tokens"]),
                completion_tokens=int(r["completion_tokens"]),
                total_cost_usd=float(r["total_cost_usd"]),
                langfuse_trace_url=r["langfuse_trace_url"],
            )
            for r in rows
        ]

    def get_trace(self, trace_id: str) -> TraceDetail | None:
        with self._engine.connect() as conn:
            row = (
                conn.execute(
                    text(
                        """
                        SELECT * FROM agent_ops.agent_traces
                        WHERE trace_id = CAST(:trace_id AS uuid)
                        """
                    ),
                    {"trace_id": trace_id},
                )
                .mappings()
                .first()
            )
            if row is None:
                return None

            span_rows = (
                conn.execute(
                    text(
                        """
                        SELECT * FROM agent_ops.trace_spans
                        WHERE trace_id = CAST(:trace_id AS uuid)
                        ORDER BY step_order ASC
                        """
                    ),
                    {"trace_id": trace_id},
                )
                .mappings()
                .all()
            )
            fb_rows = (
                conn.execute(
                    text(
                        """
                        SELECT * FROM agent_ops.trace_feedback
                        WHERE trace_id = CAST(:trace_id AS uuid)
                        ORDER BY created_at DESC
                        """
                    ),
                    {"trace_id": trace_id},
                )
                .mappings()
                .all()
            )

        chart_spec = ChartSpec(**row["chart_spec"]) if row["chart_spec"] else None
        spans = [
            StepSpan(
                span_id=str(s["span_id"]),
                step_order=int(s["step_order"]),
                node_name=s["node_name"],
                status=s["status"],
                started_at=s["started_at"].isoformat(),
                latency_ms=float(s["latency_ms"]),
                prompt_tokens=int(s["prompt_tokens"]),
                completion_tokens=int(s["completion_tokens"]),
                cost_usd=float(s["cost_usd"]),
                metadata=dict(s["metadata"] or {}),
                error_message=s["error_message"],
            )
            for s in span_rows
        ]
        feedback = [
            FeedbackItem(
                feedback_id=str(f["feedback_id"]),
                trace_id=str(f["trace_id"]),
                rating=int(f["rating"]),
                comment=f["comment"],
                created_at=f["created_at"].isoformat(),
            )
            for f in fb_rows
        ]
        return TraceDetail(
            trace_id=str(row["trace_id"]),
            created_at=row["created_at"].isoformat(),
            question=row["question"],
            language=row["language"],
            status=row["status"],
            llm_provider=row["llm_provider"],
            model_name=row["model_name"],
            guardrail_passed=bool(row["guardrail_passed"]),
            blocked_reason=row["blocked_reason"],
            row_count=int(row["row_count"]),
            retry_count=int(row["retry_count"]),
            total_latency_ms=float(row["total_latency_ms"]),
            prompt_tokens=int(row["prompt_tokens"]),
            completion_tokens=int(row["completion_tokens"]),
            total_cost_usd=float(row["total_cost_usd"]),
            langfuse_trace_url=row["langfuse_trace_url"],
            generated_sql=row["generated_sql"],
            validated_sql=row["validated_sql"],
            answer_summary=row["answer_summary"],
            chart_spec=chart_spec,
            spans=spans,
            feedback=feedback,
        )

    def add_feedback(
        self, trace_id: str, rating: int, comment: str | None = None
    ) -> FeedbackItem | None:
        feedback_id = str(uuid.uuid4())
        normalized = 1 if rating >= 0 else -1
        with self._engine.begin() as conn:
            exists = conn.execute(
                text(
                    "SELECT 1 FROM agent_ops.agent_traces WHERE trace_id = CAST(:trace_id AS uuid)"
                ),
                {"trace_id": trace_id},
            ).first()
            if not exists:
                return None
            row = (
                conn.execute(
                    text(
                        """
                        INSERT INTO agent_ops.trace_feedback (
                            feedback_id, trace_id, rating, comment
                        ) VALUES (
                            CAST(:feedback_id AS uuid), CAST(:trace_id AS uuid), :rating, :comment
                        )
                        RETURNING created_at
                        """
                    ),
                    {
                        "feedback_id": feedback_id,
                        "trace_id": trace_id,
                        "rating": normalized,
                        "comment": comment,
                    },
                )
                .mappings()
                .one()
            )
        return FeedbackItem(
            feedback_id=feedback_id,
            trace_id=trace_id,
            rating=normalized,
            comment=comment,
            created_at=row["created_at"].isoformat(),
        )

    def get_metrics(self) -> ObservabilityMetricsResponse:
        traces = self.list_traces(limit=500)
        with self._engine.connect() as conn:
            fb_rows = (
                conn.execute(
                    text(
                        "SELECT feedback_id, trace_id, rating, comment, created_at "
                        "FROM agent_ops.trace_feedback"
                    )
                )
                .mappings()
                .all()
            )
        feedback = [
            FeedbackItem(
                feedback_id=str(f["feedback_id"]),
                trace_id=str(f["trace_id"]),
                rating=int(f["rating"]),
                comment=f["comment"],
                created_at=f["created_at"].isoformat(),
            )
            for f in fb_rows
        ]
        return _compute_metrics(traces, feedback)
