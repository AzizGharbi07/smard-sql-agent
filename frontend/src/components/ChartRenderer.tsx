import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ChartSpec } from "../api/client";

const COLORS = ["#10b981", "#f59e0b", "#38bdf8", "#a78bfa"];

function formatTick(value: unknown): string {
  if (typeof value === "string") {
    if (value.length >= 16 && value.includes("T")) {
      return value.slice(5, 16).replace("T", " ");
    }
    if (value.length >= 10) {
      return value.slice(0, 10);
    }
    return value;
  }
  return String(value ?? "");
}

interface ChartRendererProps {
  spec: ChartSpec;
  rows: Record<string, unknown>[];
}

export function ChartRenderer({ spec, rows }: ChartRendererProps) {
  if (!rows.length || spec.chart_type === "table") {
    return null;
  }

  if (spec.chart_type === "kpi") {
    const first = rows[0];
    return (
      <div className="kpi-grid" data-testid="kpi-chart">
        {spec.y_keys.map((key) => (
          <div className="kpi-card" key={key}>
            <span className="kpi-label">{key.replace(/_/g, " ")}</span>
            <span className="kpi-value">{String(first[key] ?? "—")}</span>
          </div>
        ))}
      </div>
    );
  }

  const xKey = spec.x_key ?? Object.keys(rows[0])[0];
  const yKeys = spec.y_keys.filter((k) => k in rows[0]);
  if (!yKeys.length) {
    return null;
  }

  return (
    <div className="chart-panel" data-testid={`chart-${spec.chart_type}`}>
      <div className="chart-header">
        <h4>{spec.title}</h4>
        {spec.y_unit && <span className="badge badge-neutral">{spec.y_unit}</span>}
      </div>
      <div className="chart-container">
        <ResponsiveContainer width="100%" height={270}>
          {spec.chart_type === "bar" ? (
            <BarChart data={rows}>
              <CartesianGrid strokeDasharray="3 3" stroke="#243044" />
              <XAxis
                dataKey={xKey}
                tickFormatter={formatTick}
                stroke="#94a3b8"
                fontSize={11}
              />
              <YAxis stroke="#94a3b8" fontSize={11} />
              <Tooltip
                contentStyle={{
                  background: "#0f172a",
                  border: "1px solid #334155",
                  borderRadius: 8,
                  color: "#e2e8f0",
                }}
              />
              <Legend />
              {yKeys.map((key, idx) => (
                <Bar
                  key={key}
                  dataKey={key}
                  fill={COLORS[idx % COLORS.length]}
                  radius={[4, 4, 0, 0]}
                />
              ))}
            </BarChart>
          ) : spec.chart_type === "area" ? (
            <AreaChart data={rows}>
              <CartesianGrid strokeDasharray="3 3" stroke="#243044" />
              <XAxis
                dataKey={xKey}
                tickFormatter={formatTick}
                stroke="#94a3b8"
                fontSize={11}
              />
              <YAxis stroke="#94a3b8" fontSize={11} />
              <Tooltip
                contentStyle={{
                  background: "#0f172a",
                  border: "1px solid #334155",
                  borderRadius: 8,
                  color: "#e2e8f0",
                }}
              />
              <Legend />
              {yKeys.map((key, idx) => (
                <Area
                  key={key}
                  type="monotone"
                  dataKey={key}
                  stroke={COLORS[idx % COLORS.length]}
                  fill={COLORS[idx % COLORS.length]}
                  fillOpacity={0.18}
                />
              ))}
            </AreaChart>
          ) : (
            <LineChart data={rows}>
              <CartesianGrid strokeDasharray="3 3" stroke="#243044" />
              <XAxis
                dataKey={xKey}
                tickFormatter={formatTick}
                stroke="#94a3b8"
                fontSize={11}
              />
              <YAxis stroke="#94a3b8" fontSize={11} />
              <Tooltip
                contentStyle={{
                  background: "#0f172a",
                  border: "1px solid #334155",
                  borderRadius: 8,
                  color: "#e2e8f0",
                }}
              />
              <Legend />
              {yKeys.map((key, idx) => (
                <Line
                  key={key}
                  type="monotone"
                  dataKey={key}
                  stroke={COLORS[idx % COLORS.length]}
                  strokeWidth={2}
                  dot={false}
                />
              ))}
            </LineChart>
          )}
        </ResponsiveContainer>
      </div>
    </div>
  );
}
