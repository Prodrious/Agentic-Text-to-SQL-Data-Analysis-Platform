"""Self-correction diagnostics: column hints on SQL/Binder errors and DISTINCT hints on empty results."""

from __future__ import annotations

from typing import Any

import sqlglot
from sqlglot import exp

from agentic_sql.warehouse.db import WarehouseExecutor
from agentic_sql.warehouse.schema_registry import SCHEMA_REGISTRY, TableDef


def build_error_diagnostics(
    sql: str | None,
    error_msg: str,
    registry: dict[str, TableDef] = SCHEMA_REGISTRY,
) -> str:
    """Enrich SQL/Binder error feedback with exact column names of referenced tables."""
    if not sql:
        return error_msg
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except sqlglot.errors.ParseError:
        return error_msg

    hints: list[str] = []
    seen: set[str] = set()
    for tbl_node in tree.find_all(exp.Table):
        tname = tbl_node.name.lower()
        if tname in registry and tname not in seen:
            seen.add(tname)
            cols = ", ".join(c.name for c in registry[tname].columns)
            hints.append(f"{tname}({cols})")

    if not hints:
        return error_msg
    return f"{error_msg}\nAvailable columns for referenced tables: {'; '.join(hints)}"


def detect_empty_or_null_result(sql: str, rows: list[dict[str, Any]]) -> bool:
    """Detect suspicious 0-row or all-NULL/0 aggregate results on filtered queries."""
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except sqlglot.errors.ParseError:
        return False

    if tree.find(exp.Where) is None:
        return False

    if len(rows) == 0:
        return True

    if len(rows) == 1:
        vals = list(rows[0].values())
        if vals and all(v is None or v == 0 for v in vals):
            return True
    return False


def build_empty_result_feedback(
    sql: str,
    executor: WarehouseExecutor,
    registry: dict[str, TableDef] = SCHEMA_REGISTRY,
) -> str:
    """Inspect WHERE literal predicates and return actual DuckDB DISTINCT values for self-correction."""
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except sqlglot.errors.ParseError:
        return "Query returned 0 rows or empty aggregates. Check WHERE filter values and join conditions."

    alias_to_table: dict[str, str] = {}
    referenced_tables: list[str] = []
    for tbl_node in tree.find_all(exp.Table):
        tname = tbl_node.name.lower()
        if tname in registry:
            referenced_tables.append(tname)
            alias_to_table[(tbl_node.alias or tname).lower()] = tname

    def _resolve_table_for_col(col_expr: exp.Column) -> tuple[str, str] | None:
        cname = col_expr.name.lower()
        qual = (col_expr.table or "").lower()
        if qual:
            tname = alias_to_table.get(qual, qual)
            if tname in registry:
                return tname, cname
            return None
        for tname in referenced_tables:
            if any(c.name.lower() == cname for c in registry[tname].columns):
                return tname, cname
        return None

    inspected: set[tuple[str, str]] = set()
    sample_hints: list[str] = []

    for node in tree.walk():
        col_node: exp.Column | None = None
        if isinstance(node, exp.EQ):
            if isinstance(node.left, exp.Column) and isinstance(node.right, exp.Literal) and node.right.is_string:
                col_node = node.left
            elif isinstance(node.right, exp.Column) and isinstance(node.left, exp.Literal) and node.left.is_string:
                col_node = node.right
        elif (
            isinstance(node, exp.In)
            and isinstance(node.this, exp.Column)
            and any(isinstance(e, exp.Literal) and e.is_string for e in node.expressions)
        ):
            col_node = node.this

        if col_node is None:
            continue
        resolved = _resolve_table_for_col(col_node)
        if resolved is None or resolved in inspected:
            continue
        inspected.add(resolved)
        tname, cname = resolved
        samples = executor.fetch_distinct_samples(tname, cname, limit=12)
        if samples:
            sample_hints.append(f"{tname}.{cname} actual values: {samples}")

    if sample_hints:
        return (
            "Query returned 0 matching rows (or NULL/0 aggregate). "
            "Check literal filter spelling/casing against actual database values: "
            + "; ".join(sample_hints)
        )
    return "Query returned 0 matching rows (or NULL/0 aggregate). Check WHERE filters and JOIN keys."
