"""Inbound webhooks: reply detection (real-time circuit breaker), provider
events, Stripe billing. Plus CRUD for outbound webhook endpoints."""
import hashlib
import secrets
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.circuit_breaker import CircuitBreakerAgent
from app.config import settings
from app.database import get_db, worker_db
from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import Lead, LeadStatus, WebhookEndpoint
from app.schemas import InboundReply, WebhookEndpointCreate
from app.services import billing

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


# ---------------- inbound reply -> Agent 4 (3-second pause SLA) ----------------

@router.post("/replies")
async def inbound_reply(body: InboundReply, db: AsyncSession = Depends(get_db)):
    """Generic reply ingestion — called by Unipile/Instantly/Resend webhooks or
    the IMAP poller. Triggers the circuit breaker synchronously."""
    q = select(Lead)
    if body.lead_email:
        q = q.where(Lead.corporate_email == body.lead_email.lower())
    elif body.linkedin_url:
        q = q.where(Lead.linkedin_url == body.linkedin_url)
    else:
        raise HTTPException(400, "lead_email or linkedin_url required")

    res = await db.execute(q)
    lead = res.scalars().first()
    if lead is None or lead.status not in (LeadStatus.CONTACTED, LeadStatus.QUEUED, LeadStatus.REPLIED):
        return {"matched": False}

    result = await CircuitBreakerAgent().handle_reply(
        db, str(lead.tenant_id), lead, body.text, source=body.source
    )
    await db.commit()
    return {"matched": True, "sentiment": result.label, "action": result.suggested_action}


@router.post("/unipile")
async def unipile_event(request: Request, db: AsyncSession = Depends(get_db)):
    """Unipile webhook — new LinkedIn message/invite-accepted events."""
    payload = await request.json()
    event = payload.get("event") or payload.get("type", "")
    if event in ("message_received", "new_message"):
        sender_url = payload.get("sender", {}).get("provider_id") or payload.get("attendee_provider_id", "")
        text = payload.get("message", {}).get("text", "") or payload.get("text", "")
        res = await db.execute(select(Lead).where(Lead.linkedin_url.contains(sender_url.split("/in/")[-1])))
        lead = res.scalars().first()
        if lead:
            await CircuitBreakerAgent().handle_reply(db, str(lead.tenant_id), lead, text, source="unipile")
            await db.commit()
    return {"ok": True}


@router.post("/resend")
async def resend_event(request: Request, db: AsyncSession = Depends(get_db)):
    """Resend webhook — opens, clicks, bounces tracked into engagement_logs."""
    from app.models import EngagementLog, EventType, OutreachPitch
    payload = await request.json()
    etype = payload.get("type", "")
    data = payload.get("data", {})
    msg_id = data.get("email_id")
    mapping = {
        "email.opened": EventType.OPENED, "email.clicked": EventType.CLICKED,
        "email.bounced": EventType.BOUNCED, "email.delivered": EventType.DELIVERED,
        "email.complained": EventType.BOUNCED,
    }
    if etype in mapping and msg_id:
        res = await db.execute(
            select(OutreachPitch).where(OutreachPitch.external_message_id == msg_id)
        )
        pitch = res.scalar_one_or_none()
        if pitch:
            db.add(EngagementLog(
                tenant_id=pitch.tenant_id, pitch_id=pitch.id, lead_id=pitch.lead_id,
                event_type=mapping[etype], meta=data,
            ))
            # hard bounce / spam complaint → suppress forever, mark lead bounced
            if etype in ("email.bounced", "email.complained"):
                from app.services import suppression
                lead = (await db.execute(
                    select(Lead).where(Lead.id == pitch.lead_id)
                )).scalar_one_or_none()
                if lead is not None:
                    lead.status = LeadStatus.BOUNCED
                    await suppression.add_suppression(
                        db, pitch.tenant_id, lead.corporate_email or "",
                        reason="complained" if etype == "email.complained" else "bounced",
                        source="resend",
                    )
                    if pitch.mailbox_id:
                        from app.models import Mailbox
                        mb = (await db.execute(
                            select(Mailbox).where(Mailbox.id == pitch.mailbox_id)
                        )).scalar_one_or_none()
                        if mb is not None:
                            mb.health = "degraded"
            await db.commit()
    return {"ok": True}


# ---------------- calendly (meeting booked -> instant sequence halt) ----------------

def _verify_calendly_signature(raw: bytes, sig_header: str, key: str) -> bool:
    """Calendly-Webhook-Signature: t=<unix>,v1=<hmac_sha256(key, "{t}.{body}")>"""
    import hmac as _hmac
    try:
        parts = dict(p.split("=", 1) for p in sig_header.split(","))
        expected = _hmac.new(key.encode(), f"{parts['t']}.".encode() + raw,
                             hashlib.sha256).hexdigest()
        return _hmac.compare_digest(expected, parts.get("v1", ""))
    except Exception:
        return False


@router.post("/calendly")
async def calendly_event(request: Request, db: AsyncSession = Depends(get_db)):
    """Calendly webhook: invitee.created → log BOOKED_CALL, halt all pending
    outreach (<3s), notify admin. invitee.canceled → release lead back.

    Signature verified with the global CALENDLY_WEBHOOK_KEY or the lead's
    tenant `settings_json.calendly_webhook_key`. With neither configured the
    event is accepted but flagged `verified=false` (dev/simulation mode).
    """
    import json
    from time import perf_counter as timer
    from app.models import Meeting
    from app.services import meetings as mtg

    t0 = timer()
    raw = await request.body()
    payload = json.loads(raw)
    event = payload.get("event", "")
    data = payload.get("payload", {})

    invitee_email = (data.get("email") or "").strip().lower()
    lead = None
    if invitee_email:
        lead = (await db.execute(
            select(Lead).where(Lead.corporate_email == invitee_email)
        )).scalars().first()
    if lead is None:
        return {"matched": False, "event": event}

    # signature check — global key first, then tenant-scoped key
    from app.models import Tenant
    tenant = (await db.execute(select(Tenant).where(Tenant.id == lead.tenant_id))).scalar_one()
    tenant_key = (tenant.settings_json or {}).get("calendly_webhook_key")
    key = settings.calendly_webhook_key or tenant_key
    verified = True
    if key:
        sig = request.headers.get("calendly-webhook-signature", "")
        verified = _verify_calendly_signature(raw, sig, key)
        if not verified:
            raise HTTPException(401, "Invalid Calendly webhook signature")
    else:
        verified = False

    sched = data.get("scheduled_event") or {}
    start_s, end_s = sched.get("start_time"), sched.get("end_time")
    loc = sched.get("location") or {}
    join_url = loc.get("join_url") or loc.get("location")

    def _dt(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None

    if event == "invitee.created":
        meeting, _elapsed = await mtg.record_booking(
            db, str(lead.tenant_id), lead,
            provider="calendly",
            start=_dt(start_s), end=_dt(end_s),
            event_uri=sched.get("uri") or data.get("uri"),
            invitee_email=invitee_email, meeting_url=join_url,
            meta={"event_name": sched.get("name"), "invitee_name": data.get("name"),
                  "questions": data.get("questions_and_answers")},
        )
        await mtg.notify_booking(db, str(lead.tenant_id), lead, meeting)
        await db.commit()
        return {
            "matched": True, "event": event, "verified": verified,
            "meeting_id": str(meeting.id),
            "lead_status": "meeting_booked",
            "sequence_halted_in_ms": round((timer() - t0) * 1000),
        }

    if event == "invitee.canceled":
        uri = sched.get("uri") or data.get("uri")
        m = (await db.execute(select(Meeting).where(
            Meeting.tenant_id == lead.tenant_id, Meeting.external_event_uri == uri
        ))).scalar_one_or_none()
        if m:
            await mtg.transition(db, m, "cancelled")
            await db.commit()
        return {"matched": True, "event": event, "verified": verified,
                "cancelled": m is not None}

    return {"matched": True, "event": event, "verified": verified, "ignored": True}


# ---------------- stripe ----------------

@router.post("/stripe")
async def stripe_webhook(request: Request, stripe_signature: str = Header(default=""),
                         db: AsyncSession = Depends(get_db)):
    payload = await request.body()
    try:
        result = await billing.handle_webhook(payload, stripe_signature, db)
        await db.commit()
        return result
    except Exception as exc:
        raise HTTPException(400, f"Webhook error: {exc}") from exc


# ---------------- outbound endpoint CRUD ----------------

@router.get("/endpoints")
async def list_endpoints(auth: AuthContext = Depends(get_auth),
                         db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(WebhookEndpoint).where(WebhookEndpoint.tenant_id == auth.tenant_id)
    )
    return [
        {"id": str(e.id), "url": e.url, "provider": e.provider,
         "subscribed_events": e.subscribed_events, "is_active": e.is_active}
        for e in res.scalars()
    ]


@router.post("/endpoints", status_code=201)
async def create_endpoint(body: WebhookEndpointCreate, auth: AuthContext = Depends(get_auth),
                          db: AsyncSession = Depends(get_tenant_db)):
    ep = WebhookEndpoint(
        tenant_id=auth.tenant_id, url=body.url, provider=body.provider,
        subscribed_events=body.subscribed_events,
        secret=secrets.token_hex(24),
    )
    db.add(ep)
    await db.commit()
    return {"id": str(ep.id), "secret": ep.secret}


@router.delete("/endpoints/{endpoint_id}", status_code=204)
async def delete_endpoint(endpoint_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                          db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(WebhookEndpoint).where(
            WebhookEndpoint.id == endpoint_id, WebhookEndpoint.tenant_id == auth.tenant_id
        )
    )
    ep = res.scalar_one_or_none()
    if ep is None:
        raise HTTPException(404, "Endpoint not found")
    await db.delete(ep)
    await db.commit()
