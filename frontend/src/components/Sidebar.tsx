export type NavTab = "workspace" | "history" | "schema" | "metrics";

interface Props {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  historyCount: number;
  tableCount: number;
  metricCount: number;
}

export function Sidebar({
  activeTab,
  onSelectTab,
  historyCount,
  tableCount,
  metricCount,
}: Props) {
  const navItems: { id: NavTab; label: string; count?: number }[] = [
    { id: "workspace", label: "Workspace" },
    { id: "history", label: "Trace history", count: historyCount },
    { id: "schema", label: "Schema catalog", count: tableCount },
    { id: "metrics", label: "Semantic layer", count: metricCount },
  ];

  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <div className="brand-square">SQL</div>
        <span className="brand-name">Agentic SQL</span>
      </div>

      <div className="nav-label">Navigation</div>

      {navItems.map((item) => (
        <button
          key={item.id}
          type="button"
          className={`nav-item ${activeTab === item.id ? "active" : ""}`}
          onClick={() => onSelectTab(item.id)}
        >
          <span>{item.label}</span>
          {item.count !== undefined && <span className="nav-count">{item.count}</span>}
        </button>
      ))}
    </aside>
  );
}
