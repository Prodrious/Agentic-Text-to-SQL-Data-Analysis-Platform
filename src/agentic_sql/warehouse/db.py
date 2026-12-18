"""Read-only DuckDB query execution engine with safety limits and timing."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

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


def _serialize_value(val: Any) -> Any:
    if hasattr(val, "isoformat"):
        return val.isoformat()
    if isinstance(val, float):
        return round(val, 4)
    return val
