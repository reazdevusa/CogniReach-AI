"""Stripe commercial billing: subscription tiers + usage credit top-ups +
high-ticket invoicing + revenue ledger."""
from __future__ import annotations

import uuid

import stripe
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import PlanTier, Tenant
from app.services.credits import credit

stripe.api_key = settings.stripe_secret_key

PLAN_MAP: dict[PlanTier, dict] = {
    PlanTier.STARTER:    {"price_env": "stripe_price_starter",    "monthly_usd": 199, "monthly_credits": 500},
    PlanTier.PRO:        {"price_env": "stripe_price_pro",        "monthly_usd": 499, "monthly_credits": 2000},
    PlanTier.ENTERPRISE: {"price_env": "stripe_price_enterprise", "monthly_usd": 999, "monthly_credits": 6000},
}

PRICE_TO_TIER: dict[str, PlanTier] = {}
for _tier, _cfg in PLAN_MAP.items():
    _pid = getattr(settings, _cfg["price_env"], None)
    if _pid:
        PRICE_TO_TIER[_pid] = _tier


async def ensure_customer(session: AsyncSession, tenant: Tenant, email: str) -> str:
    if tenant.stripe_customer_id:
        return tenant.stripe_customer_id
    customer = stripe.Customer.create(
        email=email, name=tenant.company_name, metadata={"tenant_id": str(tenant.id)}
    )
    await session.execute(
        update(Tenant).where(Tenant.id == tenant.id).values(stripe_customer_id=customer.id)
    )
    return customer.id


async def create_checkout_session(tenant: Tenant, tier: PlanTier, email: str) -> str:
    price_id = getattr(settings, PLAN_MAP[tier]["price_env"], None)
    if not price_id:
        raise RuntimeError(f"Stripe price id for {tier.value} is not configured")
    session_obj = stripe.checkout.Session.create(
        mode="subscription",
        customer=tenant.stripe_customer_id or None,
        customer_email=None if tenant.stripe_customer_id else (email or None),
        line_items=[{"price": price_id, "quantity": 1}],
        # Stripe Tax: automatic VAT/GST/sales tax — requires Tax to be
        # activated in the Stripe dashboard and STRIPE_TAX_ENABLED=true.
        automatic_tax={"enabled": settings.stripe_tax_enabled},
        success_url=f"{settings.frontend_url}/dashboard/integrations?billing=success",
        cancel_url=f"{settings.frontend_url}/dashboard/integrations?billing=cancelled",
        metadata={"tenant_id": str(tenant.id), "tier": tier.value},
        subscription_data={"metadata": {"tenant_id": str(tenant.id)}},
    )
    return session_obj.url


async def create_credit_topup_session(tenant: Tenant, credits: int) -> str:
    """One-off credit purchase — $0.50/credit."""
    session_obj = stripe.checkout.Session.create(
        mode="payment",
        customer=tenant.stripe_customer_id or None,
        automatic_tax={"enabled": settings.stripe_tax_enabled},
        line_items=[{
            "price_data": {
                "currency": "usd",
                "unit_amount": 50,
                "product_data": {"name": f"CogniReach Credits x{credits}"},
            },
            "quantity": credits,
        }],
        success_url=f"{settings.frontend_url}/dashboard/integrations?topup=success",
        cancel_url=f"{settings.frontend_url}/dashboard/integrations?topup=cancelled",
        metadata={"tenant_id": str(tenant.id), "credits": str(credits)},
    )
    return session_obj.url


async def create_invoice(session: AsyncSession, tenant: Tenant, email: str,
                         amount_cents: int, description: str,
                         days_until_due: int = 7) -> dict:
    """High-ticket invoicing — retainer/performance fee. Creates + finalizes +
    emails the Stripe-hosted invoice to the customer."""
    cust_id = await ensure_customer(session, tenant, email)
    stripe.InvoiceItem.create(
        customer=cust_id, amount=amount_cents, currency="usd",
        description=description,
    )
    inv = stripe.Invoice.create(
        customer=cust_id,
        collection_method="send_invoice",
        days_until_due=days_until_due,
        auto_advance=True,
        metadata={"tenant_id": str(tenant.id), "kind": "invoice"},
    )
    inv = stripe.Invoice.finalize_invoice(inv.id)
    stripe.Invoice.send_invoice(inv.id)
    return {
        "invoice_id": inv.id,
        "hosted_url": inv.hosted_invoice_url,
        "amount_cents": amount_cents,
        "status": inv.status,
    }


async def _record_payment(session: AsyncSession, tenant_id: str | None,
                          stripe_object_id: str, kind: str,
                          amount_cents: int, currency: str = "usd",
                          meta: dict | None = None) -> None:
    """Revenue ledger — one row per confirmed charge; feeds the command center."""
    from app.models import Payment
    exists = (await session.execute(
        select(Payment.id).where(Payment.stripe_object_id == stripe_object_id)
    )).scalar_one_or_none()
    if exists:  # Stripe retries — idempotent
        return
    session.add(Payment(
        tenant_id=uuid.UUID(tenant_id) if tenant_id else None,
        stripe_object_id=stripe_object_id, kind=kind,
        amount_cents=amount_cents, currency=currency,
        status="paid", meta=meta or {},
    ))


async def handle_webhook(payload: bytes, sig_header: str, session: AsyncSession) -> dict:
    """Verify signature and process subscription/credit lifecycle events."""
    from app.models import Payment  # noqa: F401  (mapper registration)
    from app.services import onboarding

    event = stripe.Webhook.construct_event(payload, sig_header, settings.stripe_webhook_secret)
    etype = event["type"]
    obj = event["data"]["object"]

    if etype == "checkout.session.completed":
        tenant_id = obj.get("metadata", {}).get("tenant_id")

        # Self-provisioning path: paid checkout for an email with no account
        # yet — create the workspace, then onboard below.
        tenant = None
        if tenant_id:
            res = await session.execute(select(Tenant).where(Tenant.id == tenant_id))
            tenant = res.scalar_one_or_none()
        if tenant is None:
            email = obj.get("customer_email") or (obj.get("customer_details") or {}).get("email")
            if not email:
                return {"ignored": True}
            tenant = await onboarding.provision_workspace_for_email(session, email)
            tenant_id = str(tenant.id)
            await session.execute(
                update(Tenant).where(Tenant.id == tenant.id).values(
                    stripe_customer_id=obj.get("customer"))
            )

        amount = int(obj.get("amount_total") or 0)
        if obj.get("mode") == "payment" and obj.get("metadata", {}).get("credits"):
            n = int(obj["metadata"]["credits"])
            await credit(session, tenant_id, n, "topup", ref_id=obj.get("id"))
            await _record_payment(session, tenant_id, obj["id"], "credit_topup",
                                  amount, obj.get("currency", "usd"))
            await onboarding.onboard_paid_tenant(session, tenant, amount, "credit_topup")
            return {"credited": n}
        if obj.get("mode") == "subscription":
            sub_id = obj.get("subscription")
            await session.execute(
                update(Tenant).where(Tenant.id == tenant.id).values(
                    stripe_customer_id=obj.get("customer"),
                    stripe_subscription_id=sub_id,
                )
            )
            await _record_payment(session, tenant_id, obj["id"], "subscription",
                                  amount, obj.get("currency", "usd"))
            await onboarding.onboard_paid_tenant(session, tenant, amount, "subscription")
            return {"subscription": sub_id}

    elif etype in ("customer.subscription.created", "customer.subscription.updated"):
        tenant_id = obj.get("metadata", {}).get("tenant_id")
        if not tenant_id:
            # resolve via customer id (not unique — take the earliest match)
            res = await session.execute(
                select(Tenant).where(Tenant.stripe_customer_id == obj.get("customer"))
                .order_by(Tenant.created_at).limit(1)
            )
            tenant = res.scalars().first()
            tenant_id = str(tenant.id) if tenant else None
        if tenant_id:
            price_id = (obj.get("items", {}).get("data") or [{}])[0].get("price", {}).get("id")
            tier = PRICE_TO_TIER.get(price_id)
            if tier:
                monthly = PLAN_MAP[tier]["monthly_credits"]
                await session.execute(
                    update(Tenant).where(Tenant.id == tenant_id).values(plan_tier=tier)
                )
                await credit(session, tenant_id, monthly, "plan_cycle", ref_id=obj.get("id"))

    elif etype == "invoice.paid":
        # Monthly credit refresh on each successful renewal invoice + revenue log
        res = await session.execute(
            select(Tenant).where(Tenant.stripe_customer_id == obj.get("customer"))
            .order_by(Tenant.created_at).limit(1)
        )
        tenant = res.scalars().first()
        if not tenant and obj.get("metadata", {}).get("tenant_id"):
            res = await session.execute(
                select(Tenant).where(Tenant.id == obj["metadata"]["tenant_id"]))
            tenant = res.scalar_one_or_none()
        if tenant:
            monthly = PLAN_MAP[tenant.plan_tier]["monthly_credits"]
            await credit(session, str(tenant.id), monthly, "plan_renewal", ref_id=obj.get("id"))
            amount = int(obj.get("amount_paid") or 0)
            kind = (obj.get("metadata") or {}).get("kind", "renewal")
            await _record_payment(session, str(tenant.id), obj["id"], kind,
                                  amount, obj.get("currency", "usd"))
            await onboarding.onboard_paid_tenant(session, tenant, amount, "invoice_paid")

    elif etype == "customer.subscription.deleted":
        res = await session.execute(
            select(Tenant).where(Tenant.stripe_customer_id == obj.get("customer"))
            .order_by(Tenant.created_at).limit(1)
        )
        tenant = res.scalars().first()
        if tenant:
            await session.execute(
                update(Tenant).where(Tenant.id == tenant.id).values(
                    plan_tier=PlanTier.STARTER, stripe_subscription_id=None
                )
            )
    return {"handled": etype}
