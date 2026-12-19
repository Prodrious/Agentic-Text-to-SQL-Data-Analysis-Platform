import type {
  HealthInfo,
  QueryResponse,
  SchemaResponse,
  TelemetrySummary,
  TraceListResponse,
} from "./types";

const API_BASE = "";

export async function fetchHealth(): Promise<HealthInfo> {
  const res = await fetch(`${API_BASE}/api/health`);
  if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
  return res.json();
}

export async function fetchSchema(): Promise<SchemaResponse> {
  const res = await fetch(`${API_BASE}/api/schema`);
  if (!res.ok) throw new Error(`Schema fetch failed: ${res.status}`);
  return res.json();
}

export async function fetchTelemetry(): Promise<TelemetrySummary> {
  const res = await fetch(`${API_BASE}/api/telemetry`);
  if (!res.ok) throw new Error(`Telemetry fetch failed: ${res.status}`);
  return res.json();
}

export async function fetchTraces(params?: {
  limit?: number;
  status?: string;
  q?: string;
}): Promise<TraceListResponse> {
  const qs = new URLSearchParams();
  if (params?.limit) qs.set("limit", String(params.limit));
  if (params?.status && params.status !== "all") qs.set("status", params.status);
  if (params?.q?.trim()) qs.set("q", params.q.trim());
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  const res = await fetch(`${API_BASE}/api/traces${suffix}`);
  if (!res.ok) throw new Error(`Traces fetch failed: ${res.status}`);
  return res.json();
}

export async function clearTraces(): Promise<{ cleared: number }> {
  const res = await fetch(`${API_BASE}/api/traces`, { method: "DELETE" });
  if (!res.ok) throw new Error(`Failed to clear traces: ${res.status}`);
  return res.json();
}

export async function runQuery(question: string, useCache: boolean): Promise<QueryResponse> {
  const res = await fetch(`${API_BASE}/api/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, use_cache: useCache }),
  });
  if (!res.ok) {
    throw new Error(`Query request failed: ${res.status}`);
  }
  return res.json();
}
