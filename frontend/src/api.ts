import type {
  HealthInfo,
  PipelineStep,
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

export async function streamQuery(
  question: string,
  useCache: boolean,
  onStep: (step: PipelineStep) => void,
): Promise<QueryResponse> {
  const res = await fetch(`${API_BASE}/api/query/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, use_cache: useCache }),
  });

  if (!res.ok || !res.body) {
    throw new Error(`Query request failed: ${res.status}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalResult: QueryResponse | null = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const events = buffer.split(/\r?\n\r?\n/);
    buffer = events.pop() ?? "";

    for (const chunk of events) {
      let eventType = "message";
      const dataLines: string[] = [];
      for (const line of chunk.split(/\r?\n/)) {
        if (line.startsWith("event:")) {
          eventType = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (!dataLines.length) continue;
      const payload = dataLines.join("\n");
      if (eventType === "step") {
        onStep(JSON.parse(payload) as PipelineStep);
      } else if (eventType === "result") {
        finalResult = JSON.parse(payload) as QueryResponse;
      }
    }
  }

  if (!finalResult) {
    throw new Error("Stream ended without final query result.");
  }
  return finalResult;
}
