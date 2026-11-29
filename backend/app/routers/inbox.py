"""Unified reply inbox — every inbound reply lands here (written by the
circuit breaker / IMAP poller), with one-click AI-drafted responses."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import (
    Channel, EngagementLog, EventType, InboxMessage, Lead, OutreachPitch, Tenant,
)
from app.schemas import InboxMessageOut, InboxSendBody
from app.services import audit

router = APIRouter(prefix="/inbox", tags=["inbox"])


def _lead_name(lead: Lead | None) -> str | None:
    if lead is None:
        return None
    return f"{lead.first_name or ''} {lead.last_name or ''}".strip() or lead.company_name


@router.get("", response_model=list[InboxMessageOut])
async def list_messages(auth: AuthContext = Depends(get_auth),
                        db: AsyncSession = Depends(get_tenant_db),
                        unread_only: bool = Query(default=False),
                        limit: int = Query(default=100, le=500)):
    q = (
        select(InboxMessage, Lead)
        .outerjoin(Lead, Lead.id == InboxMessage.lead_id)
        .where(InboxMessage.tenant_id == auth.tenant_id)
        .order_by(InboxMessage.created_at.desc())
        .limit(limit)
    )
    if unread_only:
        q = q.where(InboxMessage.is_read.is_(False))
    res = await db.execute(q)
    out = []
    for msg, lead in res.all():
        o = InboxMessageOut.model_validate(msg)
        o.lead_name = _lead_name(lead)
        o.company_name = lead.company_name if lead else None
        out.append(o)
    return out


@router.get("/export.csv")
async def export_inbox_csv(auth: AuthContext = Depends(get_auth),
                           db: AsyncSession = Depends(get_tenant_db)):
    """Reply inbox as CSV — lead, message, sentiment, and the lead's booking
    status (meeting webhook details) in one flat export."""
    import csv
    import io

    from app.models import LeadIntelligence, Meeting

    res = await db.execute(
        select(InboxMessage, Lead)
        .outerjoin(Lead, Lead.id == InboxMessage.lead_id)
        .where(InboxMessage.tenant_id == auth.tenant_id)
        .order_by(InboxMessage.created_at.desc())
        .limit(5000)
    )
    rows = res.all()
    lead_ids = [m.lead_id for m, _ in rows if m.lead_id]
    intel_map: dict = {}
    meet_map: dict = {}
    pitch_map: dict = {}
    if lead_ids:
        for i in (await db.execute(
                select(LeadIntelligence).where(LeadIntelligence.lead_id.in_(lead_ids)))).scalars():
            intel_map[i.lead_id] = i
        for mtg in (await db.execute(
                select(Meeting).where(Meeting.lead_id.in_(lead_ids))
                .order_by(Meeting.created_at.desc()))).scalars():
            meet_map.setdefault(mtg.lead_id, mtg)
        for p in (await db.execute(
                select(OutreachPitch).where(OutreachPitch.lead_id.in_(lead_ids))
                .order_by(OutreachPitch.created_at.desc()))).scalars():
            pitch_map.setdefault(p.lead_id, p)

    def _gaps(intel) -> str:
        if not intel or not intel.identified_gaps:
            return ""
        return " | ".join(
            str(g.get("gap") or g.get("title") or g.get("description") or g)
            if isinstance(g, dict) else str(g)
            for g in intel.identified_gaps)

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Lead Name", "Company", "From", "Subject", "Reply Body",
                "Sentiment", "Read", "AI Draft",
                "Lead Status", "Scraped Gaps", "Generated Pitch",
                "Booking Provider", "Meeting Status", "Meeting Scheduled",
                "Booking Event URI", "Received At"])
    for msg, lead in rows:
        intel = intel_map.get(lead.id) if lead else None
        pitch = pitch_map.get(lead.id) if lead else None
        mtg = meet_map.get(lead.id) if lead else None
        w.writerow([
            _lead_name(lead) or "", lead.company_name if lead else "",
            msg.from_addr or "", msg.subject or "", msg.body or "",
            msg.sentiment_label.value if msg.sentiment_label else "",
            "yes" if msg.is_read else "no", msg.ai_draft or "",
            lead.status.value if lead else "", _gaps(intel),
            pitch.full_body_text if pitch else "",
            mtg.provider if mtg else "", mtg.status if mtg else "",
            mtg.scheduled_start.isoformat() if mtg and mtg.scheduled_start else "",
            mtg.external_event_uri if mtg else "",
            msg.created_at.isoformat() if msg.created_at else "",
        ])
    from fastapi.responses import Response
    return Response(
        buf.getvalue(), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="cognireach-inbox.csv"'},
    )


@router.get("/unread-count")
async def unread_count(auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    from sqlalchemy import func
    n = (await db.execute(
        select(func.count()).select_from(InboxMessage).where(
            InboxMessage.tenant_id == auth.tenant_id, InboxMessage.is_read.is_(False)
        )
    )).scalar_one()
    return {"unread": n}


async def _get_message(db: AsyncSession, tenant_id: uuid.UUID, msg_id: uuid.UUID) -> InboxMessage:
    res = await db.execute(
        select(InboxMessage).where(
            InboxMessage.id == msg_id, InboxMessage.tenant_id == tenant_id
        )
    )
    msg = res.scalar_one_or_none()
    if msg is None:
        raise HTTPException(404, "Message not found")
    return msg


@router.post("/{msg_id}/read", response_model=InboxMessageOut)
async def mark_read(msg_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                    db: AsyncSession = Depends(get_tenant_db)):
    msg = await _get_message(db, auth.tenant_id, msg_id)
    msg.is_read = True
    await db.commit()
    out = InboxMessageOut.model_validate(msg)
    if msg.lead_id:
        lead = (await db.execute(select(Lead).where(Lead.id == msg.lead_id))).scalar_one_or_none()
        out.lead_name = _lead_name(lead)
        out.company_name = lead.company_name if lead else None
    return out


_DRAFT_SYSTEM = """You write short, warm B2B reply drafts for a sales team.
Reply to the lead's message in context of the original outreach. Match the
lead's energy — if they asked for a call, offer two concrete times and a
booking link placeholder. Under 120 words. No hype, no emojis. Output only
the reply body."""


@router.post("/{msg_id}/draft")
async def draft_reply(msg_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                      db: AsyncSession = Depends(get_tenant_db)):
    msg = await _get_message(db, auth.tenant_id, msg_id)
    lead = None
    pitch = None
    if msg.lead_id:
        lead = (await db.execute(select(Lead).where(Lead.id == msg.lead_id))).scalar_one_or_none()
    if msg.pitch_id:
        pitch = (await db.execute(select(OutreachPitch).where(OutreachPitch.id == msg.pitch_id))).scalar_one_or_none()

    context = (
        f"ORIGINAL OUTREACH:\n{(pitch.full_body_text if pitch else 'n/a')[:3000]}\n\n"
        f"LEAD: {_lead_name(lead) or 'unknown'} — {lead.title or ''} at {lead.company_name or ''}\n\n"
        f"THEIR REPLY:\n{msg.body[:4000]}"
    )
    from app.services.llm import get_llm
    try:
        draft = await get_llm().complete(_DRAFT_SYSTEM, context, max_tokens=400, temperature=0.4)
    except Exception as exc:
        raise HTTPException(502, f"LLM unavailable: {exc}") from exc
    msg.ai_draft = draft.strip()
    await db.commit()
    return {"draft": msg.ai_draft}


@router.post("/{msg_id}/send")
async def send_reply(msg_id: uuid.UUID, body: InboxSendBody,
                     auth: AuthContext = Depends(get_auth),
                     db: AsyncSession = Depends(get_tenant_db)):
    """Send a human-authored (or AI-drafted) reply through the tenant's mailbox
    pool, falling back to the platform sender."""
    msg = await _get_message(db, auth.tenant_id, msg_id)
    if msg.direction != "inbound":
        raise HTTPException(400, "Can only reply to inbound messages")
    lead = None
    if msg.lead_id:
        lead = (await db.execute(select(Lead).where(Lead.id == msg.lead_id))).scalar_one_or_none()
    to_addr = msg.from_addr or (lead.corporate_email if lead else None)
    if not to_addr:
        raise HTTPException(400, "No recipient address on this message")

    tenant = (await db.execute(select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    from app.services.emailer import EmailSender
    res = await EmailSender().send(
        to=to_addr,
        subject=body.subject or f"Re: {msg.subject or 'our conversation'}",
        body=body.body,
        from_name=tenant.company_name,
        from_addr=f"outreach@{tenant.slug}.{settings.email_from_domain}",
    )
    if not res.ok:
        raise HTTPException(502, f"Send failed: {res.error}")

    db.add(InboxMessage(
        tenant_id=auth.tenant_id, lead_id=msg.lead_id, pitch_id=msg.pitch_id,
        direction="outbound", channel=msg.channel, from_addr=None,
        subject=body.subject or f"Re: {msg.subject or 'our conversation'}",
        body=body.body, is_read=True, handled_at=datetime.now(timezone.utc),
    ))
    db.add(EngagementLog(
        tenant_id=auth.tenant_id, lead_id=msg.lead_id, pitch_id=msg.pitch_id,
        event_type=EventType.SENT, meta={"channel": "inbox_reply", "by": str(auth.user_id)},
    ))
    msg.is_read = True
    msg.handled_at = datetime.now(timezone.utc)
    await audit.record(db, auth.tenant_id, auth.user_id, "inbox.reply",
                       target_type="lead", target_id=str(msg.lead_id))
    await db.commit()
    return {"ok": True}
