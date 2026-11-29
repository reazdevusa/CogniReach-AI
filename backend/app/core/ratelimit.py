"""Redis-backed fixed-window rate limiting for sensitive endpoints.

Fail-open in development (Redis may be absent), fail-closed in production —
an unreachable limiter must not silently allow credential stuffing.
"""
from __future__ import annotations

import redis.asyncio as aioredis
import structlog
from fastapi import HTTPException, Request

from app.config import settings

log = structlog.get_logger(__name__)

_redis: aioredis.Redis | None = None


def _client() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _redis


async def hit(bucket: str, limit: int, window_s: int) -> bool:
    """True if the request is within quota."""
    try:
        key = f"rl:{bucket}"
        n = await _client().incr(key)
        if n == 1:
            await _client().expire(key, window_s)
        return n <= limit
    except Exception as exc:  # Redis unreachable
        if settings.app_env == "production":
            log.error("rate_limiter_down", error=str(exc))
            raise HTTPException(503, "Service temporarily unavailable")
        log.warning("rate_limiter_disabled", error=str(exc))
        return True


def rate_limit(bucket: str, limit: int, window_s: int):
    """FastAPI dependency — per-IP + bucket fixed window."""
    async def dep(request: Request) -> None:
        ip = request.client.host if request.client else "unknown"
        allowed = await hit(f"{bucket}:{ip}", limit, window_s)
        if not allowed:
            raise HTTPException(429, "Too many attempts — try again later")
    return dep
