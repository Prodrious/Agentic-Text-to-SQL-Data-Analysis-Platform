export interface PipelineStep {
  stage: string;
  status: "ok" | "warn" | "error" | "cached" | "blocked";
  detail: string;
  duration_ms: number;
  metadata: Record<string, unknown>;
}

export interface ChartSpec {
  chart_type: "bar" | "line" | "pie" | "kpi" | "table";
  title: string;
  x_key?: string | null;
  y_keys: string[];
}

export interface QueryResponse {
  trace_id?: string | null;
  timestamp?: string | null;
  question: string;
  status: "success" | "blocked" | "error";
  intent?: string | null;
  sql?: string | null;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  insight: string;
  chart?: ChartSpec | null;
  selected_tables: string[];
  matched_metrics: string[];
  masked_pii_columns: Record<string, string>;
  cache_hit: boolean;
  cache_type?: "none" | "exact" | "semantic";
  cache_similarity?: number | null;
  cache_backend: string;
  model_tier?: string | null;
  model_used?: string | null;
  retries_used: number;
  total_latency_ms: number;
  llm_cost_usd: number;
  error_message?: string | null;
  steps: PipelineStep[];
}

export interface TelemetrySummary {
  total_queries: number;
  succeeded: number;
  blocked: number;
  failed: number;
  cache_hits: number;
  exact_cache_hits?: number;
  semantic_cache_hits?: number;
  cache_hit_rate_pct: number;
  cache_backend: string;
  first_pass_success_rate_pct: number;
  overall_success_rate_pct: number;
  fast_tier_pct: number;
  strong_tier_pct: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  avg_llm_cost_usd: number;
  total_llm_cost_usd: number;
}

export interface HealthInfo {
  status: string;
  table_count: number;
  domain_count: number;
  llm_provider: string;
  fast_model?: string;
  strong_model?: string;
  embedding_backend?: string;
  embedding_model?: string;
  embedding_cache_hit?: boolean;
  cache_backend: string;
}

export interface HistoryEntry {
  id: string;
  timestamp: string;
  response: QueryResponse;
}

export interface TraceRecord {
  trace_id: string;
  timestamp: string;
  source: "api" | "sse" | "cli" | "pipeline";
  question: string;
  status: "success" | "blocked" | "error";
  intent?: string | null;
  sql?: string | null;
  row_count: number;
  insight: string;
  selected_tables: string[];
  matched_metrics: string[];
  masked_pii_columns: Record<string, string>;
  cache_hit: boolean;
  cache_type?: "none" | "exact" | "semantic";
  cache_similarity?: number | null;
  cache_backend: string;
  model_tier?: string | null;
  model_used?: string | null;
  retries_used: number;
  total_latency_ms: number;
  llm_cost_usd: number;
  error_message?: string | null;
  steps: PipelineStep[];
}

export interface TraceListResponse {
  total: number;
  traces: TraceRecord[];
}

export interface ColumnInfo {
  name: string;
  data_type: string;
  description: string;
  primary_key: boolean;
  foreign_key?: string | null;
  pii_type?: string | null;
}

export interface TableInfo {
  name: string;
  description: string;
  has_pii: boolean;
  tags: string[];
  columns: ColumnInfo[];
}

export interface DomainGroup {
  domain: string;
  table_count: number;
  tables: TableInfo[];
}

export interface SemanticMetricInfo {
  name: string;
  display_name: string;
  description: string;
  sql_expression: string;
  tables: string[];
  unit: string;
}

export interface SchemaResponse {
  total_tables: number;
  domains: DomainGroup[];
  semantic_metrics: SemanticMetricInfo[];
}
