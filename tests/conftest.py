"""Shared pytest fixtures for isolated DuckDB warehouse and pipeline testing."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentic_sql.agents.pipeline import AgenticSqlPipeline
from agentic_sql.cache.redis_cache import QueryCache
from agentic_sql.config import Settings
from agentic_sql.warehouse.db import WarehouseExecutor
from agentic_sql.warehouse.seed import seed_database


@pytest.fixture(scope="session")
def seeded_db_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    db_file = tmp_path_factory.mktemp("warehouse") / "test_warehouse.duckdb"
    return seed_database(db_file, force=True)


@pytest.fixture
def test_settings(seeded_db_path: Path, tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="mock",
        embedding_provider="hash",
        embedding_cache_path=tmp_path / "schema_embeddings.npz",
        trace_history_path=tmp_path / "query_traces.jsonl",
        duckdb_path=seeded_db_path,
        redis_url="",
        max_query_rows=1000,
        max_retries=3,
    )


@pytest.fixture
def pipeline(test_settings: Settings) -> AgenticSqlPipeline:
    cache = QueryCache("", schema_version=test_settings.schema_version, force_fake=True)
    cache.clear()
    executor = WarehouseExecutor(
        test_settings.duckdb_path,
        max_rows=test_settings.max_query_rows,
        timeout_seconds=test_settings.query_timeout_seconds,
    )
    return AgenticSqlPipeline(test_settings, cache=cache, executor=executor)
