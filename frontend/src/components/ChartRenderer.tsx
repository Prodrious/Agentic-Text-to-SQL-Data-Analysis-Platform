import type { ChartSpec } from "../types";

interface Props {
  chart: ChartSpec;
  rows: Record<string, unknown>[];
}

const PALETTE = ["#60a5fa", "#34d399", "#a78bfa", "#fbbf24", "#f472b6", "#38bdf8"];

export function ChartRenderer({ chart, rows }: Props) {
  if (!rows.length || chart.chart_type === "table") {
    return null;
  }

  if (chart.chart_type === "kpi") {
    const first = rows[0];
    return (
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", marginBottom: 14 }}>
        {chart.y_keys.map((key) => (
          <div key={key} className="metric-chip" style={{ minWidth: 160 }}>
            <div className="label">{key}</div>
            <div className="value" style={{ fontSize: 22, color: "#60a5fa" }}>
              {String(first[key] ?? "-")}
            </div>
          </div>
        ))}
      </div>
    );
  }

  const xKey = chart.x_key ?? Object.keys(rows[0])[0];
  const yKey = chart.y_keys[0];
  if (!xKey || !yKey) return null;

  const sliced = rows.slice(0, 12);
  const values = sliced.map((r) => Number(r[yKey] ?? 0));
  const maxVal = Math.max(...values, 1);

  if (chart.chart_type === "bar" || chart.chart_type === "pie") {
    return (
      <div style={{ marginBottom: 14 }}>
        <div style={{ fontSize: 12, color: "#93a1c8", marginBottom: 8 }}>
          {yKey} by {xKey}
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 7 }}>
          {sliced.map((row, idx) => {
            const val = Number(row[yKey] ?? 0);
            const pct = Math.max(2, Math.min(100, (val / maxVal) * 100));
            return (
              <div key={idx} style={{ display: "grid", gridTemplateColumns: "150px 1fr 85px", alignItems: "center", gap: 10, fontSize: 12 }}>
                <div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {String(row[xKey] ?? "")}
                </div>
                <div style={{ background: "#0b1020", borderRadius: 6, height: 14, overflow: "hidden" }}>
                  <div
                    style={{
                      width: `${pct}%`,
                      height: "100%",
                      background: PALETTE[idx % PALETTE.length],
                      borderRadius: 6,
                    }}
                  />
                </div>
                <div style={{ textAlign: "right", color: "#cbd5e1", fontVariantNumeric: "tabular-nums" }}>
                  {val.toLocaleString()}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  // Line chart via crisp responsive SVG
  const width = 580;
  const height = 180;
  const pad = 26;
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  const minVal = Math.min(...values, 0);
  const span = Math.max(maxVal - minVal, 1);

  const points = sliced.map((row, i) => {
    const x = pad + (sliced.length === 1 ? innerW / 2 : (i / (sliced.length - 1)) * innerW);
    const y = pad + innerH - ((Number(row[yKey] ?? 0) - minVal) / span) * innerH;
    return { x, y, label: String(row[xKey] ?? ""), val: Number(row[yKey] ?? 0) };
  });

  const polyline = points.map((p) => `${p.x},${p.y}`).join(" ");

  return (
    <div style={{ marginBottom: 14 }}>
      <div style={{ fontSize: 12, color: "#93a1c8", marginBottom: 6 }}>
        Trend: {yKey} over {xKey}
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: "100%", maxHeight: 200, background: "#0b1020", borderRadius: 8 }}>
        <polyline fill="none" stroke="#60a5fa" strokeWidth="2.5" points={polyline} />
        {points.map((p, idx) => (
          <g key={idx}>
            <circle cx={p.x} cy={p.y} r="4" fill="#34d399" />
            <text x={p.x} y={height - 6} fontSize="9" fill="#93a1c8" textAnchor="middle">
              {p.label.slice(0, 10)}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}
