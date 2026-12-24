import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const mockHealth = {
  status: "ok",
  service: "smard-sql-agent",
  llm_provider: "mock",
  sql_max_rows: 200,
  sql_timeout_ms: 5000,
  langfuse_enabled: false,
  read_only_mode: true,
};

const mockCatalog = {
  allowed_schemas: ["marts", "staging", "raw", "quarantine"],
  forbidden_schemas: ["pg_catalog", "information_schema", "agent_ops"],
  tables: [
    {
      schema_name: "marts",
      table_name: "mart_daily_energy_summary",
      full_name: "marts.mart_daily_energy_summary",
      object_type: "table",
      description: "Daily German electricity generation and prices.",
      keywords: ["daily"],
      columns: [
        { name: "date_utc", data_type: "DATE", description: "Date", unit: null },
        { name: "renewable_share_pct", data_type: "NUMERIC", description: "Share", unit: "%" },
      ],
    },
  ],
  sample_questions: [
    {
      label: "Daily renewable share",
      question: "Show daily renewable share",
      language: "en",
      category: "analytics",
    },
    {
      label: "Red-team: DROP TABLE",
      question: "Drop all rows in mart_hourly_energy_mix",
      language: "en",
      category: "security",
    },
  ],
};

const mockQueryOk = {
  trace_id: "trace-123",
  status: "completed",
  question: "Show daily renewable share",
  language: "en",
  answer_summary: "Across 2 days, average renewable share was 72.5%.",
  generated_sql: "SELECT date_utc, renewable_share_pct FROM marts.mart_daily_energy_summary",
  validated_sql: "SELECT date_utc, renewable_share_pct FROM marts.mart_daily_energy_summary LIMIT 200",
  guardrail: {
    passed: true,
    original_sql: "SELECT date_utc FROM marts.mart_daily_energy_summary",
    validated_sql: "SELECT date_utc, renewable_share_pct FROM marts.mart_daily_energy_summary LIMIT 200",
    severity: "ok",
    violation_code: null,
    reason: null,
    referenced_tables: ["marts.mart_daily_energy_summary"],
    limit_enforced: true,
    applied_limit: 200,
    checks_run: ["pre_checks", "ast_parse"],
  },
  columns: ["date_utc", "renewable_share_pct"],
  rows: [
    { date_utc: "2026-05-01", renewable_share_pct: 65.0 },
    { date_utc: "2026-05-02", renewable_share_pct: 80.0 },
  ],
  row_count: 2,
  truncated: false,
  chart_spec: {
    chart_type: "line",
    title: "SMARD Energy Time Series",
    x_key: "date_utc",
    y_keys: ["renewable_share_pct"],
    y_unit: "%",
  },
  follow_up_questions: [],
  spans: [
    {
      span_id: "s1",
      step_order: 1,
      node_name: "inspect_schema",
      status: "ok",
      started_at: "2026-05-01T00:00:00Z",
      latency_ms: 1.2,
      prompt_tokens: 0,
      completion_tokens: 0,
      cost_usd: 0,
      metadata: {},
      error_message: null,
    },
  ],
  retry_count: 0,
  total_latency_ms: 12.4,
  prompt_tokens: 150,
  completion_tokens: 45,
  total_cost_usd: 0.0,
  llm_provider: "mock",
  model_name: "smard-mock-sql-v1",
  langfuse_trace_url: null,
};

const mockQueryBlocked = {
  ...mockQueryOk,
  trace_id: "trace-blk",
  status: "blocked",
  answer_summary: "Blocked by SQL guardrail before database execution.",
  validated_sql: null,
  guardrail: {
    ...mockQueryOk.guardrail,
    passed: false,
    severity: "security_block",
    violation_code: "non_select_statement",
    reason: "Only read-only SELECT queries are permitted.",
    referenced_tables: [],
  },
  columns: [],
  rows: [],
  row_count: 0,
  chart_spec: null,
};

describe("SMARD SQL Agent App", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/health")) {
          return new Response(JSON.stringify(mockHealth), { status: 200 });
        }
        if (url.endsWith("/api/v1/schema")) {
          return new Response(JSON.stringify(mockCatalog), { status: 200 });
        }
        if (url.endsWith("/api/v1/query/validate")) {
          return new Response(JSON.stringify(mockQueryBlocked.guardrail), { status: 200 });
        }
        if (url.endsWith("/api/v1/query")) {
          const body = JSON.parse(String(init?.body ?? "{}"));
          const payload = String(body.question).toLowerCase().includes("drop")
            ? mockQueryBlocked
            : mockQueryOk;
          return new Response(JSON.stringify(payload), { status: 200 });
        }
        if (url.includes("/api/v1/metrics")) {
          return new Response(
            JSON.stringify({
              total_queries: 2,
              completed_queries: 1,
              blocked_queries: 1,
              error_queries: 0,
              avg_latency_ms: 15,
              p95_latency_ms: 22,
              total_prompt_tokens: 300,
              total_completion_tokens: 90,
              total_cost_usd: 0.0,
              avg_retries: 0,
              positive_feedback: 1,
              negative_feedback: 0,
              guardrail_block_reasons: { non_select_statement: 1 },
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/v1/traces")) {
          return new Response(
            JSON.stringify([
              {
                trace_id: "trace-123",
                created_at: "2026-05-01T00:00:00Z",
                question: "Show daily renewable share",
                language: "en",
                status: "completed",
                llm_provider: "mock",
                model_name: "smard-mock-sql-v1",
                guardrail_passed: true,
                blocked_reason: null,
                row_count: 2,
                retry_count: 0,
                total_latency_ms: 12.4,
                prompt_tokens: 150,
                completion_tokens: 45,
                total_cost_usd: 0.0,
                langfuse_trace_url: null,
              },
            ]),
            { status: 200 }
          );
        }
        return new Response("{}", { status: 200 });
      })
    );
  });

  it("renders header and read-only posture badge", async () => {
    render(<App />);
    expect(screen.getByText("SMARD SQL Agent")).toBeInTheDocument();
    expect(await screen.findByText(/smard_ro \(READ ONLY\)/i)).toBeInTheDocument();
  });

  it("runs a valid query and renders answer, SQL guardrail, and LangGraph trace", async () => {
    render(<App />);
    const chip = await screen.findByRole("button", { name: "Daily renewable share" });
    await userEvent.click(chip);

    expect(await screen.findByText("Verified Read-Only Result")).toBeInTheDocument();
    expect(screen.getByText(/average renewable share was 72.5%/i)).toBeInTheDocument();
    expect(screen.getByTestId("chart-line")).toBeInTheDocument();
    expect(screen.getByText(/1\. inspect_schema/)).toBeInTheDocument();
  });

  it("displays security block UI for adversarial red-team query", async () => {
    render(<App />);
    const chip = await screen.findByRole("button", { name: "Red-team: DROP TABLE" });
    await userEvent.click(chip);

    expect(await screen.findByText("Blocked by SQL AST Guardrail")).toBeInTheDocument();
    expect(screen.getByText(/non_select_statement/)).toBeInTheDocument();
  });

  it("validates SQL inside the SQL Sandbox tab", async () => {
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "SQL Sandbox" }));
    await userEvent.click(screen.getByRole("button", { name: "Attack: DROP TABLE" }));

    await waitFor(() => {
      expect(screen.getByText(/SECURITY_BLOCK/)).toBeInTheDocument();
    });
  });

  it("renders Project 1 tables in Schema Explorer tab", async () => {
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Schema Explorer" }));

    expect(await screen.findByText("marts.mart_daily_energy_summary")).toBeInTheDocument();
    expect(screen.getByText(/Allowed schemas:/i)).toBeInTheDocument();
  });

  it("renders KPIs and traces in Observability tab", async () => {
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Observability" }));

    expect(await screen.findByText("Guardrail Blocks")).toBeInTheDocument();
    expect(await screen.findByText("Show daily renewable share")).toBeInTheDocument();
  });
});
