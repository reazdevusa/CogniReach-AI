"""Tenant settings: credentials vault, HITL toggle, proxies, billing."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import vault
from app.deps import AuthContext, get_auth, get_tenant_db, require_role
from app.models import (
    AuditLog, CredentialKind, CredentialsVault, Lead, PlanTier,
    SuppressionEntry, Tenant, UsageLedger, User,
)
from app.schemas import (
    AuditLogOut, BillingInfo, CredentialCreate, CredentialMeta,
    InvoiceOut, InvoiceRequest, SuppressionCreate, SuppressionOut,
    TenantSettingsUpdate,
)
from app.services import billing

router = APIRouter(prefix="/settings", tags=["settings"])


# ---------------- credentials vault ----------------

@router.get("/credentials", response_model=list[CredentialMeta])
async def list_credentials(auth: AuthContext = Depends(get_auth),
                           db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(CredentialsVault).where(CredentialsVault.tenant_id == auth.tenant_id)
    )
    return [CredentialMeta.model_validate(c) for c in res.scalars()]


@router.post("/credentials", response_model=CredentialMeta, status_code=201)
async def store_credential(body: CredentialCreate, auth: AuthContext = Depends(get_auth),
                           db: AsyncSession = Depends(get_tenant_db)):
    """Secrets are write-only — never returned in plaintext after storage."""
    blob = vault.encrypt(str(auth.tenant_id), body.secret)
    entry = CredentialsVault(
        tenant_id=auth.tenant_id, kind=CredentialKind(body.kind),
        label=body.label, ciphertext=blob,
    )
    db.add(entry)
    await db.commit()
    return CredentialMeta.model_validate(entry)


@router.delete("/credentials/{cred_id}", status_code=204)
async def delete_credential(cred_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                            db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(CredentialsVault).where(
            CredentialsVault.id == cred_id, CredentialsVault.tenant_id == auth.tenant_id
        )
    )
    entry = res.scalar_one_or_none()
    if entry is None:
        raise HTTPException(404, "Credential not found")
    await db.delete(entry)
    await db.commit()


# ---------------- tenant config ----------------

@router.get("/tenant")
async def get_tenant(auth: AuthContext = Depends(get_auth),
                     db: AsyncSession = Depends(get_tenant_db)):
    tenant = (await db.execute(
        select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    sj = tenant.settings_json or {}
    return {
        "hitl_mode": tenant.hitl_mode,
        "postal_address": sj.get("postal_address", ""),
        "calendly_url": sj.get("calendly_url", ""),
        "sending_domain": sj.get("sending_domain", ""),
        "proxy_count": len(sj.get("proxy_list") or []),
    }


@router.patch("/tenant")
async def update_tenant(body: TenantSettingsUpdate, auth: AuthContext = Depends(get_auth),
                        db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(select(Tenant).where(Tenant.id == auth.tenant_id))
    tenant = res.scalar_one()
    if body.hitl_mode is not None:
        tenant.hitl_mode = body.hitl_mode
    settings_json = dict(tenant.settings_json or {})
    if body.linkedin_search_url is not None:
        settings_json["linkedin_search_url"] = body.linkedin_search_url
    if body.proxy_list is not None:
        settings_json["proxy_list"] = body.proxy_list
    for key in ("sending_domain", "tracking_domain", "dkim_selector",
                "verify_before_send", "crm_dedup", "business_hours",
                "postal_address", "calendly_url"):
        val = getattr(body, key)
        if val is not None:
            settings_json[key] = val
    tenant.settings_json = settings_json
    await db.flush()
    if body.calendar_token:
        from app.services import calendar_service
        await calendar_service.save_calendar_token(db, tenant, body.calendar_token)
    await db.commit()
    return {"ok": True, "hitl_mode": tenant.hitl_mode}


# ---------------- deliverability pre-flight ----------------

@router.get("/domain-check")
async def domain_check(domain: str | None = None,
                       auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    """SPF/DKIM/DMARC/MX pre-flight for the tenant's sending domain."""
    from app.services.dns_check import check_domain
    tenant = (await db.execute(select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    tcfg = tenant.settings_json or {}
    dom = domain or tcfg.get("sending_domain")
    if not dom:
        raise HTTPException(400, "Provide ?domain= or set sending_domain in settings")
    return await check_domain(dom, dkim_selector=tcfg.get("dkim_selector") or "resend")


# ---------------- suppression list ----------------

@router.get("/suppression", response_model=list[SuppressionOut])
async def list_suppression(auth: AuthContext = Depends(get_auth),
                           db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(SuppressionEntry).where(SuppressionEntry.tenant_id == auth.tenant_id)
        .order_by(SuppressionEntry.created_at.desc())
    )
    return [SuppressionOut.model_validate(s) for s in res.scalars()]


@router.post("/suppression", response_model=SuppressionOut, status_code=201)
async def add_suppression_entry(body: SuppressionCreate, auth: AuthContext = Depends(get_auth),
                                db: AsyncSession = Depends(get_tenant_db)):
    from app.services import suppression
    entry = await suppression.add_suppression(
        db, auth.tenant_id, body.value, reason=body.reason, source="user",
    )
    await db.commit()
    return SuppressionOut.model_validate(entry)


@router.delete("/suppression/{entry_id}", status_code=204)
async def delete_suppression(entry_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                             db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(SuppressionEntry).where(
            SuppressionEntry.id == entry_id, SuppressionEntry.tenant_id == auth.tenant_id
        )
    )
    entry = res.scalar_one_or_none()
    if entry is None:
        raise HTTPException(404, "Suppression entry not found")
    await db.delete(entry)
    await db.commit()


# ---------------- data-subject rights (GDPR/CASL/CAN-SPAM) ----------------

@router.post("/data-subject/delete")
async def delete_data_subject(body: SuppressionCreate,
                              auth: AuthContext = Depends(require_role("admin")),
                              db: AsyncSession = Depends(get_tenant_db)):
    """Right-to-erasure: removes the lead and every derived artifact
    (intelligence dossier, pitches, engagement events, inbox messages).

    The address is kept on the suppression list — the minimal record required
    to honor the opt-out — which is itself the lawful basis for retaining it.
    """
    from app.models import EngagementLog, InboxMessage, LeadIntelligence, OutreachPitch
    from app.services import audit, suppression

    email = body.value.strip().lower()
    res = await db.execute(
        select(Lead).where(Lead.tenant_id == auth.tenant_id, Lead.corporate_email == email)
    )
    leads = res.scalars().all()
    deleted = 0
    for lead in leads:
        await db.execute(delete(EngagementLog).where(EngagementLog.lead_id == lead.id))
        await db.execute(delete(InboxMessage).where(InboxMessage.lead_id == lead.id))
        await db.execute(delete(OutreachPitch).where(OutreachPitch.lead_id == lead.id))
        await db.execute(delete(LeadIntelligence).where(LeadIntelligence.lead_id == lead.id))
        await db.delete(lead)
        deleted += 1
    await suppression.add_suppression(db, auth.tenant_id, email, reason="erasure", source="dsr")
    await audit.record(db, auth.tenant_id, auth.user_id, "privacy.data_subject_delete",
                       target_type="lead", target_id=email, meta={"leads_deleted": deleted})
    await db.commit()
    return {"ok": True, "leads_deleted": deleted, "suppressed": True}


# ---------------- SSO / SAML (stub) ----------------

@router.get("/sso")
async def sso_status(auth: AuthContext = Depends(get_auth)):
    """Enterprise SSO readiness stub — SAML/OIDC wiring point.

    SSO is enforced at the IdP layer in production (Okta/Entra/Google). This
    endpoint reports configuration status so the Enterprise feature flag and
    onboarding checklist have a real API surface to read.
    """
    return {
        "enabled": False,
        "protocols": ["saml2", "oidc"],
        "note": "Configure SAML via CogniReach support — entity_id/acs_url issued per tenant.",
        "jit_provisioning": False,
    }


# ---------------- audit log ----------------

@router.get("/audit", response_model=list[AuditLogOut])
async def audit_log(auth: AuthContext = Depends(get_auth),
                    db: AsyncSession = Depends(get_tenant_db),
                    limit: int = 100):
    res = await db.execute(
        select(AuditLog).where(AuditLog.tenant_id == auth.tenant_id)
        .order_by(AuditLog.created_at.desc()).limit(min(limit, 500))
    )
    return [AuditLogOut.model_validate(a) for a in res.scalars()]


# ---------------- billing ----------------

@router.get("/billing", response_model=BillingInfo)
async def billing_info(auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    tenant = (await db.execute(select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    usage = (await db.execute(
        select(func.coalesce(func.sum(UsageLedger.delta), 0)).where(
            UsageLedger.tenant_id == auth.tenant_id, UsageLedger.delta < 0
        )
    )).scalar_one()
    return BillingInfo(
        plan_tier=tenant.plan_tier.value,
        credit_balance=tenant.credit_balance,
        stripe_customer_id=tenant.stripe_customer_id,
        usage_30d=abs(usage),
    )


def _require_stripe() -> None:
    if not settings.stripe_secret_key:
        raise HTTPException(
            503,
            "Stripe is not configured on the server — set STRIPE_SECRET_KEY and "
            "the tier price IDs (STRIPE_PRICE_STARTER/PRO/ENTERPRISE) in backend/.env.",
        )


@router.post("/billing/checkout")
async def checkout(tier: PlanTier, auth: AuthContext = Depends(get_auth),
                   db: AsyncSession = Depends(get_tenant_db)):
    _require_stripe()
    tenant = (await db.execute(select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    user = (await db.execute(select(User).where(User.id == auth.user_id))).scalar_one()
    try:
        url = await billing.create_checkout_session(tenant, tier, user.email)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    return {"checkout_url": url}


@router.post("/billing/topup")
async def topup(credits: int, auth: AuthContext = Depends(get_auth),
                db: AsyncSession = Depends(get_tenant_db)):
    _require_stripe()
    if credits < 100 or credits > 100_000:
        raise HTTPException(400, "credits must be between 100 and 100000")
    tenant = (await db.execute(select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    url = await billing.create_credit_topup_session(tenant, credits)
    return {"checkout_url": url}


@router.post("/billing/invoice", response_model=InvoiceOut)
async def send_invoice(body: InvoiceRequest,
                       auth: AuthContext = Depends(require_role("admin")),
                       db: AsyncSession = Depends(get_tenant_db)):
    """1-click high-ticket invoice — Stripe-hosted, emailed to the billing
    contact. Requires admin role."""
    _require_stripe()
    tenant = (await db.execute(select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    user = (await db.execute(select(User).where(User.id == auth.user_id))).scalar_one()
    try:
        return await billing.create_invoice(
            db, tenant, user.email, int(body.amount_usd * 100),
            body.description, body.days_until_due)
    except Exception as e:
        raise HTTPException(502, f"Stripe invoice failed: {e}")
