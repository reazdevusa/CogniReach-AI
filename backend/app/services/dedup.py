"""Lead deduplication with a rolling 90-day window (dedup_registry table)."""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import DeduplicationRegistry


def identity_key(email: str | None, linkedin_url: str | None) -> str:
    email_norm = (email or "").strip().lower()
    li_norm = (linkedin_url or "").strip().lower().rstrip("/")
    basis = email_norm or li_norm
    return hashlib.sha256(basis.encode()).hexdigest()


async def seen_recently(session: AsyncSession, tenant_id: str, key: str) -> bool:
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.dedup_window_days)
    res = await session.execute(
        select(DeduplicationRegistry.id).where(
            DeduplicationRegistry.tenant_id == tenant_id,
            DeduplicationRegistry.identity_key == key,
            DeduplicationRegistry.last_seen_at >= cutoff,
        )
    )
    return res.scalar_one_or_none() is not None


async def register(session: AsyncSession, tenant_id: str, key: str) -> None:
    res = await session.execute(
        select(DeduplicationRegistry).where(
            DeduplicationRegistry.tenant_id == tenant_id,
            DeduplicationRegistry.identity_key == key,
        )
    )
    row = res.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if row:
        await session.execute(
            update(DeduplicationRegistry)
            .where(DeduplicationRegistry.id == row.id)
            .values(last_seen_at=now)
        )
    else:
        session.add(DeduplicationRegistry(
            tenant_id=tenant_id, identity_key=key, first_seen_at=now, last_seen_at=now,
        ))
