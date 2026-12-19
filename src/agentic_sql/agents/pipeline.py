"""Multi-agent NL-to-SQL orchestrator with 3-retry self-correction, tiering, and semantic caching."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from agentic_sql.agents.analyst import AnalystAgent
from agentic_sql.agents.diagnostics import (
    build_empty_result_feedback,
    build_error_diagnostics,
    detect_empty_or_null_result,
)
from agentic_sql.agents.models import PipelineStep, QueryResponse, TelemetrySummary
from agentic_sql.agents.router import IntentRouterAgent
from agentic_sql.agents.trace_store import TraceSource, TraceStore
from agentic_sql.cache.redis_cache import QueryCache
from agentic_sql.config import Settings, get_settings
from agentic_sql.llm.client import LLMClient
from agentic_sql.llm.tiering import ModelTierRouter
from agentic_sql.rag.schema_retriever import SchemaRetriever
from agentic_sql.security.pii_masker import PiiMasker
from agentic_sql.security.prompt_guard import PromptGuard
from agentic_sql.security.sql_validator import SqlValidationError, SqlValidator
from agentic_sql.warehouse.db import QueryExecutionError, WarehouseExecutor
from agentic_sql.warehouse.schema_registry import SCHEMA_REGISTRY


@dataclass
class _TelemetryStore:
    total_queries: int = 0
    succeeded: int = 0
    blocked: int = 0
    failed: int = 0
    cache_hits: int = 0
    exact_cache_hits: int = 0
    semantic_cache_hits: int = 0
    first_pass_successes: int = 0
    fast_tier_runs: int = 0
    strong_tier_runs: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    costs_usd: list[float] = field(default_factory=list)


class AgenticSqlPipeline:
    """End-to-end multi-agent Text-to-SQL & Data Analysis pipeline."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        llm_client: LLMClient | None = None,
        cache: QueryCache | None = None,
        executor: WarehouseExecutor | None = None,
        schema_retriever: SchemaRetriever | None = None,
        trace_store: TraceStore | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.tier_router = ModelTierRouter(self.settings)
        self.llm_client = llm_client or LLMClient(self.settings, self.tier_router)
        self.schema_retriever = schema_retriever or SchemaRetriever.from_settings(self.settings)
        self.cache = cache or QueryCache(
            self.settings.redis_url,
            schema_version=self.settings.schema_version,
            ttl_seconds=self.settings.cache_ttl_seconds,
            embedding_provider=self.schema_retriever.embedding_provider,
            semantic_enabled=self.settings.semantic_cache_enabled,
            semantic_threshold=self.settings.semantic_cache_threshold,
            max_semantic_entries=self.settings.semantic_cache_max_entries,
        )
        self.executor = executor or WarehouseExecutor(
            self.settings.duckdb_path,
            max_rows=self.settings.max_query_rows,
            timeout_seconds=self.settings.query_timeout_seconds,
        )
        self.prompt_guard = PromptGuard()
        self.sql_validator = SqlValidator(
            max_rows=self.settings.max_query_rows,
            max_join_count=self.settings.max_join_count,
            max_ast_depth=self.settings.max_ast_depth,
        )
        self.pii_masker = PiiMasker()
        self.intent_router = IntentRouterAgent()
        self.analyst = AnalystAgent(self.llm_client)
        self.trace_store = trace_store or TraceStore(
            self.settings.trace_history_path,
            max_entries=self.settings.trace_history_max_entries,
        )
        self.telemetry = _TelemetryStore()

    def _record_and_return(self, response: QueryResponse, source: TraceSource) -> QueryResponse:
        self.trace_store.record(response, source=source)
        return response

    def run(
        self,
        question: str,
        *,
        use_cache: bool = True,
        source: TraceSource = "pipeline",
        on_step: Callable[[PipelineStep], None] | None = None,
    ) -> QueryResponse:
        t0 = time.perf_counter()
        steps: list[PipelineStep] = []
        self.telemetry.total_queries += 1

        def _emit(stage: str, status: str, detail: str, duration_ms: float = 0.0, **meta: object) -> None:
            step = PipelineStep(
                stage=stage,
                status=status,  # type: ignore[arg-type]
                detail=detail,
                duration_ms=round(duration_ms, 2),
                metadata=dict(meta),
            )
            steps.append(step)
            if on_step is not None:
                on_step(step)

        # 1. Prompt Guard
        g_start = time.perf_counter()
        guard_res = self.prompt_guard.inspect(question)
        g_ms = (time.perf_counter() - g_start) * 1000.0
        if not guard_res.allowed:
            _emit("prompt_guard", "blocked", guard_res.reason or "Blocked", g_ms, category=guard_res.category)
            self.telemetry.blocked += 1
            total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self.telemetry.latencies_ms.append(total_ms)
            self.telemetry.costs_usd.append(0.0)
            return self._record_and_return(
                QueryResponse(
                    question=question,
                    status="blocked",
                    error_message=guard_res.reason,
                    cache_backend=self.cache.backend_name,
                    total_latency_ms=total_ms,
                    steps=steps,
                ),
                source,
            )
        _emit("prompt_guard", "ok", "Passed adversarial & injection checks", g_ms)

        # 2. Two-Tier Exact + Semantic Redis Cache Lookup
        if use_cache:
            c_start = time.perf_counter()
            lookup_res = self.cache.lookup(question)
            c_ms = (time.perf_counter() - c_start) * 1000.0
            if lookup_res.payload is not None:
                cache_label = (
                    f"Semantic cache hit (sim={lookup_res.similarity}) via {self.cache.backend_name} ($0 LLM cost)"
                    if lookup_res.cache_type == "semantic"
                    else f"Exact cache hit via {self.cache.backend_name} ($0 LLM cost)"
                )
                _emit(
                    "cache_lookup",
                    "cached",
                    cache_label,
                    c_ms,
                    cache_type=lookup_res.cache_type,
                    similarity=lookup_res.similarity,
                    matched_question=lookup_res.matched_question,
                )
                self.telemetry.succeeded += 1
                self.telemetry.cache_hits += 1
                if lookup_res.cache_type == "semantic":
                    self.telemetry.semantic_cache_hits += 1
                else:
                    self.telemetry.exact_cache_hits += 1
                self.telemetry.first_pass_successes += 1
                total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                self.telemetry.latencies_ms.append(total_ms)
                self.telemetry.costs_usd.append(0.0)
                cached_resp = QueryResponse(**lookup_res.payload)
                cached_resp.trace_id = None
                cached_resp.timestamp = None
                cached_resp.cache_hit = True
                cached_resp.cache_type = lookup_res.cache_type
                cached_resp.cache_similarity = lookup_res.similarity
                cached_resp.cache_backend = self.cache.backend_name
                cached_resp.llm_cost_usd = 0.0
                cached_resp.total_latency_ms = total_ms
                cached_resp.steps = steps
                return self._record_and_return(cached_resp, source)
            _emit("cache_lookup", "ok", f"Cache miss ({self.cache.backend_name})", c_ms)

        # 3. Intent Router
        r_start = time.perf_counter()
        intent_res = self.intent_router.classify(question)
        _emit(
            "intent_router",
            "ok",
            f"Intent={intent_res.intent} ({intent_res.rationale})",
            (time.perf_counter() - r_start) * 1000.0,
        )

        # 4. Hybrid Schema RAG + Semantic Layer + FK Graph
        rag_start = time.perf_counter()
        schema_ctx = self.schema_retriever.retrieve(question, top_k=self.settings.rag_top_k_tables)
        selected_table_names = [t.name for t in schema_ctx.tables]
        matched_metric_names = [m.name for m in schema_ctx.matched_metrics]
        _emit(
            "schema_rag",
            "ok",
            (
                f"Linked {len(selected_table_names)} tables & {len(matched_metric_names)} semantic metrics "
                f"({schema_ctx.embedding_model})"
            ),
            (time.perf_counter() - rag_start) * 1000.0,
            tables=selected_table_names,
            metrics=matched_metric_names,
            embedding_backend=schema_ctx.embedding_backend,
            embedding_model=schema_ctx.embedding_model,
            embedding_cache_hit=schema_ctx.embedding_cache_hit,
        )

        prompt_schema_text = schema_ctx.to_prompt_context()

        # 5. Tiered SQL Generation -> sqlglot Guard -> DuckDB EXPLAIN/Exec + 3-Retry Self-Correction
        total_llm_cost = 0.0
        last_sql: str | None = None
        last_error: str | None = None
        validated_sql: str | None = None
        exec_res = None
        output_pii_map: dict[str, str] = {}
        final_tier = "fast"
        final_model = self.settings.fast_model
        retries_used = 0
        empty_retries_used = 0
        max_attempts = 1 + self.settings.max_retries

        for attempt in range(1, max_attempts + 1):
            tier_sel = self.tier_router.select_tier(
                question,
                num_candidate_tables=len(selected_table_names),
                matched_metric_count=len(matched_metric_names),
                attempt=attempt,
            )
            final_tier = tier_sel.tier
            final_model = tier_sel.model_name

            gen_resp = self.llm_client.generate_sql(
                question=question,
                schema_context=prompt_schema_text,
                tier=tier_sel.tier,
                model_name=tier_sel.model_name,
                previous_sql=last_sql,
                error_feedback=last_error,
            )
            total_llm_cost += gen_resp.cost_usd
            last_sql = gen_resp.text
            final_model = gen_resp.model

            _emit(
                f"sql_generator_attempt_{attempt}",
                "ok" if attempt == 1 else "warn",
                f"Generated SQL via {gen_resp.model} ({tier_sel.reason})",
                gen_resp.latency_ms,
                tier=tier_sel.tier,
                cost_usd=gen_resp.cost_usd,
            )

            # Validate AST with sqlglot + PII obfuscation check
            val_start = time.perf_counter()
            try:
                val_res = self.sql_validator.validate(last_sql)
                output_pii_map = self.pii_masker.analyze_and_guard_sql(val_res.sql)
                validated_sql = val_res.sql
                _emit(
                    "sql_guard",
                    "ok",
                    f"sqlglot AST verified (SELECT-only, {val_res.join_count} joins, LIMIT {val_res.applied_limit})",
                    (time.perf_counter() - val_start) * 1000.0,
                )
            except SqlValidationError as exc:
                last_error = build_error_diagnostics(last_sql, f"[{exc.category}] {exc}", SCHEMA_REGISTRY)
                _emit(
                    "sql_guard",
                    "error" if attempt == max_attempts else "warn",
                    f"Validation failed on attempt {attempt}: [{exc.category}] {exc}",
                    (time.perf_counter() - val_start) * 1000.0,
                )
                if exc.category in {
                    "forbidden_operation",
                    "forbidden_function",
                    "system_schema",
                    "pii_obfuscation",
                    "multi_statement",
                    "non_select",
                }:
                    self.telemetry.blocked += 1
                    total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    self.telemetry.latencies_ms.append(total_ms)
                    self.telemetry.costs_usd.append(round(total_llm_cost, 6))
                    return self._record_and_return(
                        QueryResponse(
                            question=question,
                            status="blocked",
                            intent=intent_res.intent,
                            sql=last_sql,
                            error_message=str(exc),
                            selected_tables=selected_table_names,
                            matched_metrics=matched_metric_names,
                            cache_backend=self.cache.backend_name,
                            model_tier=final_tier,
                            model_used=final_model,
                            retries_used=attempt - 1,
                            total_latency_ms=total_ms,
                            llm_cost_usd=round(total_llm_cost, 6),
                            steps=steps,
                        ),
                        source,
                    )
                retries_used = attempt
                continue

            # Execute against read-only DuckDB (EXPLAIN + execution)
            try:
                exec_res = self.executor.execute_readonly(validated_sql)
                _emit(
                    "duckdb_execute",
                    "ok",
                    f"Executed query returning {exec_res.row_count} row(s)",
                    exec_res.execution_ms,
                )

                # Sanity check: 1-time retry on suspicious filtered 0-row / all-NULL aggregate
                if (
                    self.settings.enable_empty_result_retry
                    and empty_retries_used == 0
                    and attempt < max_attempts
                    and detect_empty_or_null_result(validated_sql, exec_res.rows)
                ):
                    empty_retries_used += 1
                    last_error = build_empty_result_feedback(validated_sql, self.executor, SCHEMA_REGISTRY)
                    _emit(
                        "sanity_check",
                        "warn",
                        f"Empty/NULL filtered result on attempt {attempt}; retrying with DISTINCT hints",
                    )
                    retries_used = attempt
                    exec_res = None
                    continue

                retries_used = attempt - 1
                break
            except QueryExecutionError as exc:
                last_error = build_error_diagnostics(validated_sql, str(exc), SCHEMA_REGISTRY)
                _emit(
                    "duckdb_execute",
                    "error" if attempt == max_attempts else "warn",
                    f"DuckDB execution error on attempt {attempt}: {exc}",
                )
                retries_used = attempt
                exec_res = None

        if exec_res is None or validated_sql is None:
            self.telemetry.failed += 1
            total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self.telemetry.latencies_ms.append(total_ms)
            self.telemetry.costs_usd.append(round(total_llm_cost, 6))
            return self._record_and_return(
                QueryResponse(
                    question=question,
                    status="error",
                    intent=intent_res.intent,
                    sql=last_sql,
                    selected_tables=selected_table_names,
                    matched_metrics=matched_metric_names,
                    cache_backend=self.cache.backend_name,
                    model_tier=final_tier,
                    model_used=final_model,
                    retries_used=min(retries_used, self.settings.max_retries),
                    total_latency_ms=total_ms,
                    llm_cost_usd=round(total_llm_cost, 6),
                    error_message=last_error or "Query failed after max self-correction retries.",
                    steps=steps,
                ),
                source,
            )

        # 6. Runtime PII Masking
        mask_start = time.perf_counter()
        mask_res = self.pii_masker.mask_rows(exec_res.rows, output_pii_map)
        masked_detail = (
            f"Masked {len(mask_res.masked_columns)} PII column(s): {', '.join(mask_res.masked_columns.keys())}"
            if mask_res.masked_columns
            else "No PII columns in result projection"
        )
        _emit("pii_masker", "ok", masked_detail, (time.perf_counter() - mask_start) * 1000.0)

        # 7. Smart Data Analyst & Chart Synthesizer
        insight_text, chart_spec, analyst_resp = self.analyst.analyze(
            question=question,
            intent=intent_res.intent,
            sql=validated_sql,
            columns=exec_res.columns,
            rows=mask_res.rows,
            tier=final_tier,  # type: ignore[arg-type]
            mode=self.settings.analyst_mode,
        )
        total_llm_cost += analyst_resp.cost_usd
        _emit(
            "analyst_agent",
            "ok",
            f"Synthesized insight ({analyst_resp.model}) & {chart_spec.chart_type} chart",
            analyst_resp.latency_ms,
        )

        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        total_llm_cost = round(total_llm_cost, 6)

        response = QueryResponse(
            question=question,
            status="success",
            intent=intent_res.intent,
            sql=validated_sql,
            columns=exec_res.columns,
            rows=mask_res.rows,
            row_count=exec_res.row_count,
            insight=insight_text,
            chart=chart_spec,
            selected_tables=selected_table_names,
            matched_metrics=matched_metric_names,
            masked_pii_columns=dict(mask_res.masked_columns),
            cache_hit=False,
            cache_type="none",
            cache_similarity=None,
            cache_backend=self.cache.backend_name,
            model_tier=final_tier,
            model_used=final_model,
            retries_used=retries_used,
            total_latency_ms=total_ms,
            llm_cost_usd=total_llm_cost,
            steps=steps,
        )

        if use_cache:
            self.cache.set(question, response.model_dump())

        self.telemetry.succeeded += 1
        if retries_used == 0:
            self.telemetry.first_pass_successes += 1
        if final_tier == "strong":
            self.telemetry.strong_tier_runs += 1
        else:
            self.telemetry.fast_tier_runs += 1
        self.telemetry.latencies_ms.append(total_ms)
        self.telemetry.costs_usd.append(total_llm_cost)

        return self._record_and_return(response, source)

    def get_telemetry(self) -> TelemetrySummary:
        t = self.telemetry
        executed = t.succeeded + t.failed
        total_tier = t.fast_tier_runs + t.strong_tier_runs
        p50 = float(np.percentile(t.latencies_ms, 50)) if t.latencies_ms else 0.0
        p95 = float(np.percentile(t.latencies_ms, 95)) if t.latencies_ms else 0.0
        total_cost = sum(t.costs_usd)
        avg_cost = total_cost / len(t.costs_usd) if t.costs_usd else 0.0
        return TelemetrySummary(
            total_queries=t.total_queries,
            succeeded=t.succeeded,
            blocked=t.blocked,
            failed=t.failed,
            cache_hits=t.cache_hits,
            exact_cache_hits=t.exact_cache_hits,
            semantic_cache_hits=t.semantic_cache_hits,
            cache_hit_rate_pct=round(100.0 * t.cache_hits / max(1, t.total_queries), 1),
            cache_backend=self.cache.backend_name,
            first_pass_success_rate_pct=round(100.0 * t.first_pass_successes / max(1, executed), 1),
            overall_success_rate_pct=round(100.0 * t.succeeded / max(1, executed), 1),
            fast_tier_pct=round(100.0 * t.fast_tier_runs / max(1, total_tier), 1),
            strong_tier_pct=round(100.0 * t.strong_tier_runs / max(1, total_tier), 1),
            p50_latency_ms=round(p50, 2),
            p95_latency_ms=round(p95, 2),
            avg_llm_cost_usd=round(avg_cost, 6),
            total_llm_cost_usd=round(total_cost, 6),
        )
