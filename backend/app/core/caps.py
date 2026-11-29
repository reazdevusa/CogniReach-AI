"""Daily dispatch caps + humanized scheduling, backed by Redis counters.

Caps are per-tenant AND per-campaign (min of the two wins). Counters live in
Redis with a 48h TTL keyed by UTC day; the DB is the audit trail.
"""
from __future__ import annotations

import random
from datetime import datetime, timezone

import redis.asyncio as aioredis

from app.config import settings
from app.models import Campaign, Channel

_redis: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _redis


def _day_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d")


def _cap_key(tenant_id: str, campaign_id: str, channel: Channel) -> str:
    kind = "li" if channel in (
        Channel.LINKEDIN_CONNECT, Channel.LINKEDIN_MESSAGE, Channel.LINKEDIN_INMAIL
    ) else "email"
    return f"cap:{tenant_id}:{campaign_id}:{kind}:{_day_key()}"


async def remaining_quota(tenant_id: str, campaign: Campaign, channel: Channel) -> int:
    r = get_redis()
    is_linkedin = channel in (
        Channel.LINKEDIN_CONNECT, Channel.LINKEDIN_MESSAGE, Channel.LINKEDIN_INMAIL
    )
    cap = campaign.linkedin_daily_cap if is_linkedin else campaign.email_daily_cap
    cap = min(cap, settings.linkedin_daily_cap if is_linkedin else settings.email_daily_cap)
    used = int(await r.get(_cap_key(tenant_id, str(campaign.id), channel)) or 0)
    return max(0, cap - used)


async def consume_quota(tenant_id: str, campaign: Campaign, channel: Channel) -> bool:
    """Atomically consume one unit of daily quota. False => cap reached."""
    r = get_redis()
    if await remaining_quota(tenant_id, campaign, channel) <= 0:
        return False
    key = _cap_key(tenant_id, str(campaign.id), channel)
    async with r.pipeline(transaction=True) as pipe:
        pipe.incr(key)
        pipe.expire(key, 60 * 60 * 48)
        await pipe.execute()
    return True


def humanized_delay_seconds() -> int:
    """Randomized dispatch delay: uniform [180s, 480s] per spec."""
    return random.randint(settings.dispatch_min_delay_s, settings.dispatch_max_delay_s)


def next_dispatch_time() -> datetime:
    from datetime import timedelta

    return datetime.now(timezone.utc) + timedelta(seconds=humanized_delay_seconds())


def next_business_time(earliest: datetime, *, tz_name: str | None = None,
                       window: dict | None = None) -> datetime:
    """Send-time optimization: shift `earliest` into the recipient's business
    hours (their timezone when known, else the campaign's configured window).

    window (optional): {"timezone": "America/New_York", "start_hour": 9,
                        "end_hour": 17, "weekdays": [0,1,2,3,4]}
    """
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    window = window or {}
    tz = None
    for name in (tz_name, window.get("timezone"), window.get("tz")):
        if name:
            try:
                tz = ZoneInfo(name)
                break
            except Exception:
                continue
    if tz is None:
        tz = timezone.utc

    def _hour(key: str, alt: str, default: int) -> int:
        v = window.get(key, window.get(alt))
        if isinstance(v, str) and ":" in v:
            return int(v.split(":", 1)[0])
        try:
            return int(v)
        except (TypeError, ValueError):
            return default

    start_h = _hour("start_hour", "start", 9)
    end_h = _hour("end_hour", "end", 17)
    weekdays = set(window.get("weekdays", [0, 1, 2, 3, 4]))

    t = earliest.astimezone(tz)
    # roll forward until inside [start_h, end_h) on an allowed weekday
    while t.weekday() not in weekdays or not (start_h <= t.hour < end_h):
        if t.weekday() in weekdays and t.hour < start_h:
            t = t.replace(hour=start_h, minute=0, second=0)
        else:
            t = (t + timedelta(days=1)).replace(hour=start_h, minute=0, second=0)
    # jitter within the window so sends don't land on the hour exactly
    t = t + timedelta(minutes=random.randint(0, 45))
    if t.hour >= end_h:
        t = t.replace(hour=end_h - 1, minute=random.randint(0, 59))
    return t.astimezone(timezone.utc)
