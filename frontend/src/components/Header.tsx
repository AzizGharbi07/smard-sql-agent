import { Activity, Database, Lock, ShieldCheck, Terminal, Zap } from "lucide-react";
import type { HealthStatus } from "../api/client";

export type TabId = "ask" | "sandbox" | "schema" | "observability";

interface HeaderProps {
  activeTab: TabId;
  onSelectTab: (tab: TabId) => void;
  health: HealthStatus | null;
}

const TABS: { id: TabId; label: string; icon: typeof Zap }[] = [
  { id: "ask", label: "Ask Agent", icon: Zap },
  { id: "sandbox", label: "SQL Sandbox", icon: Terminal },
  { id: "schema", label: "Schema Explorer", icon: Database },
  { id: "observability", label: "Observability", icon: Activity },
];

export function Header({ activeTab, onSelectTab, health }: HeaderProps) {
  return (
    <header className="app-header">
      <div className="header-top">
        <div className="brand">
          <div className="brand-mark">
            <ShieldCheck size={20} />
          </div>
          <div>
            <h1>SMARD SQL Agent</h1>
            <p className="subtitle">
              Guardrailed Text-to-SQL &amp; Observability for Project 1 Energy Data
            </p>
          </div>
        </div>
        <div className="status-pills">
          <span className="pill pill-emerald">
            <Lock size={13} />
            smard_ro (READ ONLY)
          </span>
          <span className="pill pill-slate">
            LLM: {health?.llm_provider ?? "mock"}
          </span>
          <span className={`pill ${health?.langfuse_enabled ? "pill-amber" : "pill-muted"}`}>
            Langfuse: {health?.langfuse_enabled ? "on" : "local ops"}
          </span>
        </div>
      </div>

      <nav className="tab-nav" aria-label="Workspace sections">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            className={`tab-btn ${activeTab === id ? "active" : ""}`}
            onClick={() => onSelectTab(id)}
          >
            <Icon size={15} />
            <span>{label}</span>
          </button>
        ))}
      </nav>
    </header>
  );
}
