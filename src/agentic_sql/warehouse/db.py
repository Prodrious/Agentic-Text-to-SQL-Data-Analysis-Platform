"""Read-only DuckDB query execution engine with safety limits and timing."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from agentic_sql.warehouse.schema_registry import SCHEMA_REGISTRY
from agentic_sql.warehouse.seed import ensure_warehouse


@dataclass
class QueryExecutionResult:
    """Result returned by read-only DuckDB query execution."""

    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    execution_ms: float


class QueryExecutionError(Exception):
    """Raised when DuckDB query execution fails or times out."""


class WarehouseExecutor:
    """Executes validated read-only SQL queries against the DuckDB warehouse."""

    def __init__(self, db_path: Path | str, *, max_rows: int = 1000, timeout_seconds: float = 10.0) -> None:
        self.db_path = Path(db_path)
        self.max_rows = max_rows
        self.timeout_seconds = timeout_seconds
        ensure_warehouse(self.db_path)

    def execute_readonly(self, sql: str) -> QueryExecutionResult:
        """Execute a validated SELECT query in read-only mode with timeout protection."""
        start = time.perf_counter()
        conn = duckdb.connect(str(self.db_path), read_only=True)
        timed_out = False

        def _interrupt() -> None:
            nonlocal timed_out
            timed_out = True
            try:
                conn.interrupt()
            except duckdb.Error:
                return

        timer = threading.Timer(self.timeout_seconds, _interrupt)
        timer.start()
        try:
            conn.execute("SET threads TO 2;")
            conn.execute("SET memory_limit = '512MB';")
            conn.execute(f"EXPLAIN {sql}")
            cursor = conn.execute(sql)
            description = cursor.description or []
            columns = [col[0] for col in description]
            raw_rows = cursor.fetchmany(self.max_rows)
            records = [
                {col: _serialize_value(val) for col, val in zip(columns, row)}
                for row in raw_rows
            ]
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return QueryExecutionResult(
                columns=columns,
                rows=records,
                row_count=len(records),
                execution_ms=round(elapsed_ms, 2),
            )
        except Exception as exc:
            if timed_out:
                raise QueryExecutionError(
                    f"Query exceeded timeout limit of {self.timeout_seconds}s"
                ) from exc
            raise QueryExecutionError(str(exc)) from exc
        finally:
            timer.cancel()
            conn.close()

    def fetch_distinct_samples(self, table_name: str, column_name: str, limit: int = 12) -> list[str]:
        """Return distinct non-NULL sample values for a non-PII allowlisted column."""
        tbl = SCHEMA_REGISTRY.get(table_name.lower())
        if tbl is None:
            return []
        col_def = next((c for c in tbl.columns if c.name.lower() == column_name.lower()), None)
        if col_def is None or col_def.pii_type is not None:
            return []

        conn = duckdb.connect(str(self.db_path), read_only=True)
        try:
            rows = conn.execute(
                f'SELECT DISTINCT "{col_def.name}" FROM "{tbl.name}" '
                f'WHERE "{col_def.name}" IS NOT NULL LIMIT {int(limit)}'
            ).fetchall()
            return [str(r[0]) for r in rows]
        except duckdb.Error:
            return []
        finally:
            conn.close()


def _serialize_value(val: Any) -> Any:
    if hasattr(val, "isoformat"):
        return val.isoformat()
    if isinstance(val, float):
        return round(val, 4)
    return val
