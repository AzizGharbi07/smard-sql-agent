import { useEffect, useState } from "react";
import { apiClient, type CatalogResponse, type HealthStatus } from "./api/client";
import { Header, type TabId } from "./components/Header";
import { ObservabilityView } from "./components/ObservabilityView";
import { QueryWorkspace } from "./components/QueryWorkspace";
import { SchemaExplorer } from "./components/SchemaExplorer";
import { SqlSandboxLab } from "./components/SqlSandboxLab";

export function App() {
  const [activeTab, setActiveTab] = useState<TabId>("ask");
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [catalog, setCatalog] = useState<CatalogResponse | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);

  useEffect(() => {
    void apiClient.getHealth().then(setHealth).catch(() => setHealth(null));
    void apiClient.getSchema().then(setCatalog).catch(() => setCatalog(null));
  }, []);

  return (
    <div className="app-shell">
      <Header activeTab={activeTab} onSelectTab={setActiveTab} health={health} />
      <main className="main-content">
        {activeTab === "ask" && (
          <QueryWorkspace
            sampleQuestions={catalog?.sample_questions ?? []}
            onQueryComplete={() => setRefreshToken((n) => n + 1)}
          />
        )}
        {activeTab === "sandbox" && <SqlSandboxLab />}
        {activeTab === "schema" && <SchemaExplorer catalog={catalog} />}
        {activeTab === "observability" && <ObservabilityView refreshToken={refreshToken} />}
      </main>
    </div>
  );
}
