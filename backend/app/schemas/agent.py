from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.schema_info import SqlGuardrailReport


class ChartSpec(BaseModel):
    chart_type: Literal["line", "bar", "area", "kpi", "table"] = "table"
    title: str
    x_key: str | None = None
    y_keys: list[str] = Field(default_factory=list)
    y_unit: str | None = None


class StepSpan(BaseModel):
    span_id: str
    step_order: int
    node_name: str
    status: Literal["ok", "blocked", "error", "retried"]
    started_at: str
    latency_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    language: Literal["auto", "en", "de"] = "auto"
    max_rows: int | None = Field(default=None, ge=1, le=1000)


class QueryResponse(BaseModel):
    trace_id: str
    status: Literal["completed", "blocked", "error"]
    question: str
    language: str
    answer_summary: str
    generated_sql: str | None = None
    validated_sql: str | None = None
    guardrail: SqlGuardrailReport | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    chart_spec: ChartSpec | None = None
    follow_up_questions: list[str] = Field(default_factory=list)
    spans: list[StepSpan] = Field(default_factory=list)
    retry_count: int = 0
    total_latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_cost_usd: float = 0.0
    llm_provider: str
    model_name: str
    langfuse_trace_url: str | None = None
