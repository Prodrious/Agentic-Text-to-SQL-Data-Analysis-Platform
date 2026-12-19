"""Hybrid lexical + neural dense-vector Schema RAG over 80 warehouse tables."""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from agentic_sql.config import Settings
from agentic_sql.rag.embeddings import (
    EmbeddingProvider,
    HashEmbeddingProvider,
    build_embedding_provider,
    tokenize,
)
from agentic_sql.rag.join_graph import JoinEdge, JoinGraph
from agentic_sql.semantic.layer import SemanticLayer, SemanticMetric
from agentic_sql.warehouse.schema_registry import SCHEMA_REGISTRY, TableDef


@dataclass
class RetrievedSchemaContext:
    """Output of hybrid Schema RAG + Semantic Layer linking."""

    tables: list[TableDef]
    join_edges: list[JoinEdge]
    matched_metrics: list[SemanticMetric]
    scores: dict[str, float]
    embedding_backend: str = "hash"
    embedding_model: str = "hash:blake2b-256"
    embedding_cache_hit: bool = False

    def to_prompt_context(self) -> str:
        sections: list[str] = []
        if self.matched_metrics:
            sections.append(
                "### Canonical Semantic Metrics\n"
                + "\n".join(m.to_prompt_block() for m in self.matched_metrics)
            )
        sections.append("### Relevant Warehouse Tables\n" + "\n\n".join(t.to_ddl() for t in self.tables))
        if self.join_edges:
            sections.append(
                "### Verified Foreign-Key Join Paths\n"
                + "\n".join(f"- {e.as_sql_hint()}" for e in self.join_edges)
            )
        return "\n\n".join(sections)


class SchemaRetriever:
    """Hybrid BM25 + Neural Cosine + RRF + FK-graph Schema RAG with disk vector cache."""

    def __init__(
        self,
        registry: dict[str, TableDef] = SCHEMA_REGISTRY,
        semantic_layer: SemanticLayer | None = None,
        *,
        embedding_provider: EmbeddingProvider | None = None,
        cache_path: Path | str | None = None,
        schema_version: str = "v1",
    ) -> None:
        self.registry = registry
        self.semantic_layer = semantic_layer or SemanticLayer()
        self.join_graph = JoinGraph(registry)
        self.embedding_provider: EmbeddingProvider = embedding_provider or HashEmbeddingProvider()
        self.cache_path = Path(cache_path) if cache_path else None
        self.schema_version = schema_version

        self._table_names: list[str] = sorted(self.registry.keys())
        self._table_texts: list[str] = []
        self._docs: dict[str, list[str]] = {}
        self._df: Counter[str] = Counter()

        for name in self._table_names:
            tbl = self.registry[name]
            doc_text = self._build_table_document(tbl)
            self._table_texts.append(doc_text)
            tokens = tokenize(doc_text)
            self._docs[name] = tokens
            for tok in set(tokens):
                self._df[tok] += 1

        self._num_docs = len(self._docs)
        self._avg_dl = sum(len(t) for t in self._docs.values()) / max(1, self._num_docs)
        self._schema_digest = self._compute_schema_digest()
        self.embedding_cache_hit = False
        self._vector_matrix: np.ndarray = self._load_or_build_vectors()

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        registry: dict[str, TableDef] = SCHEMA_REGISTRY,
        semantic_layer: SemanticLayer | None = None,
    ) -> SchemaRetriever:
        provider = build_embedding_provider(settings)
        return cls(
            registry=registry,
            semantic_layer=semantic_layer,
            embedding_provider=provider,
            cache_path=settings.embedding_cache_path,
            schema_version=settings.schema_version,
        )

    @staticmethod
    def _build_table_document(tbl: TableDef) -> str:
        col_str = " ".join(f"{c.name} {c.description}" for c in tbl.columns)
        tag_str = " ".join(tbl.tags)
        return f"{tbl.name} {tbl.name} {tbl.domain} {tbl.description} {tag_str} {col_str}"

    def _compute_schema_digest(self) -> str:
        h = hashlib.sha256()
        h.update(self.schema_version.encode())
        for name, text in zip(self._table_names, self._table_texts):
            h.update(f"\n{name}:{text}".encode())
        return h.hexdigest()[:24]

    def _load_or_build_vectors(self, *, force_rebuild: bool = False) -> np.ndarray:
        if not force_rebuild and self.cache_path and self.cache_path.exists():
            try:
                with np.load(self.cache_path, allow_pickle=False) as data:
                    cached_digest = str(data["schema_digest"].item())
                    cached_model = str(data["model_id"].item())
                    cached_tables = data["table_names"].tolist()
                    if (
                        cached_digest == self._schema_digest
                        and cached_model == self.embedding_provider.model_id
                        and cached_tables == self._table_names
                    ):
                        self.embedding_cache_hit = True
                        return np.asarray(data["vectors"], dtype=np.float32)
            except (OSError, KeyError, ValueError):
                pass

        self.embedding_cache_hit = False
        mat = self.embedding_provider.embed_documents(self._table_texts)
        if self.cache_path is not None:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(
                self.cache_path,
                schema_digest=np.array(self._schema_digest),
                model_id=np.array(self.embedding_provider.model_id),
                backend_name=np.array(self.embedding_provider.backend_name),
                table_names=np.array(self._table_names),
                vectors=mat,
            )
        return mat

    def rebuild_index(self) -> tuple[int, int]:
        """Force-rebuild and persist table embeddings to disk, returning (rows, dims)."""
        self._vector_matrix = self._load_or_build_vectors(force_rebuild=True)
        return int(self._vector_matrix.shape[0]), int(self._vector_matrix.shape[1])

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

        q_tokens = tokenize(augmented_query)
        q_vec = self.embedding_provider.embed_query(augmented_query)

        # If provider fell back to hash after loading cached neural vectors (or dims changed), align table matrix
        if self._vector_matrix.shape[1] != q_vec.shape[0]:
            self._vector_matrix = self._load_or_build_vectors(force_rebuild=True)

        bm25 = self._bm25_scores(q_tokens)
        sims = self._vector_matrix @ q_vec
        vec_scores = {
            name: float(sims[idx])
            for idx, name in enumerate(self._table_names)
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
            embedding_backend=self.embedding_provider.backend_name,
            embedding_model=self.embedding_provider.model_id,
            embedding_cache_hit=self.embedding_cache_hit,
        )
