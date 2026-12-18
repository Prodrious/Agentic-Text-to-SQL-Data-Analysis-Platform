"""Redis query cache with automatic fakeredis fallback for zero-setup local runs."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

import fakeredis
import redis


def normalize_question(question: str) -> str:
    """Canonicalize whitespace, casing, and trailing punctuation for higher cache hit rates."""
    cleaned = re.sub(r"\s+", " ", question.strip().lower())
    return cleaned.rstrip("?.!")


class QueryCache:
    """Schema-versioned Redis cache storing SQL, analyst summary, chart spec, and masked rows."""

    def __init__(
        self,
        redis_url: str,
        *,
        schema_version: str = "v1",
        ttl_seconds: int = 3600,
        force_fake: bool = False,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.schema_version = schema_version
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
        self.misses = 0

    def _make_key(self, question: str) -> str:
        norm = normalize_question(question)
        digest = hashlib.sha256(f"{self.schema_version}:{norm}".encode()).hexdigest()[:24]
        return f"agentic_sql:q:{digest}"

    def get(self, question: str) -> dict[str, Any] | None:
        key = self._make_key(question)
        raw = self._client.get(key)
        if raw is None:
            self.misses += 1
            return None
        self.hits += 1
        return json.loads(raw)

    def set(self, question: str, payload: dict[str, Any]) -> None:
        key = self._make_key(question)
        self._client.setex(key, self.ttl_seconds, json.dumps(payload))

    def clear(self) -> None:
        self._client.flushdb()
        self.hits = 0
        self.misses = 0
