"""Observability service combining PostgreSQL `agent_ops` persistence and Langfuse export."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import httpx
import structlog

from app.core.config import Settings
from app.db.ops import TraceRepository
from app.schemas.agent import QueryResponse

logger = structlog.get_logger(__name__)


class LangfuseExporter:
    """Lightweight HTTP exporter to self-hosted Langfuse v2 `/api/public/ingestion`.

    Avoids heavy OTel transitive conflicts and fails open so an unreachable Langfuse
    container never breaks user queries.
    """

    def __init__(self, settings: Settings) -> None:
        self._enabled = (
            settings.langfuse_enabled
            and bool(settings.langfuse_public_key.strip())
            and bool(settings.langfuse_secret_key.strip())
        )
        self._host = settings.langfuse_host.rstrip("/")
        self._public_key = settings.langfuse_public_key
        self._secret_key = settings.langfuse_secret_key

    @property
    def enabled(self) -> bool:
        return self._enabled

    def trace_url(self, trace_id: str) -> str | None:
        if not self._enabled:
            return None
        return f"{self._host}/trace/{trace_id}"

    def export(self, response: QueryResponse) -> str | None:
        if not self._enabled:
            return None

        now_iso = datetime.now(UTC).isoformat()
        batch: list[dict[str, object]] = [
            {
                "id": str(uuid.uuid4()),
                "type": "trace-create",
                "timestamp": now_iso,
                "body": {
                    "id": response.trace_id,
                    "name": "smard-text-to-sql",
                    "input": {"question": response.question, "language": response.language},
                    "output": {
                        "status": response.status,
                        "validated_sql": response.validated_sql,
                        "row_count": response.row_count,
                        "answer_summary": response.answer_summary,
                    },
                    "metadata": {
                        "llm_provider": response.llm_provider,
                        "model_name": response.model_name,
                        "retry_count": response.retry_count,
                        "total_cost_usd": response.total_cost_usd,
                    },
                    "tags": [response.status, response.llm_provider, "smard-sql-agent"],
                },
            }
        ]
        for span in response.spans:
            batch.append(
                {
                    "id": str(uuid.uuid4()),
                    "type": "span-create",
                    "timestamp": span.started_at,
                    "body": {
                        "id": span.span_id,
                        "traceId": response.trace_id,
                        "name": span.node_name,
                        "startTime": span.started_at,
                        "metadata": {
                            **span.metadata,
                            "status": span.status,
                            "latency_ms": span.latency_ms,
                            "prompt_tokens": span.prompt_tokens,
                            "completion_tokens": span.completion_tokens,
                            "cost_usd": span.cost_usd,
                        },
                        "level": "ERROR" if span.status in ("blocked", "error") else "DEFAULT",
                        "statusMessage": span.error_message,
                    },
                }
            )

        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.post(
                    f"{self._host}/api/public/ingestion",
                    auth=(self._public_key, self._secret_key),
                    json={"batch": batch},
                )
                resp.raise_for_status()
            return self.trace_url(response.trace_id)
        except Exception as exc:
            logger.warning("langfuse_export_failed", trace_id=response.trace_id, error=str(exc))
            return None


class ObservabilityService:
    """Coordinates trace persistence, optional Langfuse export, and aggregate KPIs."""

    def __init__(self, repo: TraceRepository, langfuse: LangfuseExporter) -> None:
        self._repo = repo
        self._langfuse = langfuse

    @property
    def repo(self) -> TraceRepository:
        return self._repo

    def record(self, response: QueryResponse) -> QueryResponse:
        trace_url = self._langfuse.export(response)
        final = response.model_copy(update={"langfuse_trace_url": trace_url})
        try:
            self._repo.save_trace(final)
        except Exception as exc:
            logger.warning("ops_trace_persist_failed", trace_id=final.trace_id, error=str(exc))
        return final
