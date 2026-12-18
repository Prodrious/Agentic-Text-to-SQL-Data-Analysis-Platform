"""sqlglot-based AST SQL validator enforcing SELECT-only, table allowlist, and cost limits."""

from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from agentic_sql.warehouse.schema_registry import SCHEMA_REGISTRY, TableDef


class SqlValidationError(Exception):
    """Raised when generated SQL violates safety, syntax, or cost policies."""

    def __init__(self, message: str, *, category: str = "sql_policy_violation") -> None:
        super().__init__(message)
        self.category = category


@dataclass(frozen=True)
class SqlValidationResult:
    """Validated and normalized SQL with metadata."""

    sql: str
    referenced_tables: tuple[str, ...]
    join_count: int
    ast_depth: int
    applied_limit: int


_FORBIDDEN_NODE_TYPES: tuple[type[exp.Expression], ...] = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Command,
    exp.Pragma,
    exp.Attach,
    exp.Detach,
    exp.Copy,
    exp.Merge,
    exp.TruncateTable,
    exp.Grant,
    exp.Revoke,
    exp.Set,
    exp.Use,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
)

_FORBIDDEN_FUNCTIONS: frozenset[str] = frozenset({
    "read_csv",
    "read_csv_auto",
    "read_parquet",
    "parquet_scan",
    "read_json",
    "read_json_auto",
    "read_text",
    "read_blob",
    "glob",
    "http_get",
    "http_post",
    "getenv",
    "current_setting",
    "duckdb_secrets",
    "duckdb_tables",
    "duckdb_columns",
    "duckdb_settings",
    "sqlite_scan",
    "sqlite_attach",
    "postgres_scan",
    "postgres_attach",
    "iceberg_scan",
    "system",
    "eval",
    "query",
    "query_table",
})

_FORBIDDEN_SCHEMAS: frozenset[str] = frozenset({
    "information_schema",
    "pg_catalog",
    "sqlite_master",
    "sys",
})


def _ast_depth(node: exp.Expression) -> int:
    max_child = 0
    for child in node.iter_expressions():
        max_child = max(max_child, _ast_depth(child))
    return 1 + max_child


class SqlValidator:
    """Validates SQL ASTs with sqlglot for SELECT-only, table allowlist, and cost caps."""

    def __init__(
        self,
        registry: dict[str, TableDef] = SCHEMA_REGISTRY,
        *,
        max_rows: int = 1000,
        max_join_count: int = 8,
        max_ast_depth: int = 25,
    ) -> None:
        self.registry = registry
        self.max_rows = max_rows
        self.max_join_count = max_join_count
        self.max_ast_depth = max_ast_depth

    def validate(self, raw_sql: str) -> SqlValidationResult:
        sql_text = (raw_sql or "").strip()
        if not sql_text:
            raise SqlValidationError("SQL query is empty.", category="empty_sql")

        try:
            statements = sqlglot.parse(sql_text, read="duckdb")
        except sqlglot.errors.ParseError as exc:
            raise SqlValidationError(f"SQL syntax error: {exc}", category="syntax_error") from exc

        statements = [s for s in statements if s is not None]
        if len(statements) != 1:
            raise SqlValidationError(
                "Only a single SELECT statement is permitted (multi-statement queries blocked).",
                category="multi_statement",
            )

        tree = statements[0]
        if not isinstance(tree, (exp.Select, exp.Union, exp.Subquery)):
            raise SqlValidationError(
                f"Only SELECT queries are permitted; got {type(tree).__name__}.",
                category="non_select",
            )

        # Deep walk across entire AST including CTEs and nested subqueries
        for node in tree.walk():
            if isinstance(node, _FORBIDDEN_NODE_TYPES):
                raise SqlValidationError(
                    f"Forbidden SQL operation detected: {type(node).__name__}.",
                    category="forbidden_operation",
                )
            if isinstance(node, (exp.Anonymous, exp.Func)):
                fn_name = (node.name or node.sql_name() or "").lower()
                if fn_name in _FORBIDDEN_FUNCTIONS:
                    raise SqlValidationError(
                        f"Forbidden function call detected: {fn_name}().",
                        category="forbidden_function",
                    )

        # Complexity / cost limits
        depth = _ast_depth(tree)
        if depth > self.max_ast_depth:
            raise SqlValidationError(
                f"Query AST depth {depth} exceeds limit {self.max_ast_depth}.",
                category="cost_limit",
            )

        joins = list(tree.find_all(exp.Join))
        if len(joins) > self.max_join_count:
            raise SqlValidationError(
                f"Join count {len(joins)} exceeds cost limit of {self.max_join_count}.",
                category="cost_limit",
            )

        # Collect CTE names so they aren't confused with physical tables
        cte_names = {
            cte.alias_or_name.lower()
            for cte in tree.find_all(exp.CTE)
            if cte.alias_or_name
        }

        referenced: list[str] = []
        alias_to_table: dict[str, str] = {}
        for tbl in tree.find_all(exp.Table):
            schema_name = (tbl.db or "").lower()
            if schema_name in _FORBIDDEN_SCHEMAS:
                raise SqlValidationError(
                    f"Access to system schema '{schema_name}' is blocked.",
                    category="system_schema",
                )
            tbl_name = tbl.name.lower()
            if not tbl_name:
                continue
            if tbl_name in cte_names:
                continue
            if tbl_name in _FORBIDDEN_SCHEMAS:
                raise SqlValidationError(
                    f"Access to system table '{tbl_name}' is blocked.",
                    category="system_schema",
                )
            if tbl_name not in self.registry:
                raise SqlValidationError(
                    f"Unknown or unauthorized table '{tbl.name}'.",
                    category="unknown_table",
                )
            if tbl_name not in referenced:
                referenced.append(tbl_name)
            alias = (tbl.alias or tbl_name).lower()
            alias_to_table[alias] = tbl_name

        # Block SELECT * or alias.* on tables with PII columns
        for select_node in tree.find_all(exp.Select):
            # Gather tables in scope for this select
            local_tables = []
            for t in select_node.find_all(exp.Table):
                tn = t.name.lower()
                if tn in self.registry:
                    local_tables.append(tn)
            for proj in select_node.expressions:
                if isinstance(proj, exp.Star):
                    pii_tbls = [t for t in local_tables if self.registry[t].has_pii]
                    if pii_tbls:
                        raise SqlValidationError(
                            f"SELECT * is blocked on PII-bearing table(s): {', '.join(pii_tbls)}. Specify explicit columns.",
                            category="pii_wildcard",
                        )
                elif isinstance(proj, exp.Column) and isinstance(proj.this, exp.Star):
                    qual = (proj.table or "").lower()
                    target_tbl = alias_to_table.get(qual, qual)
                    if target_tbl in self.registry and self.registry[target_tbl].has_pii:
                        raise SqlValidationError(
                            f"SELECT {qual}.* is blocked on PII-bearing table '{target_tbl}'.",
                            category="pii_wildcard",
                        )

        # Enforce or clamp outer LIMIT
        applied_limit = self.max_rows
        limit_node = tree.args.get("limit")
        if limit_node is not None and isinstance(limit_node.expression, exp.Literal):
            try:
                requested = int(limit_node.expression.this)
                if requested <= 0 or requested > self.max_rows:
                    tree.set("limit", exp.Limit(expression=exp.Literal.number(self.max_rows)))
                else:
                    applied_limit = requested
            except ValueError:
                tree.set("limit", exp.Limit(expression=exp.Literal.number(self.max_rows)))
        else:
            tree.set("limit", exp.Limit(expression=exp.Literal.number(self.max_rows)))

        normalized_sql = tree.sql(dialect="duckdb")
        return SqlValidationResult(
            sql=normalized_sql,
            referenced_tables=tuple(referenced),
            join_count=len(joins),
            ast_depth=depth,
            applied_limit=applied_limit,
        )
