from fastapi import APIRouter, HTTPException, Query, Request

from app.schemas.observability import (
    FeedbackItem,
    FeedbackRequest,
    ObservabilityMetricsResponse,
    TraceDetail,
    TraceSummary,
)

router = APIRouter(prefix="/api/v1", tags=["observability"])


@router.get("/traces", response_model=list[TraceSummary])
def list_traces(
    request: Request,
    limit: int = Query(default=50, ge=1, le=500),
    status: str | None = Query(default=None),
) -> list[TraceSummary]:
    """List recent Text-to-SQL execution traces with token, latency, and guardrail posture."""
    return request.app.state.observability.repo.list_traces(limit=limit, status=status)


@router.get("/traces/{trace_id}", response_model=TraceDetail)
def get_trace_detail(trace_id: str, request: Request) -> TraceDetail:
    """Return a single execution trace with full per-node LangGraph spans and feedback."""
    trace = request.app.state.observability.repo.get_trace(trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail=f"Trace '{trace_id}' not found.")
    return trace


@router.post("/traces/{trace_id}/feedback", response_model=FeedbackItem)
def submit_trace_feedback(
    trace_id: str, payload: FeedbackRequest, request: Request
) -> FeedbackItem:
    """Record thumbs-up (+1) or thumbs-down (-1) user feedback on a trace."""
    item = request.app.state.observability.repo.add_feedback(
        trace_id=trace_id, rating=payload.rating, comment=payload.comment
    )
    if item is None:
        raise HTTPException(status_code=404, detail=f"Trace '{trace_id}' not found.")
    return item


@router.get("/metrics", response_model=ObservabilityMetricsResponse)
def get_metrics(request: Request) -> ObservabilityMetricsResponse:
    """Aggregate latency, token usage, cost, guardrail block counts, and feedback KPIs."""
    return request.app.state.observability.repo.get_metrics()
