"""Hybrid lexical + dense-vector Schema RAG over 80 warehouse tables."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np

from agentic_sql.rag.join_graph import JoinEdge, JoinGraph
from agentic_sql.semantic.layer import SemanticLayer, SemanticMetric
from agentic_sql.warehouse.schema_registry import SCHEMA_REGISTRY, TableDef

_VECTOR_DIM = 256


def _tokenize(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9_]+", text.lower())
    tokens: list[str] = []
    for tok in raw:
        tokens.append(tok)
        if "_" in tok:
            tokens.extend(part for part in tok.split("_") if len(part) > 1)
    return tokens


def _hash_embed(text: str, dim: int = _VECTOR_DIM) -> np.ndarray:
    """Deterministic local dense embedding via signed word + char-3gram hashing."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens = _tokenize(text)
    for tok in tokens:
        h = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(h[:4], "little") % dim
        sign = 1.0 if (h[4] & 1) == 0 else -1.0
        vec[idx] += sign * 1.5
        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                gram = tok[i : i + 3]
                hg = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
                gidx = int.from_bytes(hg[:4], "little") % dim
                gsign = 1.0 if (hg[4] & 1) == 0 else -1.0
                vec[gidx] += gsign * 0.4
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


@dataclass
class RetrievedSchemaContext:
    """Output of hybrid Schema RAG + Semantic Layer linking."""

    tables: list[TableDef]
    join_edges: list[JoinEdge]
    matched_metrics: list[SemanticMetric]
    scores: dict[str, float]

    def to_prompt_context(self) -> str:
        sections: list[str] = []
        if self.matched_metrics:
            sections.append("### Canonical Semantic Metrics\n" + "\n".join(m.to_prompt_block() for m in self.matched_metrics))
        sections.append("### Relevant Warehouse Tables\n" + "\n\n".join(t.to_ddl() for t in self.tables))
        if self.join_edges:
            sections.append("### Verified Foreign-Key Join Paths\n" + "\n".join(f"- {e.as_sql_hint()}" for e in self.join_edges))
        return "\n\n".join(sections)


class SchemaRetriever:
    """Hybrid BM25 + Vector Cosine + RRF + FK-graph Schema RAG."""

    def __init__(
        self,
        registry: dict[str, TableDef] = SCHEMA_REGISTRY,
        semantic_layer: SemanticLayer | None = None,
    ) -> None:
        self.registry = registry
        self.semantic_layer = semantic_layer or SemanticLayer()
        self.join_graph = JoinGraph(registry)

        self._docs: dict[str, list[str]] = {}
        self._vectors: dict[str, np.ndarray] = {}
        self._df: Counter[str] = Counter()

        for name, tbl in self.registry.items():
            doc_text = self._build_table_document(tbl)
            tokens = _tokenize(doc_text)
            self._docs[name] = tokens
            self._vectors[name] = _hash_embed(doc_text)
            for tok in set(tokens):
                self._df[tok] += 1

        self._num_docs = len(self._docs)
        self._avg_dl = sum(len(t) for t in self._docs.values()) / max(1, self._num_docs)

    @staticmethod
    def _build_table_document(tbl: TableDef) -> str:
        col_str = " ".join(f"{c.name} {c.description}" for c in tbl.columns)
        tag_str = " ".join(tbl.tags)
        return f"{tbl.name} {tbl.name} {tbl.domain} {tbl.description} {tag_str} {col_str}"

    def _bm25_scores(self, query_tokens: list[str]) -> dict[str, float]:
        k1 = 1.5
        b = 0.75
        scores: dict[str, float] = {}
        for name, doc_tokens in self._docs.items():
            tf = Counter(doc_tokens)
            dl = len(doc_tokens)
            score = 0.0
            for qt in query_tokens:
                if qt not in tf:
                    continue
                df = self._df[qt]
                idf = math.log((self._num_docs - df + 0.5) / (df + 0.5) + 1.0)
                freq = tf[qt]
                denom = freq + k1 * (1 - b + b * (dl / self._avg_dl))
                score += idf * (freq * (k1 + 1)) / denom
            scores[name] = score
        return scores

    def retrieve(self, query: str, *, top_k: int = 8) -> RetrievedSchemaContext:
        matched_metrics = self.semantic_layer.match_metrics(query, top_k=3)
        augmented_query = query
        metric_boost_tables: set[str] = set()
        for m in matched_metrics:
            augmented_query += " " + " ".join(m.tables) + " " + m.description
            metric_boost_tables.update(m.tables)

        q_tokens = _tokenize(augmented_query)
        q_vec = _hash_embed(augmented_query)

        bm25 = self._bm25_scores(q_tokens)
        vec_scores = {
            name: float(np.dot(q_vec, vec))
            for name, vec in self._vectors.items()
        }

        bm25_ranked = [name for name, _ in sorted(bm25.items(), key=lambda x: x[1], reverse=True)]
        vec_ranked = [name for name, _ in sorted(vec_scores.items(), key=lambda x: x[1], reverse=True)]

        rrf_k = 20.0
        combined: dict[str, float] = {}
        for rank, name in enumerate(bm25_ranked):
            combined[name] = combined.get(name, 0.0) + 1.0 / (rrf_k + rank + 1)
        for rank, name in enumerate(vec_ranked):
            combined[name] = combined.get(name, 0.0) + 0.85 / (rrf_k + rank + 1)
        for name in metric_boost_tables:
            if name in combined:
                combined[name] += 0.04

        ranked = sorted(combined.items(), key=lambda x: x[1], reverse=True)
        seed_names = [name for name, _ in ranked[:top_k]]

        expanded_names, join_edges = self.join_graph.expand_tables_with_bridges(
            seed_names,
            max_total_tables=min(top_k + 4, 12),
        )
        tables = [self.registry[n] for n in expanded_names]
        return RetrievedSchemaContext(
            tables=tables,
            join_edges=join_edges,
            matched_metrics=matched_metrics,
            scores={n: round(combined[n], 4) for n in expanded_names},
        )
