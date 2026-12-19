"""Embedding providers for Schema RAG: FastEmbed (ONNX), LiteLLM, and hash fallback."""

from __future__ import annotations

import hashlib
import re
from typing import Protocol

import numpy as np

from agentic_sql.config import Settings

_HASH_DIM = 256


def tokenize(text: str) -> list[str]:
    """Tokenize text and split snake_case identifiers into sub-tokens."""
    raw = re.findall(r"[a-z0-9_]+", text.lower())
    tokens: list[str] = []
    for tok in raw:
        tokens.append(tok)
        if "_" in tok:
            tokens.extend(part for part in tok.split("_") if len(part) > 1)
    return tokens


def _l2_normalize_matrix(mat: np.ndarray) -> np.ndarray:
    mat = np.asarray(mat, dtype=np.float32)
    if mat.ndim == 1:
        norm = float(np.linalg.norm(mat))
        return mat / norm if norm > 0.0 else mat
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    safe_norms = np.where(norms > 0.0, norms, 1.0)
    return (mat / safe_norms).astype(np.float32)


class EmbeddingProvider(Protocol):
    """Protocol implemented by all Schema RAG embedding backends."""

    backend_name: str
    model_id: str

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        """Embed a batch of documents into an L2-normalized float32 matrix (N, D)."""
        ...

    def embed_query(self, text: str) -> np.ndarray:
        """Embed a single query string into an L2-normalized float32 vector (D,)."""
        ...


class HashEmbeddingProvider:
    """Deterministic zero-dependency feature-hashing embedder (blake2b word + 3-gram)."""

    backend_name = "hash"

    def __init__(self, dim: int = _HASH_DIM) -> None:
        self.dim = dim
        self.model_id = f"hash:blake2b-{dim}"

    def _embed_one(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        for tok in tokenize(text):
            h = hashlib.blake2b(tok.encode(), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % self.dim
            sign = 1.0 if (h[4] & 1) == 0 else -1.0
            vec[idx] += sign * 1.5
            if len(tok) >= 3:
                for i in range(len(tok) - 2):
                    gram = tok[i : i + 3]
                    hg = hashlib.blake2b(gram.encode(), digest_size=8).digest()
                    gidx = int.from_bytes(hg[:4], "little") % self.dim
                    gsign = 1.0 if (hg[4] & 1) == 0 else -1.0
                    vec[gidx] += gsign * 0.4
        return _l2_normalize_matrix(vec)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._embed_one(t) for t in texts]).astype(np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed_one(text)


class FastEmbedProvider:
    """Local ONNX neural embeddings via fastembed (no PyTorch or external API required)."""

    backend_name = "fastembed"

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        self.model_name = model_name
        self.model_id = f"fastembed:{model_name}"
        self._model = None

    def _get_model(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name)
        return self._model

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        model = self._get_model()
        vecs = list(model.embed(texts))
        return _l2_normalize_matrix(np.vstack(vecs))

    def embed_query(self, text: str) -> np.ndarray:
        model = self._get_model()
        if hasattr(model, "query_embed"):
            vecs = list(model.query_embed(text))
        else:
            vecs = list(model.embed([text]))
        return _l2_normalize_matrix(np.asarray(vecs[0], dtype=np.float32))


class LiteLLMEmbeddingProvider:
    """API-backed neural embeddings via LiteLLM (OpenAI, Gemini, Cohere, etc.)."""

    backend_name = "litellm"

    def __init__(self, model_name: str, api_key: str | None = None) -> None:
        self.model_name = model_name
        self.model_id = f"litellm:{model_name}"
        self.api_key = api_key

    def _call(self, inputs: list[str]) -> np.ndarray:
        import litellm

        kwargs: dict[str, object] = {"model": self.model_name, "input": inputs}
        if self.api_key:
            kwargs["api_key"] = self.api_key
        resp = litellm.embedding(**kwargs)
        vectors = [item["embedding"] for item in resp.data]
        return _l2_normalize_matrix(np.asarray(vectors, dtype=np.float32))

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return self._call(texts)

    def embed_query(self, text: str) -> np.ndarray:
        return self._call([text])[0]


class ResilientEmbeddingProvider:
    """Wraps a primary neural provider with automatic fallback to HashEmbeddingProvider."""

    def __init__(
        self,
        primary: EmbeddingProvider,
        fallback: HashEmbeddingProvider | None = None,
    ) -> None:
        self._primary = primary
        self._fallback = fallback or HashEmbeddingProvider()
        self._using_fallback = False

    @property
    def backend_name(self) -> str:
        return self._fallback.backend_name if self._using_fallback else self._primary.backend_name

    @property
    def model_id(self) -> str:
        return self._fallback.model_id if self._using_fallback else self._primary.model_id

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if self._using_fallback:
            return self._fallback.embed_documents(texts)
        try:
            return self._primary.embed_documents(texts)
        except (ImportError, OSError, RuntimeError, ValueError, ConnectionError):
            self._using_fallback = True
            return self._fallback.embed_documents(texts)

    def embed_query(self, text: str) -> np.ndarray:
        if self._using_fallback:
            return self._fallback.embed_query(text)
        try:
            return self._primary.embed_query(text)
        except (ImportError, OSError, RuntimeError, ValueError, ConnectionError):
            self._using_fallback = True
            return self._fallback.embed_query(text)


_API_EMBEDDING_PREFIXES = ("text-embedding-", "openai/", "gemini/", "cohere/", "voyage/", "azure/")


def _resolve_api_key_for_embedding(model_name: str, settings: Settings) -> str | None:
    low = model_name.lower()
    if low.startswith("gemini/"):
        return settings.gemini_api_key
    if low.startswith(("text-embedding-", "openai/")):
        return settings.openai_api_key
    return settings.openai_api_key or settings.gemini_api_key


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Construct configured embedding provider from Settings with resilient fallback."""
    mode = settings.embedding_provider.lower().strip()
    model_name = settings.embedding_model or "BAAI/bge-small-en-v1.5"

    if mode == "hash":
        return HashEmbeddingProvider()

    if mode == "litellm" or (mode == "auto" and model_name.lower().startswith(_API_EMBEDDING_PREFIXES)):
        api_key = _resolve_api_key_for_embedding(model_name, settings)
        return ResilientEmbeddingProvider(LiteLLMEmbeddingProvider(model_name, api_key=api_key))

    return ResilientEmbeddingProvider(FastEmbedProvider(model_name))
