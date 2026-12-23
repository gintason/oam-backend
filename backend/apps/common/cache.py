"""
Redis cache that can't take the site down.

Why: under ASGI (uvicorn workers) Django builds new cache instances per
request context, and the stock RedisCacheClient gives each instance its own
connection pool. Every endpoint now reads the cache (rate limits, PIN lockout),
so connections piled up until Redis answered "max number of clients reached"
and every login failed.

  * One shared, capped connection pool per process (BlockingConnectionPool:
    waits briefly for a free connection instead of opening more).
  * Fail-open: if Redis is unreachable or full, fall back to this process's
    memory, so rate limits keep working approximately and requests never 500.
"""
from __future__ import annotations

import logging
import threading
import time

from django.core.cache.backends.locmem import LocMemCache
from django.core.cache.backends.redis import RedisCache, RedisCacheClient

logger = logging.getLogger(__name__)

_POOLS: dict = {}
_POOLS_LOCK = threading.Lock()
_FALLBACK = LocMemCache("oam-fallback", {})
_last_warning = [0.0]


class SharedPoolRedisClient(RedisCacheClient):
    """Every cache instance in the process shares one pool per server URL."""

    def _get_connection_pool(self, write):
        index = self._get_connection_pool_index(write)
        url = self._servers[index]
        pool = _POOLS.get(url)
        if pool is None:
            with _POOLS_LOCK:
                pool = _POOLS.get(url)
                if pool is None:
                    pool = self._pool_class.from_url(url, **self._pool_options)
                    _POOLS[url] = pool
        return pool


def _warn(exc):
    now = time.monotonic()
    if now - _last_warning[0] > 60:              # at most once a minute
        _last_warning[0] = now
        logger.error("Redis cache unavailable, using in-memory fallback: %s", exc)


class ResilientRedisCache(RedisCache):
    def __init__(self, server, params):
        super().__init__(server, params)
        self._class = SharedPoolRedisClient


def _redis_errors():
    import redis
    return (redis.exceptions.RedisError, OSError)


def _fail_open(name):
    base = getattr(RedisCache, name)

    def method(self, *args, **kwargs):
        try:
            return base(self, *args, **kwargs)
        except _redis_errors() as exc:          # Redis down/full must not break requests
            _warn(exc)
            return getattr(_FALLBACK, name)(*args, **kwargs)

    method.__name__ = name
    return method


for _name in ("add", "get", "set", "touch", "delete", "get_many", "has_key",
              "incr", "set_many", "delete_many", "clear"):
    setattr(ResilientRedisCache, _name, _fail_open(_name))
del _name
