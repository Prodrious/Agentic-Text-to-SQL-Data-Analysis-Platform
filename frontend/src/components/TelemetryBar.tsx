import type { TelemetrySummary } from "../types";

interface Props {
  telemetry: TelemetrySummary | null;
}

export function TelemetryBar({ telemetry }: Props) {
  if (!telemetry) return null;
  return (
    <div className="telemetry-bar">
      <div className="metric-chip">
        <div className="label">Total Queries</div>
        <div className="value">{telemetry.total_queries}</div>
      </div>
      <div className="metric-chip">
        <div className="label">First-Pass Success</div>
        <div className="value" style={{ color: "#34d399" }}>{telemetry.first_pass_success_rate_pct}%</div>
      </div>
      <div className="metric-chip">
        <div className="label">Cache Hit ({telemetry.cache_backend})</div>
        <div className="value" style={{ color: "#a78bfa" }}>{telemetry.cache_hit_rate_pct}%</div>
      </div>
      <div className="metric-chip">
        <div className="label">P95 Latency</div>
        <div className="value">{telemetry.p95_latency_ms.toFixed(1)} ms</div>
      </div>
      <div className="metric-chip">
        <div className="label">Avg Cost / Query</div>
        <div className="value">${telemetry.avg_llm_cost_usd.toFixed(5)}</div>
      </div>
      <div className="metric-chip">
        <div className="label">Blocked Adversarial</div>
        <div className="value" style={{ color: "#f87171" }}>{telemetry.blocked}</div>
      </div>
    </div>
  );
}
