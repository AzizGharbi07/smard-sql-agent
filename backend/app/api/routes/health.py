from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])


@router.get("/health")
def health(request: Request) -> dict[str, object]:
    """Lightweight liveness probe returning active guardrail and observability posture."""
    settings = request.app.state.settings
    return {
        "status": "ok",
        "service": settings.app_name,
        "llm_provider": settings.llm_provider,
        "sql_max_rows": settings.sql_max_rows,
        "sql_timeout_ms": settings.sql_timeout_ms,
        "langfuse_enabled": settings.langfuse_enabled,
        "read_only_mode": True,
    }


@router.get("/ready")
def ready(request: Request) -> JSONResponse:
    """Readiness probe verifying database connectivity when configured."""
    executor = getattr(request.app.state, "analytics_executor", None)
    if executor is None:
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "ready", "database": "unconfigured"},
        )
    ok, detail = executor.check_connection()
    if not ok:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "database": detail},
        )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"status": "ready", "database": detail},
    )
