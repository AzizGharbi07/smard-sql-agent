from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.agent import ChartSpec, StepSpan


class TraceSummary(BaseModel):
    trace_id: str
    created_at: str
    question: str
    language: str
    status: Literal["completed", "blocked", "error"]
    llm_provider: str
    model_name: str
    guardrail_passed: bool
    blocked_reason: str | None = None
    row_count: int
    retry_count: int
    total_latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    total_cost_usd: float
    langfuse_trace_url: str | None = None


class FeedbackItem(BaseModel):
    feedback_id: str
    trace_id: str
    rating: Literal[-1, 1]
    comment: str | None = None
    created_at: str


class TraceDetail(TraceSummary):
    generated_sql: str | None = None
    validated_sql: str | None = None
    answer_summary: str | None = None
    chart_spec: ChartSpec | None = None
    spans: list[StepSpan] = Field(default_factory=list)
    feedback: list[FeedbackItem] = Field(default_factory=list)


class FeedbackRequest(BaseModel):
    rating: Literal[-1, 1]
    comment: str | None = Field(default=None, max_length=500)


class ObservabilityMetricsResponse(BaseModel):
    total_queries: int
    completed_queries: int
    blocked_queries: int
    error_queries: int
    avg_latency_ms: float
    p95_latency_ms: float
    total_prompt_tokens: int
    total_completion_tokens: int
    total_cost_usd: float
    avg_retries: float
    positive_feedback: int
    negative_feedback: int
    guardrail_block_reasons: dict[str, int] = Field(default_factory=dict)
