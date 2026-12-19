import { useMemo, useState } from "react";
import type { PipelineStep, TraceRecord } from "../types";

interface Props {
  traces: TraceRecord[];
  total: number;
  loading: boolean;
  error?: string | null;
  onRefresh: () => void;
  onClear: () => void;
  onRerunQuery: (question: string) => void;
}

const STATUS_COLORS: Record<PipelineStep["status"], string> = {
  ok: "var(--green-text)",
  cached: "var(--lavender-text)",
  warn: "var(--warn-text)",
  error: "var(--rose-text)",
  blocked: "var(--rose-text)",
};

function formatStage(stage: string): string {
  const spaced = stage.replace(/_/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

function formatTimestamp(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString();
}

function formatSource(source: TraceRecord["source"]): string {
  if (source === "sse") return "Workspace";
  if (source === "api") return "REST API";
  if (source === "cli") return "CLI";
  return "Pipeline";
}

export function TracingHistory({
  traces,
  total,
  loading,
  error,
  onRefresh,
  onClear,
  onRerunQuery,
}: Props) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "success" | "blocked" | "error">("all");
  const [selectedTraceId, setSelectedTraceId] = useState<string | null>(null);
  const [copiedSql, setCopiedSql] = useState(false);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return traces.filter((t) => {
      if (statusFilter !== "all" && t.status !== statusFilter) return false;
      if (!q) return true;
      return (
        t.question.toLowerCase().includes(q) ||
        t.trace_id.toLowerCase().includes(q) ||
        (t.sql?.toLowerCase().includes(q) ?? false) ||
        t.selected_tables.some((tbl) => tbl.toLowerCase().includes(q))
      );
    });
  }, [traces, search, statusFilter]);

  const activeTrace =
    filtered.find((t) => t.trace_id === selectedTraceId) ?? filtered[0] ?? null;

  const maxStepMs = useMemo(() => {
    if (!activeTrace || activeTrace.steps.length === 0) return 1;
    return Math.max(1, ...activeTrace.steps.map((s) => s.duration_ms));
  }, [activeTrace]);

  const copySql = async () => {
    if (!activeTrace?.sql) return;
    await navigator.clipboard.writeText(activeTrace.sql);
    setCopiedSql(true);
    setTimeout(() => setCopiedSql(false), 1600);
  };

  return (
    <div>
      <div className="card">
        <div className="traces-toolbar">
          <div>
            <h2 className="card-title" style={{ marginBottom: 4 }}>
              Trace history ({total})
            </h2>
            <div className="trace-detail">
              Execution trace for every query run via Workspace, REST API, or CLI.
            </div>
          </div>

          <div className="traces-controls">
            <input
              className="workbench-input"
              style={{ padding: "8px 14px", fontSize: 13, width: 240, minWidth: 180 }}
              placeholder="Search question, SQL, table, or ID"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Filter trace history"
            />
            <div className="pill-row" style={{ marginBottom: 0 }}>
              {(["all", "success", "blocked", "error"] as const).map((st) => (
                <button
                  key={st}
                  type="button"
                  className={`sample-pill ${statusFilter === st ? "active" : ""}`}
                  onClick={() => setStatusFilter(st)}
                >
                  {st.charAt(0).toUpperCase() + st.slice(1)}
                </button>
              ))}
            </div>
            <button type="button" className="soft-btn" onClick={onRefresh} disabled={loading}>
              {loading ? "Refreshing..." : "Refresh"}
            </button>
            {traces.length > 0 && (
              <button type="button" className="soft-btn" onClick={onClear}>
                Clear all
              </button>
            )}
          </div>
        </div>
      </div>

      {error ? (
        <div className="card">
          <div className="alert-blocked">
            <strong>Unable to load trace history:</strong> {error}. Restart <code>agentic-sql serve</code> if the backend needs reloading.
          </div>
        </div>
      ) : filtered.length === 0 ? (
        <div className="card">
          <div className="trace-detail" style={{ fontSize: 13 }}>
            No query traces recorded yet. Run a query from the Workspace, REST API, or CLI to inspect its execution trace here.
          </div>
        </div>
      ) : (
        <div className="traces-split">
          <div className="card" style={{ padding: 14, marginBottom: 0 }}>
            <div className="card-header" style={{ marginBottom: 10 }}>
              <h3 className="card-title">Queries ({filtered.length})</h3>
            </div>
            <div className="trace-list" style={{ maxHeight: 640, overflowY: "auto" }}>
              {filtered.map((trace) => {
                const statusColor =
                  trace.status === "success"
                    ? "var(--green-text)"
                    : trace.status === "blocked"
                      ? "var(--rose-text)"
                      : "var(--warn-text)";
                const isSelected = activeTrace?.trace_id === trace.trace_id;
                return (
                  <button
                    key={trace.trace_id}
                    type="button"
                    className={`history-item ${isSelected ? "active" : ""}`}
                    onClick={() => setSelectedTraceId(trace.trace_id)}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 6, marginBottom: 4 }}>
                      <span className="mono" style={{ fontSize: 11, color: "var(--muted)" }}>
                        #{trace.trace_id} ({formatSource(trace.source)})
                      </span>
                      <span className="mono" style={{ fontSize: 11, color: "var(--muted)" }}>
                        {formatTimestamp(trace.timestamp)}
                      </span>
                    </div>
                    <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6, lineHeight: 1.4, color: "var(--text)" }}>
                      {trace.question}
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 11.5 }}>
                      <span style={{ color: statusColor, fontWeight: 600 }}>
                        {trace.status.charAt(0).toUpperCase() + trace.status.slice(1)}
                        {trace.cache_hit ? ` (${trace.cache_type} cache)` : ""}
                        {trace.retries_used > 0 ? ` (${trace.retries_used} retry)` : ""}
                      </span>
                      <span className="mono" style={{ color: "var(--muted)" }}>
                        {trace.total_latency_ms.toFixed(1)} ms / ${trace.llm_cost_usd.toFixed(5)}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {activeTrace && (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              <div className="card" style={{ marginBottom: 0 }}>
                <div className="card-header">
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <h3 className="card-title">Trace #{activeTrace.trace_id}</h3>
                    <span className={`badge ${activeTrace.status === "success" ? "ok" : activeTrace.status === "blocked" ? "blocked" : "warn"}`}>
                      {activeTrace.status.charAt(0).toUpperCase() + activeTrace.status.slice(1)}
                    </span>
                    <span className="badge">{formatSource(activeTrace.source)}</span>
                  </div>
                  <button
                    type="button"
                    className="run-btn"
                    style={{ padding: "8px 16px", fontSize: 12.5 }}
                    onClick={() => onRerunQuery(activeTrace.question)}
                  >
                    Re-run query
                  </button>
                </div>

                <div style={{ fontSize: 14.5, fontWeight: 600, color: "var(--text)", marginBottom: 10 }}>
                  {activeTrace.question}
                </div>

                <div className="badge-row" style={{ marginBottom: 12 }}>
                  <span className="badge">Recorded {formatTimestamp(activeTrace.timestamp)}</span>
                  {activeTrace.intent && <span className="badge">Intent: {activeTrace.intent}</span>}
                  {activeTrace.model_tier && (
                    <span className="badge">
                      Model: {activeTrace.model_used ?? activeTrace.model_tier} ({activeTrace.model_tier})
                    </span>
                  )}
                  <span className="badge">Latency {activeTrace.total_latency_ms.toFixed(2)} ms</span>
                  <span className="badge">Cost ${activeTrace.llm_cost_usd.toFixed(6)}</span>
                  <span className="badge">Retries {activeTrace.retries_used}</span>
                  <span className="badge">Rows {activeTrace.row_count}</span>
                  {activeTrace.cache_hit && (
                    <span className="badge cached">
                      {activeTrace.cache_type === "semantic"
                        ? `Semantic cache (${activeTrace.cache_similarity?.toFixed(2) ?? "0.90"})`
                        : `Exact cache (${activeTrace.cache_backend})`}
                    </span>
                  )}
                  {Object.keys(activeTrace.masked_pii_columns).length > 0 && (
                    <span className="badge warn">
                      PII masked: {Object.keys(activeTrace.masked_pii_columns).join(", ")}
                    </span>
                  )}
                </div>

                {activeTrace.error_message && (
                  <div className="alert-blocked" style={{ marginBottom: 12 }}>
                    <strong>Reason:</strong> {activeTrace.error_message}
                  </div>
                )}

                {activeTrace.insight && (
                  <div className="insight-box" style={{ marginBottom: 12 }}>
                    {activeTrace.insight}
                  </div>
                )}

                {activeTrace.selected_tables.length > 0 && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                    <span style={{ fontSize: 12, color: "var(--muted)", fontWeight: 500 }}>Linked tables:</span>
                    {activeTrace.selected_tables.map((tbl) => (
                      <span key={tbl} className="badge mono">
                        {tbl}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div className="card" style={{ marginBottom: 0 }}>
                <div className="card-header">
                  <h3 className="card-title">Step-by-step execution ({activeTrace.steps.length} steps)</h3>
                </div>
                <div className="trace-list">
                  {activeTrace.steps.map((step, idx) => {
                    const color = STATUS_COLORS[step.status];
                    const widthPct = Math.max(4, Math.round((step.duration_ms / maxStepMs) * 100));
                    const metaEntries = Object.entries(step.metadata ?? {}).filter(
                      ([, v]) => v !== null && v !== undefined && !(Array.isArray(v) && v.length === 0),
                    );
                    return (
                      <div key={idx} className="trace-item" style={{ borderLeft: `3px solid ${color}` }}>
                        <div className="trace-head">
                          <span style={{ color }}>
                            {idx + 1}. {formatStage(step.stage)}
                          </span>
                          <span className="mono" style={{ fontSize: 11.5, color: "var(--muted)" }}>
                            {step.duration_ms.toFixed(2)} ms
                          </span>
                        </div>
                        <div className="trace-detail" style={{ marginBottom: 6 }}>
                          {step.detail}
                        </div>
                        <div className="trace-bar-track">
                          <div className="trace-bar-fill" style={{ width: `${widthPct}%`, background: color }} />
                        </div>
                        {metaEntries.length > 0 && (
                          <div style={{ display: "flex", flexWrap: "wrap", gap: 5, marginTop: 8 }}>
                            {metaEntries.map(([k, v]) => (
                              <span key={k} className="badge mono" style={{ fontSize: 11 }}>
                                {k}: {Array.isArray(v) ? v.join(", ") : String(v)}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {activeTrace.sql && (
                <div className="card" style={{ marginBottom: 0 }}>
                  <div className="card-header">
                    <h3 className="card-title">Generated DuckDB SQL</h3>
                    <button type="button" className="soft-btn" onClick={() => void copySql()}>
                      {copiedSql ? "Copied" : "Copy SQL"}
                    </button>
                  </div>
                  <pre className="sql-box">{activeTrace.sql}</pre>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
