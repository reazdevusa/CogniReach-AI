"""Activation checklist — drives the in-dashboard 'get to first send' widget.
Each step is computed live from tenant data, so the widget always reflects
reality; `dismissed` persists in tenant settings_json."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import (
    Campaign, DispatchStatus, EngagementLog, EventType, Lead, Mailbox,
    OutreachPitch, Tenant, User,
)

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

_STEPS = [
    ("verify_email", "Verify your email", "Claim your 250 trial credits", "/dashboard/settings"),
    ("connect_mailbox", "Connect a sending mailbox", "SMTP or Gmail app password — real sends need it", "/dashboard/integrations"),
    ("create_campaign", "Create your first campaign", "Define the ICP and sequence steps", "/dashboard/campaigns"),
    ("import_leads", "Import leads", "Upload a CSV or ingest from a provider", "/dashboard/campaigns"),
    ("approve_pitch", "Approve a generated pitch", "HITL review keeps quality high", "/dashboard/approvals"),
    ("first_send", "Send your first outreach", "The pipeline handles dispatch automatically", "/dashboard/approvals"),
    ("calendly_webhook", "Wire up meeting tracking", "Point Calendly webhooks at the API to auto-pause on bookings", "/docs"),
]


@router.get("/checklist")
async def checklist(auth: AuthContext = Depends(get_auth),
                    db: AsyncSession = Depends(get_tenant_db)):
    tid = auth.tenant_id

    async def _exists(model, *conds) -> bool:
        q = select(func.count(model.id)).where(model.tenant_id == tid, *conds)
        return (await db.execute(q)).scalar_one() > 0

    tenant = (await db.execute(select(Tenant).where(Tenant.id == tid))).scalar_one()
    user = (await db.execute(select(User).where(User.id == auth.user_id))).scalar_one()
    tcfg = tenant.settings_json or {}

    done = {
        "verify_email": user.email_verified,
        "connect_mailbox": await _exists(Mailbox, Mailbox.is_active.is_(True)),
        "create_campaign": await _exists(Campaign),
        "import_leads": await _exists(Lead),
        "approve_pitch": await _exists(
            OutreachPitch,
            OutreachPitch.dispatch_status.in_([
                DispatchStatus.APPROVED, DispatchStatus.SCHEDULED,
                DispatchStatus.SENT, DispatchStatus.DELIVERED,
            ])),
        "first_send": await _exists(EngagementLog,
                                    EngagementLog.event_type == EventType.SENT),
        "calendly_webhook": bool(tcfg.get("calendly_webhook_key")),
    }
    steps = [{"key": k, "title": t, "hint": h, "href": href, "done": done[k]}
             for k, t, h, href in _STEPS]
    return {
        "steps": steps,
        "done_count": sum(1 for s in steps if s["done"]),
        "total": len(steps),
        "dismissed": bool(tcfg.get("onboarding_dismissed")),
    }


@router.post("/checklist/dismiss")
async def dismiss_checklist(auth: AuthContext = Depends(get_auth),
                            db: AsyncSession = Depends(get_tenant_db)):
    tenant = (await db.execute(select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    tenant.settings_json = {**(tenant.settings_json or {}), "onboarding_dismissed": True}
    await db.commit()
    return {"dismissed": True}
