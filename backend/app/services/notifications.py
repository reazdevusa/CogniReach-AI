"""Admin notifications — email + optional Slack webhook for high-signal events
(meeting booked, deal closed, payment received)."""
from __future__ import annotations

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Tenant, User


async def notify_admin(session: AsyncSession, tenant: Tenant, subject: str,
                       body_text: str, html: str | None = None) -> dict:
    """Notify the tenant's admins. Email always; Slack if `slack_webhook_url`
    is set in tenant settings_json."""
    tcfg = tenant.settings_json or {}
    sent = {"email": False, "slack": False}

    # ---- email to tenant admins ----
    admins = (await session.execute(
        select(User.email).where(User.tenant_id == tenant.id, User.role == "admin",
                                 User.is_active.is_(True))
    )).scalars().all()
    to = tcfg.get("admin_notify_email") or (admins[0] if admins else None)
    if to:
        # prefer the tenant's own mailbox pool; fall back to the platform default
        from app.services.emailer import EmailSender
        from app.services import mailboxes as mbx
        mailbox = await mbx.pick_mailbox(session, tenant.id)
        smtp_password = None
        if mailbox is not None:
            smtp_password = await mbx.mailbox_password(session, mailbox)
        res = await EmailSender().send(
            to=to, subject=subject, body=body_text,
            from_name=(mailbox.from_name if mailbox else None) or "CogniReach",
            from_addr=(mailbox.email_address if mailbox
                       else f"notifications@{settings.email_from_domain}"),
            unsub_url="", html=html,
            mailbox=mailbox, smtp_password=smtp_password,
        )
        sent["email"] = res.ok

    # ---- slack incoming webhook (optional per-tenant config) ----
    hook = tcfg.get("slack_webhook_url")
    if hook:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.post(hook, json={
                    "text": f"*{subject}*\n{body_text[:2000]}",
                })
                sent["slack"] = r.status_code < 300
        except Exception:
            sent["slack"] = False

    return sent
