"""Sign-in attempts per address a minute and per username an hour, counted in Redis. If Redis is down, sign-in still
works (a counter that cannot be kept is not a reason to lock everyone out)."""
from __future__ import annotations

import logging

import redis.asyncio as redis

from app.core.config import settings

_client: redis.Redis | None = None
log = logging.getLogger("app")


def client() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(settings.redis_url, socket_timeout=2, socket_connect_timeout=2)
    return _client


async def hit(key: str, limit: int, seconds: int) -> bool:
    """Count one attempt; True while still under the limit."""
    try:
        r = client()
        n = await r.incr(key)
        if n == 1:
            await r.expire(key, seconds)
        return n <= limit
    except Exception:  # noqa: BLE001
        log.warning("rate limit not counted: Redis is not reachable")
        return True


async def clear(key: str) -> None:
    try:
        await client().delete(key)
    except Exception:  # noqa: BLE001
        pass
