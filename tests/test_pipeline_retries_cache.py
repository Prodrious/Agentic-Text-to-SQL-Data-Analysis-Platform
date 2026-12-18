"""Tests for multi-agent pipeline execution, 3-retry self-correction, model tiering, and Redis cache."""

from __future__ import annotations

from agentic_sql.agents.pipeline import AgenticSqlPipeline
from agentic_sql.cache.redis_cache import QueryCache
from agentic_sql.config import Settings
from agentic_sql.llm.client import LLMClient, LLMResponse
from agentic_sql.warehouse.db import WarehouseExecutor


class _FlakyThenValidLLM(LLMClient):
    """Test double that fails SQL execution twice before self-correcting on attempt 3."""

    def __init__(self, settings: Settings, fail_count: int = 2) -> None:
        super().__init__(settings)
        self.calls = 0
        self.fail_count = fail_count
        self.observed_tiers: list[str] = []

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
        self.calls += 1
        self.observed_tiers.append(tier)
        if self.calls <= self.fail_count:
            bad_sql = "SELECT nonexistent_column_xyz FROM orders LIMIT 5"
            return LLMResponse(
                text=bad_sql,
                model=model_name,
                tier=tier,  # type: ignore[arg-type]
                input_tokens=120,
                output_tokens=20,
                cost_usd=0.0001,
                latency_ms=5.0,
            )
        return super().generate_sql(
            question=question,
            schema_context=schema_context,
            tier=tier,  # type: ignore[arg-type]
            model_name=model_name,
            previous_sql=previous_sql,
            error_feedback=error_feedback,
        )


def test_pipeline_end_to_end_and_cache_hit(pipeline: AgenticSqlPipeline) -> None:
    q = "What is the monthly recurring revenue and ARR by subscription plan?"
    first = pipeline.run(q)
    assert first.status == "success"
    assert first.cache_hit is False
    assert first.row_count > 0
    assert "subscriptions" in first.selected_tables
    assert first.llm_cost_usd > 0.0

    # Repeat with differing whitespace/punctuation -> normalized cache hit
    second = pipeline.run("  what is the monthly recurring revenue and arr by subscription plan  ")
    assert second.status == "success"
    assert second.cache_hit is True
    assert second.llm_cost_usd == 0.0
    assert second.rows == first.rows

    telem = pipeline.get_telemetry()
    assert telem.total_queries == 2
    assert telem.cache_hits == 1
    assert telem.cache_hit_rate_pct == 50.0


def test_pipeline_pii_masking_end_to_end(pipeline: AgenticSqlPipeline) -> None:
    res = pipeline.run("List top customers with their email and phone by lifetime spend", use_cache=False)
    assert res.status == "success"
    assert res.row_count > 0
    assert "email" in res.masked_pii_columns
    assert "phone" in res.masked_pii_columns
    for row in res.rows:
        assert "***@" in str(row["email"])
        assert "***-***-" in str(row["phone"])


def test_three_retry_self_correction_and_tier_escalation(test_settings: Settings) -> None:
    flaky_llm = _FlakyThenValidLLM(test_settings, fail_count=2)
    cache = QueryCache("", force_fake=True)
    cache.clear()
    pipe = AgenticSqlPipeline(
        test_settings,
        llm_client=flaky_llm,
        cache=cache,
        executor=WarehouseExecutor(test_settings.duckdb_path),
    )

    res = pipe.run("Show monthly revenue trend", use_cache=False)
    assert res.status == "success"
    assert res.retries_used == 2
    assert flaky_llm.calls == 3
    assert flaky_llm.observed_tiers[0] == "fast"
    assert flaky_llm.observed_tiers[1] == "strong"
    assert flaky_llm.observed_tiers[2] == "strong"
    assert res.model_tier == "strong"


def test_max_retries_exhausted_returns_error(test_settings: Settings) -> None:
    always_broken = _FlakyThenValidLLM(test_settings, fail_count=10)
    cache = QueryCache("", force_fake=True)
    pipe = AgenticSqlPipeline(
        test_settings,
        llm_client=always_broken,
        cache=cache,
        executor=WarehouseExecutor(test_settings.duckdb_path),
    )

    res = pipe.run("Show monthly revenue trend", use_cache=False)
    assert res.status == "error"
    assert res.retries_used == 3
    assert always_broken.calls == 4  # 1 initial + 3 retries
    assert "nonexistent_column_xyz" in (res.error_message or "")
