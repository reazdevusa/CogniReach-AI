"""Immutable audit trail — who did what, when, from where.

Callers pass the open tenant-scoped session; entries commit with the request's
transaction so an audited action and its log row are atomic.
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


async def record(
    session: AsyncSession,
    tenant_id: str | uuid.UUID,
    user_id: str | uuid.UUID | None,
    action: str,
    *,
    target_type: str | None = None,
    target_id: str | None = None,
    meta: dict | None = None,
    ip: str | None = None,
) -> None:
    session.add(AuditLog(
        tenant_id=tenant_id,
        user_id=uuid.UUID(str(user_id)) if user_id else None,
        action=action, target_type=target_type,
        target_id=str(target_id) if target_id else None,
        meta=meta or {}, ip=ip,
    ))
