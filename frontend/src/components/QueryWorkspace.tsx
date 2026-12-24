import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ExternalLink,
  Play,
  ShieldAlert,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import {
  apiClient,
  type QueryResponse,
  type SampleQuestion,
} from "../api/client";
import { ChartRenderer } from "./ChartRenderer";

interface QueryWorkspaceProps {
  sampleQuestions: SampleQuestion[];
  initialQuestion?: string;
  onQueryComplete?: () => void;
}

export function QueryWorkspace({
  sampleQuestions,
  initialQuestion = "",
  onQueryComplete,
}: QueryWorkspaceProps) {
  const [question, setQuestion] = useState(initialQuestion);
  const [language, setLanguage] = useState<"auto" | "en" | "de">("auto");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<QueryResponse | null>(null);
  const [feedbackSent, setFeedbackSent] = useState<-1 | 1 | null>(null);

  async function execute(q: string) {
    const trimmed = q.trim();
    if (!trimmed) return;
    setLoading(true);
    setError(null);
    setFeedbackSent(null);
    try {
      const resp = await apiClient.runQuery(trimmed, language);
      setResult(resp);
      onQueryComplete?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run query.");
    } finally {
      setLoading(false);
    }
  }

  async function sendFeedback(rating: -1 | 1) {
    if (!result) return;
    try {
      await apiClient.submitFeedback(result.trace_id, rating);
      setFeedbackSent(rating);
    } catch {
      // Keep UI responsive even if feedback fails
    }
  }

  return (
    <section className="workspace-grid">
      <div className="card">
        <div className="card-header">
          <h2>Ask the German Energy Database</h2>
          <select
            aria-label="Response language"
            value={language}
            onChange={(e) => setLanguage(e.target.value as "auto" | "en" | "de")}
            className="select-input"
          >
            <option value="auto">Auto (EN/DE)</option>
            <option value="en">English</option>
            <option value="de">Deutsch</option>
          </select>
        </div>

        <form
          className="query-form"
          onSubmit={(e) => {
            e.preventDefault();
            void execute(question);
          }}
        >
          <input
            type="text"
            className="text-input"
            placeholder="e.g. Which hours had negative DE-LU day-ahead electricity prices?"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <button type="submit" className="btn-primary" disabled={loading || !question.trim()}>
            <Play size={15} />
            <span>{loading ? "Running..." : "Run Agent"}</span>
          </button>
        </form>

        <div className="preset-chips">
          {sampleQuestions.map((item) => (
            <button
              key={item.label}
              type="button"
              className={`chip ${item.category === "security" ? "chip-danger" : ""}`}
              onClick={() => {
                setQuestion(item.question);
                void execute(item.question);
              }}
            >
              {item.category === "security" && <ShieldAlert size={12} />}
              <span>{item.label}</span>
            </button>
          ))}
        </div>

        {error && (
          <div className="alert alert-danger" role="alert">
            <AlertTriangle size={16} />
            <span>{error}</span>
          </div>
        )}
      </div>

      {result && (
        <>
          <div className={`card ${result.status === "blocked" ? "border-danger" : "border-emerald"}`}>
            <div className="card-header">
              <div className="status-title">
                {result.status === "completed" ? (
                  <CheckCircle2 size={18} className="text-emerald" />
                ) : (
                  <ShieldAlert size={18} className="text-danger" />
                )}
                <h3>
                  {result.status === "completed"
                    ? "Verified Read-Only Result"
                    : result.status === "blocked"
                      ? "Blocked by SQL AST Guardrail"
                      : "Execution Error"}
                </h3>
              </div>
              <div className="meta-inline">
                <span className="badge badge-neutral">
                  <Clock size={12} /> {result.total_latency_ms.toFixed(1)} ms
                </span>
                <span className="badge badge-neutral">
                  {result.prompt_tokens + result.completion_tokens} tok
                </span>
                <span className="badge badge-neutral">
                  ${result.total_cost_usd.toFixed(5)}
                </span>
                {result.langfuse_trace_url && (
                  <a
                    href={result.langfuse_trace_url}
                    target="_blank"
                    rel="noreferrer"
                    className="badge badge-amber"
                  >
                    Langfuse <ExternalLink size={11} />
                  </a>
                )}
              </div>
            </div>

            <p className="answer-summary">{result.answer_summary}</p>

            {result.status === "completed" && (
              <div className="feedback-row">
                <span className="muted-label">Was this SQL &amp; answer helpful?</span>
                <button
                  type="button"
                  className={`icon-btn ${feedbackSent === 1 ? "selected-ok" : ""}`}
                  aria-label="Thumbs up"
                  onClick={() => void sendFeedback(1)}
                >
                  <ThumbsUp size={14} />
                </button>
                <button
                  type="button"
                  className={`icon-btn ${feedbackSent === -1 ? "selected-bad" : ""}`}
                  aria-label="Thumbs down"
                  onClick={() => void sendFeedback(-1)}
                >
                  <ThumbsDown size={14} />
                </button>
                {feedbackSent !== null && (
                  <span className="muted-label">Feedback recorded in trace.</span>
                )}
              </div>
            )}

            {result.chart_spec && result.rows.length > 0 && (
              <ChartRenderer spec={result.chart_spec} rows={result.rows} />
            )}

            {result.rows.length > 0 && (
              <div className="table-wrap">
                <div className="table-meta">
                  <span>
                    Showing {result.row_count} row(s)
                    {result.truncated ? " (truncated at LIMIT cap)" : ""}
                  </span>
                  {result.retry_count > 0 && (
                    <span className="badge badge-amber">
                      Self-corrected ({result.retry_count} retry)
                    </span>
                  )}
                </div>
                <table>
                  <thead>
                    <tr>
                      {result.columns.map((col) => (
                        <th key={col}>{col}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {result.rows.slice(0, 25).map((row, idx) => (
                      <tr key={idx}>
                        {result.columns.map((col) => (
                          <td key={col}>{String(row[col] ?? "null")}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="two-col">
            <div className="card">
              <div className="card-header">
                <h3>SQL &amp; AST Guardrail Report</h3>
                {result.guardrail?.passed ? (
                  <span className="badge badge-emerald">
                    <ShieldCheck size={12} /> PASSED
                  </span>
                ) : (
                  <span className="badge badge-danger">
                    <ShieldAlert size={12} /> {result.guardrail?.severity.toUpperCase()}
                  </span>
                )}
              </div>
              <pre className="sql-block">
                {result.validated_sql ?? result.generated_sql ?? "-- no SQL generated --"}
              </pre>
              {result.guardrail && (
                <div className="guardrail-details">
                  <div>
                    <strong>Referenced tables:</strong>{" "}
                    {result.guardrail.referenced_tables.length
                      ? result.guardrail.referenced_tables.join(", ")
                      : "none"}
                  </div>
                  <div>
                    <strong>Row limit:</strong>{" "}
                    {result.guardrail.applied_limit ?? "n/a"}{" "}
                    {result.guardrail.limit_enforced ? "(auto-enforced)" : "(within cap)"}
                  </div>
                  {result.guardrail.violation_code && (
                    <div className="text-danger">
                      <strong>Violation:</strong> {result.guardrail.violation_code} —{" "}
                      {result.guardrail.reason}
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="card">
              <div className="card-header">
                <h3>LangGraph Execution Trace</h3>
                <span className="badge badge-neutral">{result.spans.length} steps</span>
              </div>
              <div className="span-list">
                {result.spans.map((span) => (
                  <div key={span.span_id} className={`span-item span-${span.status}`}>
                    <div className="span-top">
                      <span className="span-node">
                        {span.step_order}. {span.node_name}
                      </span>
                      <span className={`badge badge-status-${span.status}`}>
                        {span.status} · {span.latency_ms.toFixed(1)} ms
                      </span>
                    </div>
                    {span.error_message && (
                      <p className="span-error">{span.error_message}</p>
                    )}
                    <div className="span-meta">
                      {span.prompt_tokens > 0 && (
                        <span>
                          {span.prompt_tokens} in / {span.completion_tokens} out tok
                        </span>
                      )}
                      {span.cost_usd > 0 && <span>${span.cost_usd.toFixed(5)}</span>}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
