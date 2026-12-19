import { useState } from "react";
import type { SchemaResponse } from "../types";

interface Props {
  schema: SchemaResponse | null;
  mode: "schema" | "metrics";
  onAskQuestion: (question: string) => void;
}

export function SchemaExplorer({ schema, mode, onAskQuestion }: Props) {
  const [filter, setFilter] = useState("");
  const [selectedDomain, setSelectedDomain] = useState<string>("ALL");
  const [piiOnly, setPiiOnly] = useState(false);
  const [expandedTable, setExpandedTable] = useState<string | null>(null);

  if (!schema) {
    return (
      <div className="card">
        <div className="skeleton-line" style={{ width: "40%" }} />
        <div className="skeleton-line" style={{ width: "85%" }} />
      </div>
    );
  }

  const q = filter.toLowerCase();

  if (mode === "metrics") {
    const metrics = schema.semantic_metrics.filter(
      (m) =>
        !q ||
        m.display_name.toLowerCase().includes(q) ||
        m.description.toLowerCase().includes(q) ||
        m.tables.some((t) => t.toLowerCase().includes(q)),
    );

    return (
      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Semantic layer ({metrics.length} metrics)</h2>
          <input
            className="workbench-input"
            style={{ maxWidth: 320, padding: "8px 14px", fontSize: 13 }}
            placeholder="Filter metrics"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </div>
        <div className="cards-grid-3">
          {metrics.map((m) => (
            <div key={m.name} className="trace-item" style={{ marginBottom: 0, padding: 14 }}>
              <div className="trace-head" style={{ marginBottom: 6 }}>
                <span>{m.display_name}</span>
                <span className="badge cached">{m.unit}</span>
              </div>
              <div className="trace-detail" style={{ marginBottom: 8 }}>
                {m.description}
              </div>
              <code style={{ fontSize: 11, color: "var(--green-text)", display: "block", marginBottom: 10 }}>
                {m.sql_expression}
              </code>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <span className="mono" style={{ fontSize: 10.5, color: "var(--muted)" }}>
                  {m.tables.join(", ")}
                </span>
                <button
                  type="button"
                  className="soft-btn active"
                  onClick={() => onAskQuestion(`What is our ${m.display_name}?`)}
                >
                  Run metric
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div>
      <div className="card">
        <div className="card-header">
          <input
            className="workbench-input"
            style={{ maxWidth: 420, padding: "9px 14px", fontSize: 13 }}
            placeholder="Search 80 tables, columns, or descriptions"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
          <label style={{ display: "inline-flex", alignItems: "center", gap: 7, fontSize: 12.5, cursor: "pointer" }}>
            <input type="checkbox" checked={piiOnly} onChange={(e) => setPiiOnly(e.target.checked)} />
            PII-protected tables only
          </label>
        </div>

        <div className="pill-row" style={{ marginBottom: 0 }}>
          <button
            type="button"
            className={`sample-pill ${selectedDomain === "ALL" ? "active" : ""}`}
            onClick={() => setSelectedDomain("ALL")}
          >
            All domains ({schema.total_tables})
          </button>
          {schema.domains.map((dom) => (
            <button
              key={dom.domain}
              type="button"
              className={`sample-pill ${selectedDomain === dom.domain ? "active" : ""}`}
              onClick={() => setSelectedDomain(dom.domain)}
            >
              {dom.domain} ({dom.table_count})
            </button>
          ))}
        </div>
      </div>

      <div className="cards-grid-3">
        {schema.domains
          .filter((dom) => selectedDomain === "ALL" || dom.domain === selectedDomain)
          .map((dom) => {
            const matchingTables = dom.tables.filter((t) => {
              if (piiOnly && !t.has_pii) return false;
              if (!q) return true;
              return (
                t.name.toLowerCase().includes(q) ||
                t.description.toLowerCase().includes(q) ||
                t.columns.some((c) => c.name.toLowerCase().includes(q) || c.description.toLowerCase().includes(q))
              );
            });
            if (!matchingTables.length) return null;

            return (
              <div key={dom.domain} className="card" style={{ marginBottom: 0 }}>
                <div className="card-header">
                  <h3 className="card-title">{dom.domain}</h3>
                  <span className="badge">{matchingTables.length} tables</span>
                </div>
                <div>
                  {matchingTables.map((t) => {
                    const isOpen = expandedTable === t.name;
                    return (
                      <div key={t.name} className="trace-item">
                        <div
                          className="trace-head"
                          style={{ cursor: "pointer" }}
                          onClick={() => setExpandedTable(isOpen ? null : t.name)}
                        >
                          <span className="mono">{t.name}</span>
                          <span style={{ display: "flex", gap: 6, alignItems: "center" }}>
                            {t.has_pii && <span className="badge warn">PII</span>}
                            <span style={{ fontSize: 11, color: "var(--muted)" }}>{t.columns.length} cols</span>
                          </span>
                        </div>
                        <div className="trace-detail" style={{ marginBottom: isOpen ? 8 : 0 }}>
                          {t.description}
                        </div>
                        {isOpen && (
                          <div style={{ marginTop: 8, paddingTop: 8, borderTop: "1px solid var(--border)" }}>
                            {t.columns.map((c) => (
                              <div key={c.name} className="col-row">
                                <span className="mono">
                                  {c.name}
                                  {c.primary_key ? " [PK]" : ""}
                                  {c.foreign_key ? ` -> ${c.foreign_key}` : ""}
                                  {c.pii_type ? ` [PII:${c.pii_type}]` : ""}
                                </span>
                                <span className="mono" style={{ color: "var(--muted)", fontSize: 10.5 }}>
                                  {c.data_type}
                                </span>
                              </div>
                            ))}
                            <div style={{ marginTop: 10 }}>
                              <button
                                type="button"
                                className="soft-btn active"
                                onClick={() => onAskQuestion(`Summarize key metrics from ${t.name}`)}
                              >
                                Query {t.name}
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
      </div>
    </div>
  );
}
