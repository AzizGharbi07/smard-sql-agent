from fastapi import APIRouter, Request

from app.schemas.schema_info import SqlGuardrailReport, SqlValidationRequest

router = APIRouter(prefix="/api/v1/query", tags=["query"])


@router.post("/validate", response_model=SqlGuardrailReport)
def validate_sql(payload: SqlValidationRequest, request: Request) -> SqlGuardrailReport:
    """Dry-run the multi-layer PostgreSQL AST guardrail without executing SQL."""
    return request.app.state.guardrail.validate(payload.sql, max_rows=payload.max_rows)
