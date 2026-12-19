"""Typed Pydantic models for agent traces, responses, charts, and telemetry."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class PipelineStep(BaseModel):
    """Single step in the multi-agent execution trace."""

    stage: str
    status: Literal["ok", "warn", "error", "cached", "blocked"]
    detail: str
    duration_ms: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class ChartSpec(BaseModel):
    """Frontend visualization recommendation."""

    chart_type: Literal["bar", "line", "pie", "kpi", "table"]
    title: str
    x_key: str | None = None
    y_keys: list[str] = Field(default_factory=list)


class QueryResponse(BaseModel):
    """Complete NL-to-SQL execution payload."""

    trace_id: str | None = None
    timestamp: str | None = None
    question: str
    status: Literal["success", "blocked", "error"]
    intent: str | None = None
    sql: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    insight: str = ""
    chart: ChartSpec | None = None
    selected_tables: list[str] = Field(default_factory=list)
    matched_metrics: list[str] = Field(default_factory=list)
    masked_pii_columns: dict[str, str] = Field(default_factory=dict)
    cache_hit: bool = False
    cache_type: Literal["none", "exact", "semantic"] = "none"
    cache_similarity: float | None = None
    cache_backend: str = "fakeredis"
    model_tier: str | None = None
    model_used: str | None = None
    retries_used: int = 0
    total_latency_ms: float = 0.0
    llm_cost_usd: float = 0.0
    error_message: str | None = None
    steps: list[PipelineStep] = Field(default_factory=list)


class TraceRecord(BaseModel):
    """Persisted execution trace for a single query across API, SSE, or CLI."""

    trace_id: str
    timestamp: str
    source: Literal["api", "sse", "cli", "pipeline"] = "pipeline"
    question: str
    status: Literal["success", "blocked", "error"]
    intent: str | None = None
    sql: str | None = None
    row_count: int = 0
    insight: str = ""
    selected_tables: list[str] = Field(default_factory=list)
    matched_metrics: list[str] = Field(default_factory=list)
    masked_pii_columns: dict[str, str] = Field(default_factory=dict)
    cache_hit: bool = False
    cache_type: Literal["none", "exact", "semantic"] = "none"
    cache_similarity: float | None = None
    cache_backend: str = "fakeredis"
    model_tier: str | None = None
    model_used: str | None = None
    retries_used: int = 0
    total_latency_ms: float = 0.0
    llm_cost_usd: float = 0.0
    error_message: str | None = None
    steps: list[PipelineStep] = Field(default_factory=list)


class TraceListResponse(BaseModel):
    """Paginated/filtered list of persisted query traces."""

    total: int
    traces: list[TraceRecord]


class TelemetrySummary(BaseModel):
    """Aggregated platform telemetry metrics."""

    total_queries: int
    succeeded: int
    blocked: int
    failed: int
    cache_hits: int
    exact_cache_hits: int = 0
    semantic_cache_hits: int = 0
    cache_hit_rate_pct: float
    cache_backend: str
    first_pass_success_rate_pct: float
    overall_success_rate_pct: float
    fast_tier_pct: float
    strong_tier_pct: float
    p50_latency_ms: float
    p95_latency_ms: float
    avg_llm_cost_usd: float
    total_llm_cost_usd: float
