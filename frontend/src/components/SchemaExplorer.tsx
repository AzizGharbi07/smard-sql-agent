import { Database, Lock } from "lucide-react";
import type { CatalogResponse } from "../api/client";

interface SchemaExplorerProps {
  catalog: CatalogResponse | null;
}

export function SchemaExplorer({ catalog }: SchemaExplorerProps) {
  if (!catalog) {
    return (
      <section className="card">
        <p className="muted-label">Loading Project 1 SMARD schema catalog...</p>
      </section>
    );
  }

  return (
    <section className="workspace-grid">
      <div className="card">
        <div className="card-header">
          <div className="status-title">
            <Database size={18} className="text-emerald" />
            <h2>Project 1 SMARD Database Allowlist</h2>
          </div>
          <span className="badge badge-emerald">{catalog.tables.length} objects</span>
        </div>
        <div className="guardrail-details">
          <div>
            <strong>Allowed schemas:</strong> {catalog.allowed_schemas.join(", ")}
          </div>
          <div>
            <Lock size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
            <strong>Blocked schemas:</strong> {catalog.forbidden_schemas.join(", ")}
          </div>
        </div>
      </div>

      <div className="schema-grid">
        {catalog.tables.map((table) => (
          <div key={table.full_name} className="card schema-card">
            <div className="card-header">
              <h3 className="mono">{table.full_name}</h3>
              <span className="badge badge-neutral">{table.object_type}</span>
            </div>
            <p className="muted-label">{table.description}</p>
            <div className="col-list">
              {table.columns.map((col) => (
                <div key={col.name} className="col-row">
                  <span className="mono col-name">{col.name}</span>
                  <span className="col-type">{col.data_type}</span>
                  {col.unit && <span className="badge badge-neutral">{col.unit}</span>}
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
