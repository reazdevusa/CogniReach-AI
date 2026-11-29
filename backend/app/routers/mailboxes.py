"""Sending mailboxes — multi-mailbox rotation pool (deliverability).

SMTP passwords are vaulted (kind=smtp, label=mailbox:<email>) and never
returned after creation.
"""
from __future__ import annotations

import smtplib
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import vault
from app.deps import AuthContext, get_auth, get_tenant_db, require_role
from app.models import CredentialKind, CredentialsVault, Mailbox
from app.schemas import MailboxCreate, MailboxOut, MailboxUpdate
from app.services import audit

router = APIRouter(prefix="/settings/mailboxes", tags=["mailboxes"])

_admin = require_role("admin")


@router.get("", response_model=list[MailboxOut])
async def list_mailboxes(auth: AuthContext = Depends(get_auth),
                         db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(Mailbox).where(Mailbox.tenant_id == auth.tenant_id).order_by(Mailbox.created_at)
    )
    return [MailboxOut.model_validate(m) for m in res.scalars()]


@router.post("", response_model=MailboxOut, status_code=201)
async def create_mailbox(body: MailboxCreate, auth: AuthContext = Depends(_admin),
                         db: AsyncSession = Depends(get_tenant_db)):
    exists = (await db.execute(
        select(Mailbox).where(
            Mailbox.tenant_id == auth.tenant_id,
            Mailbox.email_address == body.email_address.lower(),
        )
    )).scalar_one_or_none()
    if exists:
        raise HTTPException(409, "Mailbox already connected")

    cred_id = None
    if body.smtp_password:
        cred = CredentialsVault(
            tenant_id=auth.tenant_id, kind=CredentialKind.SMTP,
            label=f"mailbox:{body.email_address.lower()}",
            ciphertext=vault.encrypt(str(auth.tenant_id), body.smtp_password),
        )
        db.add(cred)
        await db.flush()
        cred_id = cred.id

    mb = Mailbox(
        tenant_id=auth.tenant_id, label=body.label,
        email_address=body.email_address.lower(), from_name=body.from_name,
        provider=body.provider, smtp_host=body.smtp_host, smtp_port=body.smtp_port,
        smtp_user=body.smtp_user, credential_id=cred_id, daily_cap=body.daily_cap,
    )
    db.add(mb)
    await audit.record(db, auth.tenant_id, auth.user_id, "mailbox.create",
                       target_type="mailbox", target_id=body.email_address)
    await db.commit()
    return MailboxOut.model_validate(mb)


@router.patch("/{mailbox_id}", response_model=MailboxOut)
async def update_mailbox(mailbox_id: uuid.UUID, body: MailboxUpdate,
                         auth: AuthContext = Depends(_admin),
                         db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(Mailbox).where(Mailbox.id == mailbox_id, Mailbox.tenant_id == auth.tenant_id)
    )
    mb = res.scalar_one_or_none()
    if mb is None:
        raise HTTPException(404, "Mailbox not found")
    if body.label is not None:
        mb.label = body.label
    if body.daily_cap is not None:
        mb.daily_cap = body.daily_cap
    if body.is_active is not None:
        mb.is_active = body.is_active
    await audit.record(db, auth.tenant_id, auth.user_id, "mailbox.update",
                       target_type="mailbox", target_id=str(mailbox_id))
    await db.commit()
    return MailboxOut.model_validate(mb)


@router.delete("/{mailbox_id}", status_code=204)
async def delete_mailbox(mailbox_id: uuid.UUID, auth: AuthContext = Depends(_admin),
                         db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(Mailbox).where(Mailbox.id == mailbox_id, Mailbox.tenant_id == auth.tenant_id)
    )
    mb = res.scalar_one_or_none()
    if mb is None:
        raise HTTPException(404, "Mailbox not found")
    await audit.record(db, auth.tenant_id, auth.user_id, "mailbox.delete",
                       target_type="mailbox", target_id=mb.email_address)
    await db.delete(mb)
    await db.commit()


@router.post("/{mailbox_id}/test")
async def test_mailbox(mailbox_id: uuid.UUID, auth: AuthContext = Depends(_admin),
                       db: AsyncSession = Depends(get_tenant_db)):
    """Probe the SMTP connection — verifies host/port/login without sending."""
    res = await db.execute(
        select(Mailbox).where(Mailbox.id == mailbox_id, Mailbox.tenant_id == auth.tenant_id)
    )
    mb = res.scalar_one_or_none()
    if mb is None:
        raise HTTPException(404, "Mailbox not found")
    if not mb.smtp_host:
        raise HTTPException(400, "No SMTP host on this mailbox")

    from app.services.mailboxes import mailbox_password
    password = await mailbox_password(db, mb)
    try:
        import asyncio
        def _probe() -> None:
            with smtplib.SMTP(mb.smtp_host or "", mb.smtp_port, timeout=10) as s:
                s.starttls()
                if mb.smtp_user:
                    s.login(mb.smtp_user, password or "")
        await asyncio.to_thread(_probe)
        mb.health = "good"
        mb.last_error = None
    except Exception as exc:
        mb.health = "degraded"
        mb.last_error = str(exc)[:500]
        await db.commit()
        raise HTTPException(502, f"SMTP probe failed: {exc}") from exc
    await db.commit()
    return {"ok": True, "health": mb.health}
