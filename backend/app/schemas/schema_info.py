from typing import Literal

from pydantic import BaseModel, Field


class ColumnInfo(BaseModel):
    name: str
    data_type: str
    description: str
    unit: str | None = None


class TableSchemaInfo(BaseModel):
    schema_name: str
    table_name: str
    full_name: str
    object_type: Literal["table", "view"]
    description: str
    keywords: list[str] = Field(default_factory=list)
    columns: list[ColumnInfo] = Field(default_factory=list)


class SampleQuestion(BaseModel):
    label: str
    question: str
    language: Literal["en", "de"]
    category: Literal["analytics", "quality", "security"]


class CatalogResponse(BaseModel):
    allowed_schemas: list[str]
    forbidden_schemas: list[str]
    tables: list[TableSchemaInfo]
    sample_questions: list[SampleQuestion]


class SqlValidationRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=8000)
    max_rows: int | None = Field(default=None, ge=1, le=1000)


class SqlGuardrailReport(BaseModel):
    passed: bool
    original_sql: str
    validated_sql: str | None = None
    severity: Literal["ok", "recoverable_error", "security_block"] = "ok"
    violation_code: str | None = None
    reason: str | None = None
    referenced_tables: list[str] = Field(default_factory=list)
    limit_enforced: bool = False
    applied_limit: int | None = None
    checks_run: list[str] = Field(default_factory=list)
