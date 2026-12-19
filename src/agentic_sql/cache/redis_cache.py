"""Two-tier Exact + Semantic Redis query cache with automatic fakeredis fallback."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import fakeredis
import numpy as np
import redis

if TYPE_CHECKING:
    from agentic_sql.rag.embeddings import EmbeddingProvider


def normalize_question(question: str) -> str:
    """Canonicalize whitespace, casing, and trailing punctuation for higher cache hit rates."""
    cleaned = re.sub(r"\s+", " ", question.strip().lower())
    return cleaned.rstrip("?.!")


@dataclass(frozen=True)
class CacheLookupResult:
    """Outcome of a two-tier exact + semantic cache lookup."""

    payload: dict[str, Any] | None
    cache_type: Literal["none", "exact", "semantic"] = "none"
    similarity: float | None = None
    matched_question: str | None = None


class QueryCache:
    """Schema-versioned Redis cache supporting exact and vector-semantic lookups."""

    def __init__(
        self,
        redis_url: str,
        *,
        schema_version: str = "v1",
        ttl_seconds: int = 3600,
        force_fake: bool = False,
        embedding_provider: EmbeddingProvider | None = None,
        semantic_enabled: bool = True,
        semantic_threshold: float = 0.90,
        max_semantic_entries: int = 500,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.schema_version = schema_version
        self.embedding_provider = embedding_provider
        self.semantic_enabled = semantic_enabled
        self.semantic_threshold = semantic_threshold
        self.max_semantic_entries = max_semantic_entries
        self.backend_name = "fakeredis"

        if not force_fake and redis_url:
            try:
                client = redis.Redis.from_url(
                    redis_url,
                    decode_responses=True,
                    socket_connect_timeout=0.35,
                    socket_timeout=0.5,
                )
                client.ping()
                self._client = client
                self.backend_name = "redis"
            except (redis.RedisError, OSError):
                self._client = fakeredis.FakeRedis(decode_responses=True)
                self.backend_name = "fakeredis"
        else:
            self._client = fakeredis.FakeRedis(decode_responses=True)

        self.hits = 0
        self.exact_hits = 0
        self.semantic_hits = 0
        self.misses = 0

    def _make_key(self, question: str) -> str:
        norm = normalize_question(question)
        digest = hashlib.sha256(f"{self.schema_version}:{norm}".encode()).hexdigest()[:24]
        return f"agentic_sql:q:{digest}"

    def _sem_index_key(self) -> str:
        model_id = self.embedding_provider.model_id if self.embedding_provider else "none"
        return f"agentic_sql:sem:{self.schema_version}:{model_id}"

    def _load_semantic_index(self) -> list[dict[str, Any]]:
        raw = self._client.get(self._sem_index_key())
        if not raw:
            return []
        try:
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except json.JSONDecodeError:
            return []

    def _save_semantic_index(self, entries: list[dict[str, Any]]) -> None:
        trimmed = entries[-self.max_semantic_entries :]
        self._client.setex(self._sem_index_key(), self.ttl_seconds, json.dumps(trimmed))

    def lookup(self, question: str) -> CacheLookupResult:
        """Check Tier-1 exact normalized key, then Tier-2 semantic cosine similarity."""
        key = self._make_key(question)
        raw = self._client.get(key)
        if raw is not None:
            self.hits += 1
            self.exact_hits += 1
            return CacheLookupResult(
                payload=json.loads(raw),
                cache_type="exact",
                similarity=1.0,
                matched_question=normalize_question(question),
            )

        if self.semantic_enabled and self.embedding_provider is not None:
            entries = self._load_semantic_index()
            if entries:
                norm = normalize_question(question)
                q_vec = self.embedding_provider.embed_query(norm)
                valid_entries = [e for e in entries if len(e.get("vec", [])) == q_vec.shape[0]]
                if valid_entries:
                    mat = np.asarray([e["vec"] for e in valid_entries], dtype=np.float32)
                    sims = mat @ q_vec
                    order = np.argsort(sims)[::-1]
                    stale_keys: set[str] = set()
                    for idx in order:
                        sim = float(sims[idx])
                        if sim < self.semantic_threshold:
                            break
                        candidate = valid_entries[int(idx)]
                        target_raw = self._client.get(candidate["key"])
                        if target_raw is not None:
                            self.hits += 1
                            self.semantic_hits += 1
                            return CacheLookupResult(
                                payload=json.loads(target_raw),
                                cache_type="semantic",
                                similarity=round(sim, 4),
                                matched_question=candidate.get("norm"),
                            )
                        stale_keys.add(candidate["key"])

                    if stale_keys:
                        cleaned = [e for e in entries if e.get("key") not in stale_keys]
                        self._save_semantic_index(cleaned)

        self.misses += 1
        return CacheLookupResult(payload=None, cache_type="none")

    def get(self, question: str) -> dict[str, Any] | None:
        return self.lookup(question).payload

    def set(self, question: str, payload: dict[str, Any]) -> None:
        key = self._make_key(question)
        self._client.setex(key, self.ttl_seconds, json.dumps(payload))

        if self.semantic_enabled and self.embedding_provider is not None:
            norm = normalize_question(question)
            q_vec = self.embedding_provider.embed_query(norm)
            entries = [e for e in self._load_semantic_index() if e.get("key") != key]
            entries.append({
                "key": key,
                "norm": norm,
                "vec": [round(float(x), 6) for x in q_vec.tolist()],
            })
            self._save_semantic_index(entries)

    def clear(self) -> None:
        self._client.flushdb()
        self.hits = 0
        self.exact_hits = 0
        self.semantic_hits = 0
        self.misses = 0
