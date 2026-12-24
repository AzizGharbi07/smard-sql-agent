import { useEffect, useState } from "react";
import { Activity, ExternalLink, RefreshCw } from "lucide-react";
import {
  apiClient,
  type ObservabilityMetrics,
  type TraceDetail,
  type TraceSummary,
} from "../api/client";

interface ObservabilityViewProps {
  refreshToken: number;
}

export function ObservabilityView({ refreshToken }: ObservabilityViewProps) {
  const [metrics, setMetrics] = useState<ObservabilityMetrics | null>(null);
  const [traces, setTraces] = useState<TraceSummary[]>([]);
  const [selected, setSelected] = useState<TraceDetail | null>(null);
  const [loading, setLoading] = useState(false);

  async function load() {
    setLoading(true);
    try {
      const [m, t] = await Promise.all([apiClient.getMetrics(), apiClient.listTraces(50)]);
      setMetrics(m);
      setTraces(t);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [refreshToken]);

  async function openDetail(traceId: string) {
    const detail = await apiClient.getTrace(traceId);
    setSelected(detail);
  }

  return (
    <section className="workspace-grid">
      <div className="card">
        <div className="card-header">
          <div className="status-title">
            <Activity size={18} className="text-emerald" />
            <h2>Observability &amp; Cost Telemetry</h2>
          </div>
          <button type="button" className="btn-secondary" onClick={() => void load()}>
            <RefreshCw size={14} className={loading ? "spin" : ""} />
            <span>Refresh</span>
          </button>
        </div>

        {metrics && (
          <div className="kpi-grid">
            <div className="kpi-card">
              <span className="kpi-label">Total Queries</span>
              <span className="kpi-value">{metrics.total_queries}</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Guardrail Blocks</span>
              <span className="kpi-value text-danger">{metrics.blocked_queries}</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Avg / p95 Latency</span>
              <span className="kpi-value">
                {metrics.avg_latency_ms.toFixed(0)} / {metrics.p95_latency_ms.toFixed(0)} ms
              </span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Total Tokens / Cost</span>
              <span className="kpi-value">
                {metrics.total_prompt_tokens + metrics.total_completion_tokens} · $
                {metrics.total_cost_usd.toFixed(4)}
              </span>
            </div>
          </div>
        )}
      </div>

      <div className="two-col">
        <div className="card">
          <div className="card-header">
            <h3>Recent Execution Traces</h3>
            <span className="badge badge-neutral">{traces.length} traces</span>
          </div>
          {traces.length === 0 ? (
            <p className="muted-label">No traces recorded yet. Run a query in Ask Agent.</p>
          ) : (
            <div className="trace-list">
              {traces.map((t) => (
                <button
                  key={t.trace_id}
                  type="button"
                  className={`trace-row ${selected?.trace_id === t.trace_id ? "active" : ""}`}
                  onClick={() => void openDetail(t.trace_id)}
                >
                  <div className="trace-row-top">
                    <span className="trace-q">{t.question}</span>
                    <span className={`badge badge-status-${t.status}`}>{t.status}</span>
                  </div>
                  <div className="span-meta">
                    <span>{t.total_latency_ms.toFixed(1)} ms</span>
                    <span>{t.prompt_tokens + t.completion_tokens} tok</span>
                    <span>${t.total_cost_usd.toFixed(5)}</span>
                    {t.retry_count > 0 && <span>{t.retry_count} retry</span>}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <h3>Trace Detail Waterfall</h3>
            {selected?.langfuse_trace_url && (
              <a
                href={selected.langfuse_trace_url}
                target="_blank"
                rel="noreferrer"
                className="badge badge-amber"
              >
                Open in Langfuse <ExternalLink size={11} />
              </a>
            )}
          </div>
          {!selected ? (
            <p className="muted-label">Select a trace to inspect its LangGraph step spans and SQL.</p>
          ) : (
            <>
              <p className="answer-summary">{selected.answer_summary}</p>
              <pre className="sql-block">
                {selected.validated_sql ?? selected.generated_sql ?? "-- no SQL --"}
              </pre>
              <div className="span-list">
                {selected.spans.map((s) => (
                  <div key={s.span_id} className={`span-item span-${s.status}`}>
                    <div className="span-top">
                      <span className="span-node">
                        {s.step_order}. {s.node_name}
                      </span>
                      <span className={`badge badge-status-${s.status}`}>
                        {s.latency_ms.toFixed(1)} ms
                      </span>
                    </div>
                    {s.error_message && <p className="span-error">{s.error_message}</p>}
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
