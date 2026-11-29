"""Meeting lifecycle tracker — list booked meetings and move them through
booked → attended | no_show | cancelled | closed."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import Lead, Meeting
from app.schemas import MeetingOut
from app.services import meetings as mtg

router = APIRouter(prefix="/meetings", tags=["meetings"])


def _out(m: Meeting, lead: Lead | None) -> MeetingOut:
    o = MeetingOut.model_validate(m)
    if lead:
        o.lead_name = f"{lead.first_name or ''} {lead.last_name or ''}".strip() or None
        o.company_name = lead.company_name
        o.lead_status = lead.status.value
    return o


@router.get("", response_model=list[MeetingOut])
async def list_meetings(status: str | None = None, auth: AuthContext = Depends(get_auth),
                        db: AsyncSession = Depends(get_tenant_db)):
    q = (select(Meeting, Lead)
         .join(Lead, Lead.id == Meeting.lead_id)
         .where(Meeting.tenant_id == auth.tenant_id)
         .order_by(Meeting.scheduled_start.desc().nullslast()))
    if status:
        q = q.where(Meeting.status == status)
    return [_out(m, l) for m, l in (await db.execute(q)).all()]


async def _get_meeting(db: AsyncSession, tenant_id, meeting_id: uuid.UUID) -> Meeting:
    m = (await db.execute(
        select(Meeting).where(Meeting.id == meeting_id, Meeting.tenant_id == tenant_id)
    )).scalar_one_or_none()
    if m is None:
        raise HTTPException(404, "Meeting not found")
    return m


@router.post("/{meeting_id}/attended", response_model=MeetingOut)
async def mark_attended(meeting_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                        db: AsyncSession = Depends(get_tenant_db)):
    m = await _get_meeting(db, auth.tenant_id, meeting_id)
    lead = await mtg.transition(db, m, "attended", meta_extra={"via": "manual"})
    await db.commit()
    return _out(m, lead)


@router.post("/{meeting_id}/no-show", response_model=MeetingOut)
async def mark_no_show(meeting_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    m = await _get_meeting(db, auth.tenant_id, meeting_id)
    lead = await mtg.transition(db, m, "no_show", meta_extra={"via": "manual"})
    await db.commit()
    return _out(m, lead)


@router.post("/{meeting_id}/closed", response_model=MeetingOut)
async def mark_closed(meeting_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                      db: AsyncSession = Depends(get_tenant_db)):
    m = await _get_meeting(db, auth.tenant_id, meeting_id)
    lead = await mtg.transition(db, m, "closed", meta_extra={"via": "manual"})
    await db.commit()
    return _out(m, lead)
