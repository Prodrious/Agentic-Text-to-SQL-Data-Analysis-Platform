"""Foreign-key join graph over the 80-table warehouse for multi-hop table linking."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass

from agentic_sql.warehouse.schema_registry import SCHEMA_REGISTRY, TableDef


@dataclass(frozen=True)
class JoinEdge:
    left_table: str
    left_col: str
    right_table: str
    right_col: str

    def as_sql_hint(self) -> str:
        return f"{self.left_table}.{self.left_col} = {self.right_table}.{self.right_col}"


class JoinGraph:
    """Undirected FK graph enabling shortest-path join discovery across 80 tables."""

    def __init__(self, registry: dict[str, TableDef] = SCHEMA_REGISTRY) -> None:
        self.registry = registry
        self.adj: dict[str, list[tuple[str, JoinEdge]]] = defaultdict(list)
        for tbl in registry.values():
            for col_name, target_tbl, target_col in tbl.foreign_keys:
                edge = JoinEdge(tbl.name, col_name, target_tbl, target_col)
                self.adj[tbl.name].append((target_tbl, edge))
                rev = JoinEdge(target_tbl, target_col, tbl.name, col_name)
                self.adj[target_tbl].append((tbl.name, rev))

    def shortest_path(self, start: str, goal: str, max_hops: int = 4) -> list[JoinEdge] | None:
        """Find shortest join path between two tables via BFS."""
        if start == goal:
            return []
        queue: deque[tuple[str, list[JoinEdge]]] = deque([(start, [])])
        visited: set[str] = {start}
        while queue:
            curr, path = queue.popleft()
            if len(path) >= max_hops:
                continue
            for neighbor, edge in self.adj.get(curr, []):
                if neighbor == goal:
                    return path + [edge]
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, path + [edge]))
        return None

    def expand_tables_with_bridges(
        self,
        seed_tables: list[str],
        *,
        max_total_tables: int = 12,
    ) -> tuple[list[str], list[JoinEdge]]:
        """Connect seed tables by adding minimal 1-2 hop bridge tables and returning join hints."""
        selected: list[str] = []
        seen: set[str] = set()
        for t in seed_tables:
            if t in self.registry and t not in seen:
                selected.append(t)
                seen.add(t)

        join_edges: list[JoinEdge] = []
        seen_edges: set[tuple[str, str, str, str]] = set()

        def _add_edge(edge: JoinEdge) -> None:
            key = tuple(sorted([(edge.left_table, edge.left_col), (edge.right_table, edge.right_col)]))
            flat = (key[0][0], key[0][1], key[1][0], key[1][1])
            if flat not in seen_edges:
                seen_edges.add(flat)
                join_edges.append(edge)

        # Direct edges among selected tables
        for tbl in selected:
            for neighbor, edge in self.adj.get(tbl, []):
                if neighbor in seen:
                    _add_edge(edge)

        # Bridge tables if top-3 tables aren't directly connected
        if len(selected) >= 2:
            anchor = selected[0]
            for target in selected[1:5]:
                if len(selected) >= max_total_tables:
                    break
                path = self.shortest_path(anchor, target, max_hops=3)
                if path:
                    for edge in path:
                        _add_edge(edge)
                        for endpoint in (edge.left_table, edge.right_table):
                            if endpoint not in seen and len(selected) < max_total_tables:
                                selected.append(endpoint)
                                seen.add(endpoint)

        return selected[:max_total_tables], join_edges
