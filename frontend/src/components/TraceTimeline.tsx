import type { PipelineStep } from "../types";

interface Props {
  steps: PipelineStep[];
  loading: boolean;
}

const STATUS_COLORS: Record<PipelineStep["status"], string> = {
  ok: "#34d399",
  cached: "#a78bfa",
  warn: "#fbbf24",
  error: "#f87171",
  blocked: "#f87171",
};

export function TraceTimeline({ steps, loading }: Props) {
  return (
    <div className="card">
      <h2 className="card-title">
        <span>Multi-Agent Execution Trace</span>
        {loading && <span style={{ color: "#60a5fa" }}>Streaming...</span>}
      </h2>
      {steps.length === 0 ? (
        <div style={{ color: "#93a1c8", fontSize: 13 }}>
          Submit a question to watch the Router, Schema RAG, Tiered SQL Generator, sqlglot Guard, DuckDB Executor, and PII Masker in real time.
        </div>
      ) : (
        <div className="trace-list">
          {steps.map((step, idx) => (
            <div key={idx} className="trace-item">
              <div className="trace-head">
                <span style={{ color: STATUS_COLORS[step.status] }}>
                  {idx + 1}. {step.stage} [{step.status}]
                </span>
                <span style={{ color: "#93a1c8", fontWeight: 400 }}>{step.duration_ms.toFixed(1)} ms</span>
              </div>
              <div className="trace-detail">{step.detail}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
