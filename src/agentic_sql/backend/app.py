"""FastAPI backend exposing query, SSE streaming trace, schema catalog, and telemetry."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from agentic_sql.agents.models import (
    PipelineStep,
    QueryResponse,
    TelemetrySummary,
    TraceListResponse,
    TraceRecord,
)
from agentic_sql.agents.pipeline import AgenticSqlPipeline
from agentic_sql.config import Settings, get_settings
from agentic_sql.semantic.layer import SemanticLayer
from agentic_sql.warehouse.schema_registry import DOMAINS, SCHEMA_REGISTRY


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    use_cache: bool = Field(default=True)


def create_app(
    settings: Settings | None = None,
    pipeline: AgenticSqlPipeline | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    pipe = pipeline or AgenticSqlPipeline(cfg)

    application = FastAPI(
        title="Agentic Text-to-SQL & Data Analysis Platform",
        version="0.1.0",
    )
    application.state.pipeline = pipe

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "table_count": len(SCHEMA_REGISTRY),
            "domain_count": len(DOMAINS),
            "llm_provider": cfg.llm_provider,
            "fast_model": cfg.fast_model,
            "strong_model": cfg.strong_model,
            "embedding_backend": pipe.schema_retriever.embedding_provider.backend_name,
            "embedding_model": pipe.schema_retriever.embedding_provider.model_id,
            "embedding_cache_hit": pipe.schema_retriever.embedding_cache_hit,
            "cache_backend": pipe.cache.backend_name,
        }

    @application.post("/api/query", response_model=QueryResponse)
    def run_query(req: QueryRequest) -> QueryResponse:
        return pipe.run(req.question, use_cache=req.use_cache, source="api")

    @application.post("/api/query/stream")
    async def stream_query(req: QueryRequest) -> EventSourceResponse:
        queue: asyncio.Queue[dict[str, str] | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def _on_step(step: PipelineStep) -> None:
            loop.call_soon_threadsafe(
                queue.put_nowait,
                {"event": "step", "data": step.model_dump_json()},
            )

        def _worker() -> None:
            try:
                res = pipe.run(req.question, use_cache=req.use_cache, source="sse", on_step=_on_step)
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    {"event": "result", "data": res.model_dump_json()},
                )
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        async def _event_gen() -> AsyncGenerator[dict[str, str], None]:
            task = loop.run_in_executor(None, _worker)
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    yield item
            finally:
                await task

        return EventSourceResponse(_event_gen())

    @application.get("/api/schema")
    def get_schema() -> dict[str, Any]:
        semantic = SemanticLayer()
        domains_out: list[dict[str, Any]] = []
        for dom in DOMAINS:
            tbls = [t for t in SCHEMA_REGISTRY.values() if t.domain == dom]
            domains_out.append({
                "domain": dom,
                "table_count": len(tbls),
                "tables": [
                    {
                        "name": t.name,
                        "description": t.description,
                        "has_pii": t.has_pii,
                        "tags": list(t.tags),
                        "columns": [
                            {
                                "name": c.name,
                                "data_type": c.data_type,
                                "description": c.description,
                                "primary_key": c.primary_key,
                                "foreign_key": f"{c.foreign_key[0]}.{c.foreign_key[1]}" if c.foreign_key else None,
                                "pii_type": c.pii_type,
                            }
                            for c in t.columns
                        ],
                    }
                    for t in tbls
                ],
            })

        metrics_out = [
            {
                "name": m.name,
                "display_name": m.display_name,
                "description": m.description,
                "sql_expression": m.sql_expression,
                "tables": list(m.tables),
                "unit": m.unit,
            }
            for m in semantic.list_all()
        ]
        return {
            "total_tables": len(SCHEMA_REGISTRY),
            "domains": domains_out,
            "semantic_metrics": metrics_out,
        }

    @application.get("/api/telemetry", response_model=TelemetrySummary)
    def get_telemetry() -> TelemetrySummary:
        return pipe.get_telemetry()

    @application.get("/api/traces", response_model=TraceListResponse)
    def list_traces(
        limit: int = 100,
        offset: int = 0,
        status: str | None = None,
        q: str | None = None,
    ) -> TraceListResponse:
        traces, total = pipe.trace_store.list_traces(
            limit=limit,
            offset=offset,
            status=status,
            search=q,
        )
        return TraceListResponse(total=total, traces=traces)

    @application.get("/api/traces/{trace_id}", response_model=TraceRecord)
    def get_trace(trace_id: str) -> TraceRecord:
        trace = pipe.trace_store.get_trace(trace_id)
        if trace is None:
            raise HTTPException(status_code=404, detail=f"Trace '{trace_id}' not found")
        return trace

    @application.delete("/api/traces")
    def clear_traces() -> dict[str, int]:
        cleared = pipe.trace_store.clear()
        return {"cleared": cleared}

    dist_dir = Path("frontend/dist")
    if dist_dir.exists() and dist_dir.is_dir():
        application.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return application


app = create_app()
