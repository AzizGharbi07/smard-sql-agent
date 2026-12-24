export interface HealthStatus {
  status: string;
  service: string;
  llm_provider: string;
  sql_max_rows: number;
  sql_timeout_ms: number;
  langfuse_enabled: boolean;
  read_only_mode: boolean;
}

export interface ColumnInfo {
  name: string;
  data_type: string;
  description: string;
  unit: string | null;
}

export interface TableSchemaInfo {
  schema_name: string;
  table_name: string;
  full_name: string;
  object_type: "table" | "view";
  description: string;
  keywords: string[];
  columns: ColumnInfo[];
}

export interface SampleQuestion {
  label: string;
  question: string;
  language: "en" | "de";
  category: "analytics" | "quality" | "security";
}

export interface CatalogResponse {
  allowed_schemas: string[];
  forbidden_schemas: string[];
  tables: TableSchemaInfo[];
  sample_questions: SampleQuestion[];
}

export interface SqlGuardrailReport {
  passed: boolean;
  original_sql: string;
  validated_sql: string | null;
  severity: "ok" | "recoverable_error" | "security_block";
  violation_code: string | null;
  reason: string | null;
  referenced_tables: string[];
  limit_enforced: boolean;
  applied_limit: number | null;
  checks_run: string[];
}

export interface ChartSpec {
  chart_type: "line" | "bar" | "area" | "kpi" | "table";
  title: string;
  x_key: string | null;
  y_keys: string[];
  y_unit: string | null;
}

export interface StepSpan {
  span_id: string;
  step_order: number;
  node_name: string;
  status: "ok" | "blocked" | "error" | "retried";
  started_at: string;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  metadata: Record<string, unknown>;
  error_message: string | null;
}

export interface QueryResponse {
  trace_id: string;
  status: "completed" | "blocked" | "error";
  question: string;
  language: string;
  answer_summary: string;
  generated_sql: string | null;
  validated_sql: string | null;
  guardrail: SqlGuardrailReport | null;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  truncated: boolean;
  chart_spec: ChartSpec | null;
  follow_up_questions: string[];
  spans: StepSpan[];
  retry_count: number;
  total_latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_cost_usd: number;
  llm_provider: string;
  model_name: string;
  langfuse_trace_url: string | null;
}

export interface TraceSummary {
  trace_id: string;
  created_at: string;
  question: string;
  language: string;
  status: "completed" | "blocked" | "error";
  llm_provider: string;
  model_name: string;
  guardrail_passed: boolean;
  blocked_reason: string | null;
  row_count: number;
  retry_count: number;
  total_latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_cost_usd: number;
  langfuse_trace_url: string | null;
}

export interface FeedbackItem {
  feedback_id: string;
  trace_id: string;
  rating: -1 | 1;
  comment: string | null;
  created_at: string;
}

export interface TraceDetail extends TraceSummary {
  generated_sql: string | null;
  validated_sql: string | null;
  answer_summary: string | null;
  chart_spec: ChartSpec | null;
  spans: StepSpan[];
  feedback: FeedbackItem[];
}

export interface ObservabilityMetrics {
  total_queries: number;
  completed_queries: number;
  blocked_queries: number;
  error_queries: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  total_cost_usd: number;
  avg_retries: number;
  positive_feedback: number;
  negative_feedback: number;
  guardrail_block_reasons: Record<string, number>;
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`HTTP ${resp.status}: ${text || resp.statusText}`);
  }
  return (await resp.json()) as T;
}

export const apiClient = {
  getHealth: () => fetchJson<HealthStatus>("/health"),
  getSchema: () => fetchJson<CatalogResponse>("/api/v1/schema"),
  runQuery: (question: string, language: "auto" | "en" | "de" = "auto") =>
    fetchJson<QueryResponse>("/api/v1/query", {
      method: "POST",
      body: JSON.stringify({ question, language }),
    }),
  validateSql: (sql: string, max_rows?: number) =>
    fetchJson<SqlGuardrailReport>("/api/v1/query/validate", {
      method: "POST",
      body: JSON.stringify({ sql, max_rows }),
    }),
  listTraces: (limit = 50, status?: string) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (status) params.set("status", status);
    return fetchJson<TraceSummary[]>(`/api/v1/traces?${params.toString()}`);
  },
  getTrace: (traceId: string) => fetchJson<TraceDetail>(`/api/v1/traces/${traceId}`),
  submitFeedback: (traceId: string, rating: -1 | 1, comment?: string) =>
    fetchJson<FeedbackItem>(`/api/v1/traces/${traceId}/feedback`, {
      method: "POST",
      body: JSON.stringify({ rating, comment }),
    }),
  getMetrics: () => fetchJson<ObservabilityMetrics>("/api/v1/metrics"),
};
