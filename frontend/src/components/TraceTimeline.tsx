import type { PipelineStep } from "../types";

interface Props {
  steps: PipelineStep[];
  loading: boolean;
}

const STATUS_BADGE: Record<PipelineStep["status"], string> = {
  ok: "badge ok",
  cached: "badge cached",
  warn: "badge warn",
  error: "badge blocked",
  blocked: "badge blocked",
};

function formatStageName(stage: string): string {
  return stage.replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function TraceTimeline({ steps, loading }: Props) {
  const totalStepMs = steps.reduce((acc, s) => acc + s.duration_ms, 0);

  return (
    <div className="card">
      <div className="card-header">
        <h3 className="card-title">Agent execution trace</h3>
        {loading ? (
          <span className="badge cached">Streaming</span>
        ) : steps.length > 0 ? (
          <span className="mono" style={{ fontSize: 12, color: "var(--muted)" }}>
            {totalStepMs.toFixed(1)} ms
          </span>
        ) : null}
      </div>

      {steps.length === 0 ? (
        <div className="trace-detail">Run a query to inspect step-by-step agent execution timings.</div>
      ) : (
        <div>
          {steps.map((step, idx) => {
            const tables = Array.isArray(step.metadata?.tables) ? (step.metadata.tables as string[]) : null;
            return (
              <div key={idx} className="trace-item">
                <div className="trace-head">
                  <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span>{formatStageName(step.stage)}</span>
                    <span className={STATUS_BADGE[step.status]}>{step.status}</span>
                  </span>
                  <span className="mono" style={{ color: "var(--muted)", fontWeight: 500, fontSize: 11.5 }}>
                    {step.duration_ms.toFixed(1)} ms
                  </span>
                </div>
                <div className="trace-detail">{step.detail}</div>
                {tables && tables.length > 0 && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 5, marginTop: 6 }}>
                    {tables.slice(0, 6).map((tbl) => (
                      <span key={tbl} className="badge mono" style={{ fontSize: 10.5 }}>
                        {tbl}
                      </span>
                    ))}
                    {tables.length > 6 && (
                      <span style={{ fontSize: 11, color: "var(--muted)" }}>+{tables.length - 6} more</span>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
