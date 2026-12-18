"""Redis-backed query & result caching with automatic fakeredis fallback."""

from agentic_sql.cache.redis_cache import QueryCache

__all__ = ["QueryCache"]
