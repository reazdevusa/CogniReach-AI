"""Mailbox rotation — spread sends across the tenant's mailboxes so no single
sender exceeds its daily cap (the deliverability pattern Instantly made famous).

Selection: active mailboxes with remaining daily quota → fewest sends today
(least-loaded round-robin). `record_send` must be called after a successful
dispatch so counters stay truthful.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import vault
from app.models import CredentialsVault, Mailbox

log = structlog.get_logger(__name__)


async def pick_mailbox(session: AsyncSession, tenant_id: str | uuid.UUID) -> Mailbox | None:
    """Least-loaded active mailbox with remaining quota, or None."""
    today = date.today().isoformat()
    res = await session.execute(
        select(Mailbox).where(Mailbox.tenant_id == tenant_id, Mailbox.is_active.is_(True))
    )
    boxes = res.scalars().all()
    for mb in boxes:
        if mb.sends_reset_date != today:  # stale counter → reset
            mb.sends_today = 0
            mb.sends_reset_date = today
    available = [m for m in boxes if m.sends_today < m.daily_cap]
    if not available:
        return None
    return min(available, key=lambda m: m.sends_today)


async def record_send(session: AsyncSession, mailbox: Mailbox) -> None:
    today = date.today().isoformat()
    if mailbox.sends_reset_date != today:
        mailbox.sends_today = 0
        mailbox.sends_reset_date = today
    mailbox.sends_today += 1


async def mailbox_password(session: AsyncSession, mailbox: Mailbox) -> str | None:
    if not mailbox.credential_id:
        return None
    res = await session.execute(
        select(CredentialsVault).where(CredentialsVault.id == mailbox.credential_id)
    )
    cred = res.scalar_one_or_none()
    if cred is None:
        return None
    try:
        return vault.decrypt(str(mailbox.tenant_id), cred.ciphertext)
    except Exception as exc:
        log.warning("mailbox_decrypt_failed", mailbox=str(mailbox.id), error=str(exc))
        return None
