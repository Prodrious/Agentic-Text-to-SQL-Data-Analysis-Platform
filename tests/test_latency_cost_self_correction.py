"""Tests for semantic caching, Smart Analyst cost reduction, and Self-Correction v2."""

from __future__ import annotations

import numpy as np

from agentic_sql.agents.pipeline import AgenticSqlPipeline
from agentic_sql.cache.redis_cache import QueryCache
from agentic_sql.config import Settings
from agentic_sql.llm.client import LLMClient, LLMResponse
from agentic_sql.rag.schema_retriever import SchemaRetriever
from agentic_sql.warehouse.db import WarehouseExecutor


class _ControlledEmbeddingProvider:
    backend_name = "controlled"
    model_id = "controlled:v1"

    def _vec_for(self, text: str) -> np.ndarray:
        low = text.lower()
        vec = np.zeros(8, dtype=np.float32)
        if "mrr" in low or "recurring revenue" in low:
            vec[0] = 1.0
            vec[1] = 0.25 if "subscription" in low else 0.15
        elif "headcount" in low or "employee" in low:
            vec[4] = 1.0
        else:
            vec[7] = 1.0
        return (vec / np.linalg.norm(vec)).astype(np.float32)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.vstack([self._vec_for(t) for t in texts]).astype(np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self._vec_for(text)


class _TrackingLLM(LLMClient):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.generate_calls = 0
        self.summary_calls = 0

    def generate_sql(self, **kwargs) -> LLMResponse:
        self.generate_calls += 1
        return super().generate_sql(**kwargs)

    def summarize_results(self, **kwargs) -> LLMResponse:
        self.summary_calls += 1
        return super().summarize_results(**kwargs)


class _EmptyFilterThenFixedLLM(LLMClient):
    """Emits a misspelled literal filter ('canceled') on attempt 1, then fixes using DISTINCT hints."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.captured_feedbacks: list[str | None] = []

    def generate_sql(
        self,
        *,
        question: str,
        schema_context: str,
        tier: str,
        model_name: str,
        previous_sql: str | None = None,
        error_feedback: str | None = None,
    ) -> LLMResponse:
        self.captured_feedbacks.append(error_feedback)
        if len(self.captured_feedbacks) == 1:
            bad_literal_sql = (
                "SELECT COUNT(*) AS cnt, SUM(net_amount) AS rev "
                "FROM orders WHERE status = 'canceled' LIMIT 10"
            )
            return LLMResponse(
                text=bad_literal_sql,
                model=model_name,
                tier=tier,  # type: ignore[arg-type]
                input_tokens=100,
                output_tokens=20,
                cost_usd=0.0001,
                latency_ms=4.0,
            )
        fixed_sql = (
            "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS rev "
            "FROM orders WHERE status = 'cancelled' LIMIT 10"
        )
        return LLMResponse(
            text=fixed_sql,
            model=model_name,
            tier=tier,  # type: ignore[arg-type]
            input_tokens=140,
            output_tokens=22,
            cost_usd=0.0002,
            latency_ms=4.0,
        )


class _BinderErrorCapturingLLM(LLMClient):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.feedbacks: list[str | None] = []

    def generate_sql(self, *, previous_sql=None, error_feedback=None, tier="fast", model_name="m", **kwargs) -> LLMResponse:
        self.feedbacks.append(error_feedback)
        if len(self.feedbacks) == 1:
            return LLMResponse(
                text="SELECT bad_col_name FROM orders LIMIT 5",
                model=model_name,
                tier=tier,  # type: ignore[arg-type]
                input_tokens=80,
                output_tokens=15,
                cost_usd=0.0001,
                latency_ms=2.0,
            )
        return LLMResponse(
            text="SELECT COUNT(*) AS cnt FROM orders LIMIT 5",
            model=model_name,
            tier=tier,  # type: ignore[arg-type]
            input_tokens=100,
            output_tokens=15,
            cost_usd=0.0002,
            latency_ms=2.0,
        )


def test_semantic_cache_hits_paraphrase_and_skips_unrelated(test_settings: Settings) -> None:
    emb = _ControlledEmbeddingProvider()
    retriever = SchemaRetriever(embedding_provider=emb)
    cache = QueryCache(
        "",
        schema_version=test_settings.schema_version,
        force_fake=True,
        embedding_provider=emb,
        semantic_enabled=True,
        semantic_threshold=0.90,
    )
    cache.clear()
    pipe = AgenticSqlPipeline(
        test_settings,
        cache=cache,
        executor=WarehouseExecutor(test_settings.duckdb_path),
        schema_retriever=retriever,
    )

    first = pipe.run("What is monthly recurring revenue by subscription plan?")
    assert first.status == "success"
    assert first.cache_hit is False
    assert first.cache_type == "none"

    # Paraphrased question -> cosine sim > 0.90 -> semantic cache hit at $0 cost
    paraphrase = pipe.run("Show MRR across plans")
    assert paraphrase.status == "success"
    assert paraphrase.cache_hit is True
    assert paraphrase.cache_type == "semantic"
    assert (paraphrase.cache_similarity or 0.0) >= 0.90
    assert paraphrase.llm_cost_usd == 0.0
    assert paraphrase.rows == first.rows

    # Unrelated question -> cosine sim 0.0 -> cache miss
    unrelated = pipe.run("Show employee headcount by department")
    assert unrelated.status == "success"
    assert unrelated.cache_hit is False
    assert unrelated.cache_type == "none"

    telem = pipe.get_telemetry()
    assert telem.cache_hits == 1
    assert telem.semantic_cache_hits == 1
    assert telem.exact_cache_hits == 0


def test_smart_analyst_mode_skips_llm_summary_on_fast_tier(test_settings: Settings) -> None:
    llm = _TrackingLLM(test_settings)
    cache = QueryCache("", force_fake=True, semantic_enabled=False)
    pipe = AgenticSqlPipeline(
        test_settings,
        llm_client=llm,
        cache=cache,
        executor=WarehouseExecutor(test_settings.duckdb_path),
    )

    # Fast-tier query -> auto analyst mode uses deterministic summary (0 summary LLM calls)
    fast_res = pipe.run("What is the monthly recurring revenue by plan?", use_cache=False)
    assert fast_res.status == "success"
    assert fast_res.model_tier == "fast"
    assert llm.generate_calls == 1
    assert llm.summary_calls == 0

    # Complex strong-tier query -> auto analyst mode invokes LLM summary
    strong_res = pipe.run("Compare monthly cohort retention and churn rate versus margin", use_cache=False)
    assert strong_res.status == "success"
    assert strong_res.model_tier == "strong"
    assert llm.summary_calls == 1


def test_empty_result_sanity_retry_injects_distinct_values(test_settings: Settings) -> None:
    llm = _EmptyFilterThenFixedLLM(test_settings)
    cache = QueryCache("", force_fake=True, semantic_enabled=False)
    pipe = AgenticSqlPipeline(
        test_settings,
        llm_client=llm,
        cache=cache,
        executor=WarehouseExecutor(test_settings.duckdb_path),
    )

    res = pipe.run("Total revenue for canceled orders", use_cache=False)
    assert res.status == "success"
    assert res.retries_used == 1
    assert res.rows[0]["cnt"] > 0
    assert res.rows[0]["rev"] > 0
    assert llm.captured_feedbacks[1] is not None
    assert "orders.status actual values" in llm.captured_feedbacks[1]
    assert "cancelled" in llm.captured_feedbacks[1]


def test_binder_error_injects_available_columns(test_settings: Settings) -> None:
    llm = _BinderErrorCapturingLLM(test_settings)
    cache = QueryCache("", force_fake=True, semantic_enabled=False)
    pipe = AgenticSqlPipeline(
        test_settings,
        llm_client=llm,
        cache=cache,
        executor=WarehouseExecutor(test_settings.duckdb_path),
    )

    res = pipe.run("Count orders", use_cache=False)
    assert res.status == "success"
    assert res.retries_used == 1
    assert llm.feedbacks[1] is not None
    assert "Available columns for referenced tables: orders(" in llm.feedbacks[1]


def test_fetch_distinct_samples_blocks_pii_columns(test_settings: Settings) -> None:
    executor = WarehouseExecutor(test_settings.duckdb_path)
    assert executor.fetch_distinct_samples("orders", "status")  # non-PII allowed
    assert executor.fetch_distinct_samples("users", "email") == []  # PII blocked
    assert executor.fetch_distinct_samples("employees", "ssn_last4") == []  # PII blocked
