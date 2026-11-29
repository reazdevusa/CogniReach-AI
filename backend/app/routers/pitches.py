"""HITL approval drawer + pitch management."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.caps import next_dispatch_time
from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import DispatchStatus, Lead, LeadStatus, OutreachPitch
from app.schemas import PitchEdit, PitchOut

router = APIRouter(prefix="/pitches", tags=["pitches"])


def _out(p: OutreachPitch, lead: Lead | None = None) -> PitchOut:
    o = PitchOut.model_validate(p)
    if lead:
        o.lead_name = f"{lead.first_name or ''} {lead.last_name or ''}".strip() or None
        o.company_name = lead.company_name
    return o


@router.get("/pending", response_model=list[PitchOut])
async def pending_approvals(auth: AuthContext = Depends(get_auth),
                            db: AsyncSession = Depends(get_tenant_db)):
    """The HITL approval drawer — everything waiting for a human decision."""
    res = await db.execute(
        select(OutreachPitch, Lead)
        .join(Lead, Lead.id == OutreachPitch.lead_id)
        .where(
            OutreachPitch.tenant_id == auth.tenant_id,
            OutreachPitch.dispatch_status == DispatchStatus.PENDING_APPROVAL,
        )
        .order_by(OutreachPitch.created_at.desc())
    )
    return [_out(p, l) for p, l in res.all()]


@router.get("/lead/{lead_id}", response_model=list[PitchOut])
async def pitches_for_lead(lead_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                           db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(OutreachPitch).where(
            OutreachPitch.lead_id == lead_id, OutreachPitch.tenant_id == auth.tenant_id
        ).order_by(OutreachPitch.step)
    )
    return [_out(p) for p in res.scalars()]


@router.patch("/{pitch_id}", response_model=PitchOut)
async def edit_pitch(pitch_id: uuid.UUID, body: PitchEdit,
                     auth: AuthContext = Depends(get_auth),
                     db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(OutreachPitch).where(OutreachPitch.id == pitch_id, OutreachPitch.tenant_id == auth.tenant_id)
    )
    pitch = res.scalar_one_or_none()
    if pitch is None:
        raise HTTPException(404, "Pitch not found")
    if pitch.dispatch_status in (DispatchStatus.SENT, DispatchStatus.DELIVERED):
        raise HTTPException(409, "Cannot edit a sent pitch")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(pitch, k, v)
    await db.commit()
    return _out(pitch)


@router.post("/{pitch_id}/approve", response_model=PitchOut)
async def approve_pitch(pitch_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                        db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(OutreachPitch).where(OutreachPitch.id == pitch_id, OutreachPitch.tenant_id == auth.tenant_id)
    )
    pitch = res.scalar_one_or_none()
    if pitch is None:
        raise HTTPException(404, "Pitch not found")
    pitch.dispatch_status = DispatchStatus.SCHEDULED
    pitch.scheduled_for = next_dispatch_time()  # humanized 180–480s delay
    await db.execute(update(Lead).where(Lead.id == pitch.lead_id).values(status=LeadStatus.QUEUED))
    await db.commit()
    return _out(pitch)


@router.post("/{pitch_id}/approve-bulk", response_model=dict)
async def approve_bulk(pitch_ids: list[uuid.UUID], auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(OutreachPitch).where(
            OutreachPitch.id.in_(pitch_ids), OutreachPitch.tenant_id == auth.tenant_id
        )
    )
    n = 0
    for pitch in res.scalars():
        pitch.dispatch_status = DispatchStatus.SCHEDULED
        pitch.scheduled_for = next_dispatch_time()
        await db.execute(update(Lead).where(Lead.id == pitch.lead_id).values(status=LeadStatus.QUEUED))
        n += 1
    await db.commit()
    return {"approved": n}


@router.post("/{pitch_id}/reject", response_model=PitchOut)
async def reject_pitch(pitch_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(OutreachPitch).where(OutreachPitch.id == pitch_id, OutreachPitch.tenant_id == auth.tenant_id)
    )
    pitch = res.scalar_one_or_none()
    if pitch is None:
        raise HTTPException(404, "Pitch not found")
    pitch.dispatch_status = DispatchStatus.CANCELLED
    await db.commit()
    return _out(pitch)


@router.post("/{pitch_id}/dispatch-now", response_model=PitchOut)
async def dispatch_now(pitch_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(OutreachPitch).where(OutreachPitch.id == pitch_id, OutreachPitch.tenant_id == auth.tenant_id)
    )
    pitch = res.scalar_one_or_none()
    if pitch is None:
        raise HTTPException(404, "Pitch not found")
    pitch.dispatch_status = DispatchStatus.SCHEDULED
    pitch.scheduled_for = datetime.now(timezone.utc)
    await db.commit()
    return _out(pitch)
