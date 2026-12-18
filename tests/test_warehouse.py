"""Tests for the 80-table enterprise DuckDB warehouse and read-only executor."""

from __future__ import annotations

import duckdb
import pytest

from agentic_sql.warehouse.db import QueryExecutionError, WarehouseExecutor
from agentic_sql.warehouse.schema_registry import DOMAINS, SCHEMA_REGISTRY, get_all_table_names


def test_exactly_80_tables_across_8_domains() -> None:
    assert len(DOMAINS) == 8
    assert len(SCHEMA_REGISTRY) == 80
    assert len(get_all_table_names()) == 80
    for dom in DOMAINS:
        count = sum(1 for t in SCHEMA_REGISTRY.values() if t.domain == dom)
        assert count == 10, f"Domain {dom} expected 10 tables, got {count}"


def test_all_80_tables_seeded_in_duckdb(seeded_db_path) -> None:
    conn = duckdb.connect(str(seeded_db_path), read_only=True)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
            ).fetchall()
        }
        assert tables == set(SCHEMA_REGISTRY.keys())
        for name in tables:
            cnt = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            assert cnt > 0, f"Table {name} is empty"
    finally:
        conn.close()


def test_read_only_executor_blocks_mutations(seeded_db_path) -> None:
    executor = WarehouseExecutor(seeded_db_path)
    with pytest.raises(QueryExecutionError):
        executor.execute_readonly("DELETE FROM orders WHERE order_id = 1")
