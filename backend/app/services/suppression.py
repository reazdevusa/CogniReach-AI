"""Suppression list — never-contact registry for bounces, complaints,
unsubscribes and manual blocks. Checked at ingest AND at dispatch."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SuppressionEntry


def _domain_of(email: str) -> str:
    return email.split("@", 1)[1].lower() if "@" in email else ""


async def is_suppressed(session: AsyncSession, tenant_id: str | uuid.UUID, email: str | None) -> bool:
    """True when the exact email OR its whole domain is suppressed."""
    if not email:
        return False
    email = email.strip().lower()
    res = await session.execute(
        select(SuppressionEntry.id).where(
            SuppressionEntry.tenant_id == tenant_id,
            SuppressionEntry.value.in_([email, _domain_of(email)]),
        )
    )
    return res.scalar_one_or_none() is not None


async def add_suppression(
    session: AsyncSession,
    tenant_id: str | uuid.UUID,
    value: str,
    *,
    reason: str,
    source: str | None = None,
) -> SuppressionEntry | None:
    value = value.strip().lower()
    if not value:
        return None
    kind = "domain" if "@" not in value else "email"
    existing = (await session.execute(
        select(SuppressionEntry).where(
            SuppressionEntry.tenant_id == tenant_id, SuppressionEntry.value == value
        )
    )).scalar_one_or_none()
    if existing:
        return existing
    entry = SuppressionEntry(
        tenant_id=tenant_id, value=value, kind=kind, reason=reason,
        source=source, created_at=datetime.now(timezone.utc),
    )
    session.add(entry)
    return entry
