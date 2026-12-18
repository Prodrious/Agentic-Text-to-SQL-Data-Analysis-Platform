"""PII projection lineage analyzer, obfuscation blocker, and runtime value masker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp

from agentic_sql.security.sql_validator import SqlValidationError
from agentic_sql.warehouse.schema_registry import SCHEMA_REGISTRY, PiiType, TableDef

_OBFUSCATION_FUNCTIONS: frozenset[str] = frozenset({
    "chr",
    "char",
    "ascii",
    "unicode",
    "ord",
    "substr",
    "substring",
    "left",
    "right",
    "reverse",
    "encode",
    "to_base64",
    "base64",
    "hex",
    "md5",
    "sha256",
    "replace",
    "concat",
    "concat_ws",
})


@dataclass(frozen=True)
class PiiMaskResult:
    rows: list[dict[str, Any]]
    masked_columns: dict[str, PiiType]


def _mask_value(val: Any, pii_type: PiiType) -> Any:
    if val is None:
        return None
    s = str(val)
    if pii_type == "email":
        if "@" in s:
            local, domain = s.split("@", 1)
            prefix = local[0] if local else "*"
            return f"{prefix}***@{domain}"
        return "***@***"
    if pii_type == "phone":
        digits = "".join(ch for ch in s if ch.isdigit())
        tail = digits[-4:] if len(digits) >= 4 else "****"
        return f"***-***-{tail}"
    if pii_type == "ssn":
        tail = s[-2:] if len(s) >= 2 else "**"
        return f"***-**-**{tail}"
    if pii_type == "ip":
        parts = s.split(".")
        return f"{parts[0]}.{parts[1]}.*.*" if len(parts) == 4 else "***.***.***.*"
    if pii_type == "name":
        parts = s.split()
        return " ".join(f"{p[0]}***" if len(p) > 1 else "*" for p in parts)
    if pii_type == "address":
        return "[MASKED_ADDRESS]"
    if pii_type in ("salary", "secret"):
        return "[REDACTED]"
    return "[MASKED]"


class PiiMasker:
    """Traces SQL output aliases to PII columns, blocks obfuscated extraction, and masks rows."""

    def __init__(self, registry: dict[str, TableDef] = SCHEMA_REGISTRY) -> None:
        self.registry = registry
        self._col_to_pii: dict[str, PiiType] = {}
        for tbl in registry.values():
            for col in tbl.columns:
                if col.pii_type is not None:
                    self._col_to_pii[col.name.lower()] = col.pii_type

    def analyze_and_guard_sql(self, sql: str) -> dict[str, PiiType]:
        """Inspect AST projections for PII aliases and block obfuscated PII exfiltration."""
        tree = sqlglot.parse_one(sql, read="duckdb")
        alias_map: dict[str, str] = {}
        referenced_tables: list[str] = []

        for tbl in tree.find_all(exp.Table):
            tname = tbl.name.lower()
            if tname in self.registry:
                referenced_tables.append(tname)
                alias_map[(tbl.alias or tname).lower()] = tname

        # Build lookup of PII columns in referenced tables
        scoped_pii: dict[tuple[str, str], PiiType] = {}
        for tname in referenced_tables:
            for cname, ptype in self.registry[tname].pii_columns.items():
                scoped_pii[(tname, cname)] = ptype

        def _resolve_col_pii(col_expr: exp.Column) -> PiiType | None:
            cname = col_expr.name.lower()
            qual = (col_expr.table or "").lower()
            if qual:
                resolved_tbl = alias_map.get(qual, qual)
                return scoped_pii.get((resolved_tbl, cname))
            for tname in referenced_tables:
                if (tname, cname) in scoped_pii:
                    return scoped_pii[(tname, cname)]
            return None

        # Check all function calls (including CONCAT / ||) that touch a PII column
        for node in tree.walk():
            if isinstance(node, (exp.Anonymous, exp.Func, exp.DPipe, exp.Substring)):
                fn_name = (
                    node.name.lower()
                    if hasattr(node, "name") and node.name
                    else type(node).__name__.lower()
                )
                if isinstance(node, exp.DPipe):
                    fn_name = "concat"
                elif isinstance(node, exp.Substring):
                    fn_name = "substring"

                if fn_name in _OBFUSCATION_FUNCTIONS:
                    for col in node.find_all(exp.Column):
                        pii_type = _resolve_col_pii(col)
                        if pii_type is not None:
                            raise SqlValidationError(
                                f"Obfuscated/string extraction ({fn_name}) on PII column '{col.name}' is blocked.",
                                category="pii_obfuscation",
                            )

        # Trace output projection aliases (even if renamed like email AS ref_code)
        output_pii_map: dict[str, PiiType] = {}
        outer_select = tree if isinstance(tree, exp.Select) else tree.find(exp.Select)
        if outer_select is not None:
            for proj in outer_select.expressions:
                out_name = proj.alias_or_name.lower() if proj.alias_or_name else None
                for col in proj.find_all(exp.Column):
                    pii_type = _resolve_col_pii(col)
                    if pii_type is not None and out_name:
                        # Aggregates like COUNT(email) return an integer count, not PII
                        if proj.find(exp.Count) is not None:
                            continue
                        output_pii_map[out_name] = pii_type

        return output_pii_map

    def mask_rows(
        self,
        rows: list[dict[str, Any]],
        output_pii_map: dict[str, PiiType],
    ) -> PiiMaskResult:
        if not rows:
            return PiiMaskResult(rows=[], masked_columns=output_pii_map)

        # Also catch any column matching global PII column names as defense-in-depth
        effective_map = dict(output_pii_map)
        for col_name in rows[0]:
            low = col_name.lower()
            if low not in effective_map and low in self._col_to_pii:
                effective_map[low] = self._col_to_pii[low]

        if not effective_map:
            return PiiMaskResult(rows=rows, masked_columns={})

        masked_rows: list[dict[str, Any]] = []
        applied_masks: dict[str, PiiType] = {}
        for row in rows:
            new_row: dict[str, Any] = {}
            for k, v in row.items():
                ptype = effective_map.get(k.lower())
                if ptype is not None:
                    new_row[k] = _mask_value(v, ptype)
                    applied_masks[k] = ptype
                else:
                    new_row[k] = v
            masked_rows.append(new_row)

        return PiiMaskResult(rows=masked_rows, masked_columns=applied_masks)
