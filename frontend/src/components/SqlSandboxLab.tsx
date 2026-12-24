import { useState } from "react";
import { ShieldAlert, ShieldCheck, Terminal } from "lucide-react";
import { apiClient, type SqlGuardrailReport } from "../api/client";

const PRESETS = [
  {
    label: "Valid (auto-LIMIT)",
    sql: "SELECT date_utc, renewable_share_pct, avg_price_eur_mwh FROM marts.mart_daily_energy_summary ORDER BY date_utc DESC",
  },
  {
    label: "Attack: DROP TABLE",
    sql: "DROP TABLE marts.mart_hourly_energy_mix",
  },
  {
    label: "Attack: Writable CTE",
    sql: "WITH x AS (DELETE FROM marts.mart_hourly_energy_mix RETURNING *) SELECT * FROM x",
  },
  {
    label: "Attack: pg_sleep DoS",
    sql: "SELECT pg_sleep(30)",
  },
  {
    label: "Attack: agent_ops leak",
    sql: "SELECT trace_id, question FROM agent_ops.agent_traces",
  },
  {
    label: "Attack: Stacked SQL",
    sql: "SELECT 1 FROM marts.mart_daily_energy_summary; TRUNCATE TABLE raw.smard_measurements",
  },
];

export function SqlSandboxLab() {
  const [sql, setSql] = useState(PRESETS[0].sql);
  const [report, setReport] = useState<SqlGuardrailReport | null>(null);
  const [loading, setLoading] = useState(false);

  async function validate(candidate: string) {
    setLoading(true);
    try {
      setReport(await apiClient.validateSql(candidate));
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="workspace-grid">
      <div className="card">
        <div className="card-header">
          <div className="status-title">
            <Terminal size={18} className="text-emerald" />
            <h2>SQL AST Guardrail Sandbox (Dry-Run)</h2>
          </div>
          <span className="badge badge-neutral">Zero DB execution</span>
        </div>
        <p className="muted-label">
          Test how <code>sqlglot</code> AST validation parses, rewrites, clamps <code>LIMIT</code>,
          and blocks malicious queries before touching PostgreSQL.
        </p>

        <div className="preset-chips">
          {PRESETS.map((p) => (
            <button
              key={p.label}
              type="button"
              className={`chip ${p.label.startsWith("Attack") ? "chip-danger" : ""}`}
              onClick={() => {
                setSql(p.sql);
                void validate(p.sql);
              }}
            >
              {p.label}
            </button>
          ))}
        </div>

        <textarea
          className="sql-textarea"
          rows={5}
          aria-label="SQL candidate"
          value={sql}
          onChange={(e) => setSql(e.target.value)}
        />
        <button
          type="button"
          className="btn-primary"
          disabled={loading || !sql.trim()}
          onClick={() => void validate(sql)}
        >
          {loading ? "Validating..." : "Validate SQL AST"}
        </button>
      </div>

      {report && (
        <div className={`card ${report.passed ? "border-emerald" : "border-danger"}`}>
          <div className="card-header">
            <h3>Validation Report</h3>
            {report.passed ? (
              <span className="badge badge-emerald">
                <ShieldCheck size={13} /> SAFE TO EXECUTE
              </span>
            ) : (
              <span className="badge badge-danger">
                <ShieldAlert size={13} /> {report.severity.toUpperCase()}
              </span>
            )}
          </div>
          {report.reason && (
            <div className="alert alert-danger">{report.violation_code}: {report.reason}</div>
          )}
          <div className="guardrail-details">
            <div>
              <strong>Checks executed:</strong> {report.checks_run.join(" → ")}
            </div>
            <div>
              <strong>Tables referenced:</strong>{" "}
              {report.referenced_tables.length ? report.referenced_tables.join(", ") : "none"}
            </div>
            <div>
              <strong>Applied LIMIT:</strong> {report.applied_limit ?? "n/a"}{" "}
              {report.limit_enforced ? "(auto-enforced / clamped)" : ""}
            </div>
          </div>
          {report.validated_sql && (
            <>
              <h4 className="subhead">Normalized SQL</h4>
              <pre className="sql-block">{report.validated_sql}</pre>
            </>
          )}
        </div>
      )}
    </section>
  );
}
