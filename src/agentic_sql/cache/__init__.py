"""Redis-backed exact & semantic query caching with automatic fakeredis fallback."""

from agentic_sql.cache.redis_cache import CacheLookupResult, QueryCache

__all__ = ["CacheLookupResult", "QueryCache"]
