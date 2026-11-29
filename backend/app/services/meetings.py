"""Meeting lifecycle — booking → attendance → close, driven by calendar
webhooks (Calendly today) and the attendance-check beat task."""
from __future__ import annotations

from datetime import datetime, timezone
from time import perf_counter as timer

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AgentName, DispatchStatus, EngagementLog, EventType, Lead, LeadStatus,
    Meeting, OutreachPitch,
)
from app.services.notifications import notify_admin

# meeting.status -> lead.status mirroring
_MEETING_TO_LEAD = {
    "booked": LeadStatus.MEETING_BOOKED,
    "attended": LeadStatus.MEETING_ATTENDED,
    "no_show": LeadStatus.NO_SHOW,
    "closed": LeadStatus.DEAL_CLOSED,
}
_MEETING_TO_EVENT = {
    "booked": EventType.BOOKED_CALL,
    "attended": EventType.MEETING_ATTENDED,
    "no_show": EventType.MEETING_NO_SHOW,
    "closed": EventType.DEAL_CLOSED,
}


async def record_booking(session: AsyncSession, tenant_id: str, lead: Lead, *,
                         provider: str, start: datetime | None, end: datetime | None,
                         event_uri: str | None, invitee_email: str | None,
                         meeting_url: str | None, meta: dict) -> tuple[Meeting, float]:
    """Idempotent booking ingest + INSTANT sequence halt (<3s SLA measured by
    caller). Mirrors the circuit breaker but needs no LLM — a booking is
    unambiguous."""
    t0 = timer()

    # idempotent on the provider event uri
    if event_uri:
        existing = (await session.execute(
            select(Meeting).where(Meeting.tenant_id == tenant_id,
                                  Meeting.external_event_uri == event_uri)
        )).scalar_one_or_none()
        if existing:
            return existing, 0.0

    meeting = Meeting(
        tenant_id=tenant_id, lead_id=lead.id, provider=provider,
        external_event_uri=event_uri, invitee_email=invitee_email,
        scheduled_start=start, scheduled_end=end, meeting_url=meeting_url,
        status="booked", meta=meta,
    )
    session.add(meeting)

    # halt every not-yet-sent pitch for this lead — the circuit breaker
    cancelled = len((await session.execute(
        update(OutreachPitch)
        .where(OutreachPitch.lead_id == lead.id,
               OutreachPitch.dispatch_status.in_([
                   DispatchStatus.PENDING_APPROVAL, DispatchStatus.APPROVED,
                   DispatchStatus.SCHEDULED,
               ]))
        .values(dispatch_status=DispatchStatus.CANCELLED)
        .returning(OutreachPitch.id)
    )).all())

    lead.status = LeadStatus.MEETING_BOOKED
    session.add(EngagementLog(
        tenant_id=tenant_id, lead_id=lead.id, event_type=EventType.BOOKED_CALL,
        meta={"provider": provider, "start": start.isoformat() if start else None,
              "cancelled_pitches": cancelled, **meta},
    ))
    session.add(EngagementLog(
        tenant_id=tenant_id, lead_id=lead.id, event_type=EventType.SEQUENCE_PAUSED,
        meta={"reason": "meeting_booked", "cancelled_pitches": cancelled},
    ))
    elapsed = timer() - t0
    return meeting, elapsed


async def transition(session: AsyncSession, meeting: Meeting, new_status: str,
                     *, meta_extra: dict | None = None) -> Lead:
    """Move a meeting through its lifecycle and mirror onto the lead."""
    if new_status not in _MEETING_TO_LEAD and new_status != "cancelled":
        raise ValueError(f"bad meeting status {new_status}")
    meeting.status = new_status
    if meta_extra:
        meeting.meta = {**(meeting.meta or {}), **meta_extra}

    lead = (await session.execute(
        select(Lead).where(Lead.id == meeting.lead_id)
    )).scalar_one()

    if new_status in _MEETING_TO_LEAD:
        lead.status = _MEETING_TO_LEAD[new_status]
        session.add(EngagementLog(
            tenant_id=meeting.tenant_id, lead_id=lead.id,
            event_type=_MEETING_TO_EVENT[new_status],
            meta={"meeting_id": str(meeting.id), "provider": meeting.provider,
                  **(meta_extra or {})},
        ))
    elif new_status == "cancelled":
        # release back to contacted state — sequence stays paused (human decides)
        if lead.status == LeadStatus.MEETING_BOOKED:
            lead.status = LeadStatus.CONTACTED
    return lead


async def notify_booking(session: AsyncSession, tenant_id: str, lead: Lead,
                         meeting: Meeting) -> None:
    """Instant admin alert — email + slack if configured."""
    from app.models import Tenant
    tenant = (await session.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one()
    when = (meeting.scheduled_start.strftime("%a %b %d, %H:%M UTC")
            if meeting.scheduled_start else "time TBD")
    name = f"{lead.first_name or ''} {lead.last_name or ''}".strip() or meeting.invitee_email or "a prospect"
    await notify_admin(
        session, tenant,
        f"Meeting booked: {name} @ {lead.company_name or 'unknown company'}",
        f"{name} ({meeting.invitee_email or 'no email'}) from {lead.company_name or '—'} "
        f"booked a call for {when}.\n"
        f"Provider: {meeting.provider}\n"
        f"Join link: {meeting.meeting_url or '—'}\n"
        f"All pending outreach to this lead has been halted automatically.",
    )
