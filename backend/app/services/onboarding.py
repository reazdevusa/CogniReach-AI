"""Post-payment onboarding — fires once per tenant on their first confirmed
payment: workspace marked provisioned, 250 welcome credits, admin welcome
email with a set-password link (or login link if they registered already)."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import create_reset_token, hash_password
from app.models import Tenant, User
from app.services.credits import credit
from app.services.notifications import notify_admin

WELCOME_CREDITS = 250


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"
    return s[:100]


async def provision_workspace_for_email(session: AsyncSession, email: str,
                                        company_name: str | None = None) -> Tenant:
    """Self-provisioning path — a paid checkout can arrive for an email with no
    account yet. Create the tenant + an admin user with an unusable random
    password; the welcome email carries a reset link."""
    import secrets as _sec

    existing = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing:
        tenant = (await session.execute(
            select(Tenant).where(Tenant.id == existing.tenant_id))).scalar_one()
        return tenant

    base = _slugify(company_name or email.split("@")[1].split(".")[0])
    slug, i = base, 0
    while (await session.execute(select(Tenant).where(Tenant.slug == slug))).scalar_one_or_none():
        i += 1
        slug = f"{base}-{i}"

    tenant = Tenant(company_name=company_name or base, slug=slug, credit_balance=0)
    db_uuid_holder = tenant  # noqa: F841 — flush assigns id
    session.add(tenant)
    await session.flush()
    session.add(User(
        tenant_id=tenant.id, email=email,
        full_name=company_name or email.split("@")[0],
        password_hash=hash_password(_sec.token_urlsafe(32)), role="admin",
    ))
    await session.flush()
    return tenant


async def onboard_paid_tenant(session: AsyncSession, tenant: Tenant,
                              amount_cents: int, source: str) -> bool:
    """Idempotent first-payment onboarding. Returns True if this call did the
    provisioning (safe to call on every invoice.paid / checkout.completed)."""
    if (tenant.settings_json or {}).get("onboarded_at"):
        return False

    # mark provisioned — dedicated column + settings_json flag for the idempotency check
    now = datetime.now(timezone.utc)
    await session.execute(
        update(Tenant).where(Tenant.id == tenant.id).values(
            onboarded_at=now,
            settings_json={**(tenant.settings_json or {}),
                           "onboarded_at": now.isoformat(),
                           "onboard_source": source,
                           "first_payment_cents": amount_cents},
        )
    )
    await credit(session, str(tenant.id), WELCOME_CREDITS, "welcome_credits")

    # admin for welcome email + reset link
    admin = (await session.execute(
        select(User).where(User.tenant_id == tenant.id, User.role == "admin",
                           User.is_active.is_(True)).order_by(User.created_at)
    )).scalars().first()
    if admin:
        token = create_reset_token(admin.id, ttl_minutes=60 * 24 * 7)  # 7 days
        portal = f"{settings.frontend_url}/reset-password?token={token}"
        await notify_admin(
            session, tenant,
            f"Welcome to CogniReach — {tenant.company_name} is live",
            f"Payment confirmed — your workspace is provisioned.\n\n"
            f"Company: {tenant.company_name}\n"
            f"Plan: {tenant.plan_tier.value}\n"
            f"Welcome credits added: {WELCOME_CREDITS}\n\n"
            f"Set your password / first login: {portal}\n"
            f"Dashboard: {settings.frontend_url}/dashboard\n\n"
            f"Next steps: connect a sending mailbox, upload your first CSV, "
            f"and launch a campaign.",
        )
    return True
