import { useState } from "react";
import type { ChartSpec } from "../types";

interface Props {
  chart: ChartSpec;
  rows: Record<string, unknown>[];
}

const BAR_PALETTE = ["#8B80F9", "#EEA7CA", "#C3B5F7", "#F1BDD4", "#98A5FA", "#F5B8D9"];

function shortMetricLabel(colName: string): string {
  const cleaned = colName.replace(/^total_/, "").replace(/^avg_/, "");
  const upperMap: Record<string, string> = {
    mrr: "MRR",
    arr: "ARR",
    gmv: "GMV",
    aov: "AOV",
    roas: "ROAS",
    cac: "CAC",
    csat: "CSAT",
    acv: "ACV",
    sla: "SLA",
  };
  if (upperMap[cleaned.toLowerCase()]) {
    return upperMap[cleaned.toLowerCase()];
  }
  return cleaned.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatValue(val: number, colName: string): string {
  const low = colName.toLowerCase();
  if (low.includes("pct") || low.includes("rate")) {
    return `${val.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`;
  }
  if (
    low.includes("mrr") ||
    low.includes("arr") ||
    low.includes("revenue") ||
    low.includes("gmv") ||
    low.includes("aov") ||
    low.includes("spend") ||
    low.includes("cost") ||
    low.includes("acv") ||
    low.includes("amount") ||
    low.includes("opex")
  ) {
    return `$${val.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
  return val.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

export function ChartRenderer({ chart, rows }: Props) {
  const [selectedYIdx, setSelectedYIdx] = useState(0);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (!rows.length || chart.chart_type === "table") {
    return null;
  }

  if (chart.chart_type === "kpi") {
    const first = rows[0];
    return (
      <div className="card">
        <div className="card-header">
          <h3 className="card-title">{chart.title}</h3>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 14 }}>
          {chart.y_keys.map((key) => {
            const raw = first[key];
            const formatted = typeof raw === "number" ? formatValue(raw, key) : String(raw ?? "-");
            return (
              <div key={key} className="trace-item" style={{ marginBottom: 0, padding: 16 }}>
                <div style={{ fontSize: 12, color: "var(--muted)" }}>{shortMetricLabel(key)}</div>
                <div style={{ fontSize: 26, fontWeight: 700, color: "var(--text)", marginTop: 6 }}>{formatted}</div>
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  const xKey = chart.x_key ?? Object.keys(rows[0])[0];
  const numericCandidates = chart.y_keys.filter(
    (k) => !k.toLowerCase().includes("count") && !k.toLowerCase().includes("subscriptions"),
  );
  const yKeys = numericCandidates.length ? numericCandidates : chart.y_keys;
  const activeYKey = yKeys[Math.min(selectedYIdx, yKeys.length - 1)];
  if (!xKey || !activeYKey) return null;

  const sliced = rows.slice(0, 12);
  const values = sliced.map((r) => Number(r[activeYKey] ?? 0));
  const maxVal = Math.max(...values, 1);

  const metricSwitcher = yKeys.length > 1 && (
    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
      {yKeys.map((yk, idx) => (
        <button
          key={yk}
          type="button"
          className={`soft-btn ${idx === selectedYIdx ? "active" : ""}`}
          onClick={() => setSelectedYIdx(idx)}
        >
          {shortMetricLabel(yk)}
        </button>
      ))}
    </div>
  );

  const headerTitle = `${shortMetricLabel(activeYKey)} over ${xKey.replace(/_/g, " ")}`;

  if (chart.chart_type === "bar") {
    return (
      <div className="card">
        <div className="card-header">
          <h3 className="card-title">{headerTitle}</h3>
          {metricSwitcher}
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: `repeat(${sliced.length}, minmax(0, 1fr))`,
            gap: 14,
            alignItems: "end",
            paddingTop: 18,
          }}
        >
          {sliced.map((row, idx) => {
            const val = Number(row[activeYKey] ?? 0);
            const heightPx = Math.max(8, Math.round((Math.max(0, val) / maxVal) * 165));
            const label = String(row[xKey] ?? "");
            return (
              <div
                key={idx}
                style={{
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  minWidth: 0,
                }}
                onMouseEnter={() => setHoverIdx(idx)}
                onMouseLeave={() => setHoverIdx(null)}
              >
                <div
                  style={{
                    fontSize: 12,
                    fontWeight: 500,
                    color: "var(--text-secondary)",
                    marginBottom: 8,
                    fontVariantNumeric: "tabular-nums",
                    whiteSpace: "nowrap",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    maxWidth: "100%",
                  }}
                >
                  {formatValue(val, activeYKey)}
                </div>
                <div
                  style={{
                    width: "100%",
                    height: `${heightPx}px`,
                    borderRadius: "10px 10px 4px 4px",
                    background: BAR_PALETTE[idx % BAR_PALETTE.length],
                    opacity: hoverIdx === null || hoverIdx === idx ? 1 : 0.78,
                    transition: "height 0.25s ease, opacity 0.15s ease",
                  }}
                />
                <div
                  style={{
                    marginTop: 10,
                    fontSize: 12,
                    color: "var(--muted)",
                    textAlign: "center",
                    whiteSpace: "nowrap",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    maxWidth: "100%",
                  }}
                  title={label}
                >
                  {label}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  if (chart.chart_type === "pie") {
    const total = values.reduce((acc, v) => acc + Math.max(0, v), 0) || 1;
    const radius = 58;
    const circumference = 2 * Math.PI * radius;
    let offset = 0;

    return (
      <div className="card">
        <div className="card-header">
          <h3 className="card-title">{headerTitle}</h3>
          {metricSwitcher}
        </div>
        <div style={{ display: "flex", gap: 24, alignItems: "center", flexWrap: "wrap" }}>
          <svg width="160" height="160" viewBox="0 0 160 160">
            <g transform="translate(80,80) rotate(-90)">
              {sliced.map((row, idx) => {
                const v = Math.max(0, Number(row[activeYKey] ?? 0));
                const dash = (v / total) * circumference;
                const el = (
                  <circle
                    key={idx}
                    r={radius}
                    cx="0"
                    cy="0"
                    fill="transparent"
                    stroke={BAR_PALETTE[idx % BAR_PALETTE.length]}
                    strokeWidth="22"
                    strokeDasharray={`${dash} ${circumference}`}
                    strokeDashoffset={-offset}
                  />
                );
                offset += dash;
                return el;
              })}
            </g>
            <text x="80" y="76" textAnchor="middle" fill="var(--text)" fontSize="13" fontWeight="700">
              {sliced.length} groups
            </text>
            <text x="80" y="94" textAnchor="middle" fill="var(--muted)" fontSize="10">
              {formatValue(total, activeYKey)}
            </text>
          </svg>
          <div style={{ flex: 1, minWidth: 200, display: "flex", flexDirection: "column", gap: 8 }}>
            {sliced.map((row, idx) => {
              const v = Number(row[activeYKey] ?? 0);
              const pct = ((Math.max(0, v) / total) * 100).toFixed(1);
              return (
                <div key={idx} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12.5 }}>
                  <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span style={{ width: 10, height: 10, borderRadius: "50%", background: BAR_PALETTE[idx % BAR_PALETTE.length], display: "inline-block" }} />
                    <span>{String(row[xKey] ?? "")}</span>
                  </span>
                  <span className="mono" style={{ color: "var(--text-secondary)", fontWeight: 600 }}>
                    {formatValue(v, activeYKey)} ({pct}%)
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  // Line chart in matching lavender-indigo & pink gradient
  const width = 680;
  const height = 220;
  const padL = 56;
  const padR = 24;
  const padT = 32;
  const padB = 30;
  const innerW = width - padL - padR;
  const innerH = height - padT - padB;
  const minVal = Math.min(...values, 0);
  const span = Math.max(maxVal - minVal, 1);

  const points = sliced.map((row, i) => {
    const x = padL + (sliced.length === 1 ? innerW / 2 : (i / (sliced.length - 1)) * innerW);
    const y = padT + innerH - ((Number(row[activeYKey] ?? 0) - minVal) / span) * innerH;
    return { x, y, label: String(row[xKey] ?? ""), val: Number(row[activeYKey] ?? 0) };
  });

  const activeIdx = hoverIdx !== null ? hoverIdx : points.length - 1;
  const activePt = points[activeIdx];
  const polyline = points.map((p) => `${p.x},${p.y}`).join(" ");
  const areaPath =
    points.length > 0
      ? `M ${points[0].x},${padT + innerH} L ${points.map((p) => `${p.x},${p.y}`).join(" L ")} L ${points[points.length - 1].x},${padT + innerH} Z`
      : "";
  const yTicks = [minVal, minVal + span * 0.5, maxVal];

  return (
    <div className="card">
      <div className="card-header">
        <h3 className="card-title">{headerTitle}</h3>
        {metricSwitcher}
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: "100%", maxHeight: 230 }}>
        <defs>
          <linearGradient id="lavenderLineArea" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#8B80F9" stopOpacity="0.28" />
            <stop offset="100%" stopColor="#E58EC5" stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {yTicks.map((tick, idx) => {
          const y = padT + innerH - ((tick - minVal) / span) * innerH;
          return (
            <g key={idx}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="var(--border)" strokeDasharray="4 4" />
              <text x={padL - 8} y={y + 3} fontSize="10" fill="var(--muted)" textAnchor="end">
                {tick >= 1000 ? `${(tick / 1000).toFixed(1)}k` : tick.toFixed(0)}
              </text>
            </g>
          );
        })}
        {areaPath && <path d={areaPath} fill="url(#lavenderLineArea)" />}
        <polyline fill="none" stroke="#8B80F9" strokeWidth="2.6" strokeLinejoin="round" points={polyline} />
        {activePt && (
          <g transform={`translate(${Math.min(Math.max(activePt.x - 66, padL), width - 150)}, ${Math.max(activePt.y - 42, 4)})`}>
            <rect width="138" height="34" rx="8" fill="var(--surface)" stroke="var(--border)" />
            <text x="10" y="13" fontSize="9.5" fill="var(--muted)">
              {activePt.label}
            </text>
            <text x="10" y="27" fontSize="11.5" fontWeight="700" fill="var(--text)">
              {formatValue(activePt.val, activeYKey)}
            </text>
          </g>
        )}
        {points.map((p, idx) => (
          <g key={idx} style={{ cursor: "pointer" }} onMouseEnter={() => setHoverIdx(idx)} onMouseLeave={() => setHoverIdx(null)}>
            <circle cx={p.x} cy={p.y} r={activeIdx === idx ? 5.5 : 3.5} fill={activeIdx === idx ? "#E58EC5" : "#8B80F9"} stroke="var(--surface)" strokeWidth="2" />
            <text x={p.x} y={height - 8} fontSize="10" fill="var(--muted)" textAnchor="middle">
              {p.label.slice(0, 10)}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}
