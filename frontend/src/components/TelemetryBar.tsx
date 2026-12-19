import type { HealthInfo, TelemetrySummary } from "../types";

interface Props {
  telemetry: TelemetrySummary | null;
  health: HealthInfo | null;
}

export function TelemetryBar({ telemetry, health }: Props) {
  const totalQueries = telemetry?.total_queries ?? 0;
  const firstPass = telemetry?.first_pass_success_rate_pct ?? 100;
  const fastPct = telemetry?.fast_tier_pct ?? 100;
  const strongPct = telemetry?.strong_tier_pct ?? 0;

  const cacheRate = telemetry?.cache_hit_rate_pct ?? 0;
  const exactHits = telemetry?.exact_cache_hits ?? 0;
  const semanticHits = telemetry?.semantic_cache_hits ?? 0;
  const cacheBackend = telemetry?.cache_backend ?? health?.cache_backend ?? "fakeredis";

  const p95 = telemetry?.p95_latency_ms ?? 0;
  const avgCost = telemetry?.avg_llm_cost_usd ?? 0;
  const totalSpend = telemetry?.total_llm_cost_usd ?? 0;

  const tableCount = health?.table_count ?? 80;
  const blocked = telemetry?.blocked ?? 0;

  return (
    <div className="metrics-row">
      <div className="metric-card">
        <div className="metric-top">
          <span>First-pass success</span>
          <span className="badge cached">{cacheBackend}</span>
        </div>
        <div className="metric-value">{totalQueries > 0 ? `${firstPass}%` : "100%"}</div>
        <div className="metric-sub">
          Fast tier {fastPct}% · Strong tier {strongPct}%
        </div>
      </div>

      <div className="metric-card">
        <div className="metric-top">
          <span>Cache hit rate</span>
          <span>{totalQueries} total</span>
        </div>
        <div className="metric-value">{cacheRate}%</div>
        <div className="metric-sub">
          Exact {exactHits} · Semantic {semanticHits}
        </div>
      </div>

      <div className="metric-card">
        <div className="metric-top">
          <span>P95 query latency</span>
          <span style={{ textAlign: "right" }}>Avg ${avgCost.toFixed(5)}</span>
        </div>
        <div className="metric-value">{p95.toFixed(1)} ms</div>
        <div className="metric-sub">Total spend ${totalSpend.toFixed(4)}</div>
      </div>

      <div className="metric-card">
        <div className="metric-top">
          <span>Warehouse guardrails</span>
          <span className="badge ok">Read-only</span>
        </div>
        <div className="metric-value">{tableCount} tables</div>
        <div className="metric-sub">Blocked queries {blocked}</div>
      </div>
    </div>
  );
}
