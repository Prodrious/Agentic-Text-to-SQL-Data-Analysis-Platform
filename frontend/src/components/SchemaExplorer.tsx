import { useState } from "react";
import type { SchemaResponse } from "../types";

interface Props {
  schema: SchemaResponse | null;
}

export function SchemaExplorer({ schema }: Props) {
  const [filter, setFilter] = useState("");
  if (!schema) return <div style={{ padding: 24 }}>Loading 80-table catalog...</div>;

  const q = filter.toLowerCase();

  return (
    <div>
      <div style={{ padding: "16px 24px 0", display: "flex", gap: 12, alignItems: "center" }}>
        <input
          className="query-input"
          style={{ maxWidth: 420 }}
          placeholder="Filter 80 tables or columns (e.g. orders, pii, mrr, subscriptions)..."
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
        <span style={{ fontSize: 13, color: "#93a1c8" }}>
          {schema.total_tables} Tables · {schema.semantic_metrics.length} Canonical Semantic Metrics
        </span>
      </div>

      <div style={{ padding: "16px 24px 0" }}>
        <div className="card">
          <h3 className="card-title">Semantic Layer Metrics</h3>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(270px, 1fr))", gap: 10 }}>
            {schema.semantic_metrics.map((m) => (
              <div key={m.name} className="trace-item">
                <div className="trace-head">
                  <span style={{ color: "#60a5fa" }}>{m.display_name}</span>
                  <span style={{ color: "#93a1c8" }}>{m.unit}</span>
                </div>
                <div className="trace-detail" style={{ marginBottom: 4 }}>{m.description}</div>
                <code style={{ fontSize: 11, color: "#a7f3d0" }}>{m.sql_expression}</code>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="schema-grid">
        {schema.domains.map((dom) => {
          const matchingTables = dom.tables.filter(
            (t) =>
              !q ||
              t.name.toLowerCase().includes(q) ||
              t.description.toLowerCase().includes(q) ||
              t.columns.some((c) => c.name.toLowerCase().includes(q)),
          );
          if (!matchingTables.length) return null;
          return (
            <div key={dom.domain} className="card" style={{ marginBottom: 0 }}>
              <h3 className="card-title">
                <span>{dom.domain}</span>
                <span>{matchingTables.length} tables</span>
              </h3>
              <div className="trace-list">
                {matchingTables.map((t) => (
                  <div key={t.name} className="trace-item">
                    <div className="trace-head">
                      <span>{t.name}</span>
                      {t.has_pii && <span style={{ color: "#fbbf24", fontSize: 11 }}>PII Protected</span>}
                    </div>
                    <div className="trace-detail" style={{ marginBottom: 4 }}>{t.description}</div>
                    <div style={{ fontSize: 11, color: "#7dd3fc" }}>
                      {t.columns.map((c) => (c.pii_type ? `${c.name}[${c.pii_type}]` : c.name)).join(", ")}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
