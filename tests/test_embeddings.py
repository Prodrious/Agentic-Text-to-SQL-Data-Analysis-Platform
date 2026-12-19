"""Tests for Schema RAG neural embedding providers, resilient fallback, and disk vector cache."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import litellm
import numpy as np

from agentic_sql.config import Settings
from agentic_sql.rag.embeddings import (
    FastEmbedProvider,
    HashEmbeddingProvider,
    LiteLLMEmbeddingProvider,
    ResilientEmbeddingProvider,
    build_embedding_provider,
)
from agentic_sql.rag.schema_retriever import SchemaRetriever


class _CountingFakeProvider:
    backend_name = "fake_neural"

    def __init__(self, dim: int = 16, model_id: str = "fake:neural-v1") -> None:
        self.dim = dim
        self.model_id = model_id
        self.doc_calls = 0
        self.query_calls = 0

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        self.doc_calls += 1
        mat = np.ones((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            mat[i, i % self.dim] += float(len(text) % 7 + 1)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        return (mat / norms).astype(np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        self.query_calls += 1
        vec = np.ones(self.dim, dtype=np.float32)
        vec[len(text) % self.dim] += 2.0
        return (vec / np.linalg.norm(vec)).astype(np.float32)


class _BrokenProvider:
    backend_name = "broken"
    model_id = "broken:v1"

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        raise OSError("Model weights unavailable offline")

    def embed_query(self, text: str) -> np.ndarray:
        raise OSError("Model weights unavailable offline")


def test_disk_vector_cache_hit_and_invalidation(tmp_path: Path) -> None:
    cache_file = tmp_path / "schema_embeddings.npz"

    p1 = _CountingFakeProvider(dim=16, model_id="fake:neural-v1")
    r1 = SchemaRetriever(embedding_provider=p1, cache_path=cache_file, schema_version="v1")
    assert r1.embedding_cache_hit is False
    assert p1.doc_calls == 1
    assert cache_file.exists()

    # Second load with matching schema_version + model_id hits disk cache (0 embed_documents calls)
    p2 = _CountingFakeProvider(dim=16, model_id="fake:neural-v1")
    r2 = SchemaRetriever(embedding_provider=p2, cache_path=cache_file, schema_version="v1")
    assert r2.embedding_cache_hit is True
    assert p2.doc_calls == 0

    ctx = r2.retrieve("Show monthly recurring revenue by plan")
    assert ctx.embedding_backend == "fake_neural"
    assert ctx.embedding_cache_hit is True
    assert "subscriptions" in {t.name for t in ctx.tables}

    # Changing model_id invalidates disk cache
    p3 = _CountingFakeProvider(dim=32, model_id="fake:neural-v2")
    r3 = SchemaRetriever(embedding_provider=p3, cache_path=cache_file, schema_version="v1")
    assert r3.embedding_cache_hit is False
    assert p3.doc_calls == 1


def test_resilient_provider_falls_back_to_hash_and_aligns_dims(tmp_path: Path) -> None:
    cache_file = tmp_path / "schema_embeddings.npz"
    # Seed cache with 16-dim fake neural vectors
    _ = SchemaRetriever(
        embedding_provider=_CountingFakeProvider(dim=16, model_id="broken:v1"),
        cache_path=cache_file,
        schema_version="v1",
    )

    # Now instantiate with a broken primary provider -> query fails, falls back to 256-dim hash & re-aligns matrix
    resilient = ResilientEmbeddingProvider(_BrokenProvider(), HashEmbeddingProvider())
    retriever = SchemaRetriever(embedding_provider=resilient, cache_path=cache_file, schema_version="v1")
    ctx = retriever.retrieve("Employee headcount by department")
    assert ctx.embedding_backend == "hash"
    assert "employees" in {t.name for t in ctx.tables}


def test_litellm_embedding_provider(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def _fake_embedding(**kwargs):
        captured.update(kwargs)
        inputs = kwargs["input"]
        return SimpleNamespace(
            data=[{"embedding": [float(i + 1), 2.0, 3.0, 4.0]} for i, _ in enumerate(inputs)]
        )

    monkeypatch.setattr(litellm, "embedding", _fake_embedding)

    cfg = Settings(
        _env_file=None,
        embedding_provider="auto",
        embedding_model="text-embedding-3-small",
        openai_api_key="sk-embed-test",
    )
    provider = build_embedding_provider(cfg)
    assert isinstance(provider, ResilientEmbeddingProvider)
    mat = provider.embed_documents(["orders table", "users table"])
    assert mat.shape == (2, 4)
    assert np.allclose(np.linalg.norm(mat, axis=1), 1.0, atol=1e-5)
    assert captured["model"] == "text-embedding-3-small"
    assert captured["api_key"] == "sk-embed-test"


def test_fastembed_provider_selection_default() -> None:
    cfg = Settings(_env_file=None, llm_provider="groq", groq_api_key="gsk_test")
    provider = build_embedding_provider(cfg)
    assert isinstance(provider, ResilientEmbeddingProvider)
    assert isinstance(provider._primary, FastEmbedProvider)
    assert provider.model_id == "fastembed:BAAI/bge-small-en-v1.5"
    assert isinstance(LiteLLMEmbeddingProvider("text-embedding-3-small"), LiteLLMEmbeddingProvider)
