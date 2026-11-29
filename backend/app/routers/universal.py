"""Universal engine — one autonomous growth call:
execute → stream → matches → booked meetings.

POST /execute queues the Celery pipeline (project ingest → classify →
match → pitch → dispatch). GET /{id}/stream relays worker progress via
SSE (progress_events JSONB polled every 500ms — EventSource ?token= is
accepted by get_auth). Calendar tokens handed over in `calendar_token`
are stored on the tenant profile and used for free/busy + Meet booking.
"""
import asyncio
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import BookedMeeting, ExternalProject, IntentPrompt, TargetMatch
from app.schemas import (
    BookedMeetingOut, ExternalProjectOut, IntentPromptOut, TargetMatchOut,
    UniversalExecuteIn,
)
from app.services import calendar_service

router = APIRouter(prefix="/universal", tags=["universal-engine"])


@router.post("/execute", status_code=201)
async def execute(body: UniversalExecuteIn,
                  auth: AuthContext = Depends(get_auth),
                  db: AsyncSession = Depends(get_tenant_db)):
    from app.models import Tenant
    tenant = await db.get(Tenant, auth.tenant_id)
    if body.calendar_token and tenant:
        await calendar_service.save_calendar_token(db, tenant,
                                                   body.calendar_token)

    prompt = IntentPrompt(
        tenant_id=auth.tenant_id, user_id=auth.user_id,
        raw_prompt=body.prompt.strip(), status="processing",
        progress_events=[{"step": "queued",
                          "detail": "Universal engine accepted the request",
                          "ts": datetime.now(timezone.utc).isoformat()}],
    )
    db.add(prompt)
    await db.commit()
    await db.refresh(prompt)

    from app.workers.tasks import run_universal_execution
    run_universal_execution.delay(
        str(prompt.id), str(auth.tenant_id),
        project_url=body.project_url, source_app_id=body.source_app_id)
    return {"task_id": str(prompt.id), "status": "processing"}


@router.get("/{task_id}/stream")
async def stream(task_id: uuid.UUID, auth: AuthContext = Depends(get_auth)):
    """SSE of engine execution steps — mirrors the intent stream."""
    async def gen():
        from app.database import tenant_db
        yield ": connected\n\n"      # opens the stream through buffering proxies
        sent = 0
        terminal = False
        for i in range(360):          # ~3 min max
            async with tenant_db(str(auth.tenant_id)) as session:
                p = await session.get(IntentPrompt, task_id)
                if not p or p.tenant_id != auth.tenant_id:
                    yield 'data: {"step": "error", "detail": "not found"}\n\n'
                    return
                events = p.progress_events or []
                for ev in events[sent:]:
                    yield f"data: {json.dumps(ev)}\n\n"
                    if ev.get("step") in ("done", "error"):
                        terminal = True
                sent = len(events)
            if terminal:
                return
            if i % 30 == 29:
                yield ": ping\n\n"    # heartbeat keeps intermediaries alive
            await asyncio.sleep(0.5)
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


@router.get("/{task_id}/matches", response_model=list[TargetMatchOut])
async def matches(task_id: uuid.UUID,
                  auth: AuthContext = Depends(get_auth),
                  db: AsyncSession = Depends(get_tenant_db)):
    p = await db.scalar(select(IntentPrompt).where(
        IntentPrompt.id == task_id, IntentPrompt.tenant_id == auth.tenant_id))
    if not p:
        raise HTTPException(404, "Task not found")
    rows = (await db.scalars(select(TargetMatch).where(
        TargetMatch.prompt_id == task_id)
        .order_by(TargetMatch.match_score.desc()))).all()
    return [TargetMatchOut.model_validate(r) for r in rows]


@router.get("/{task_id}/status", response_model=IntentPromptOut)
async def status(task_id: uuid.UUID,
                 auth: AuthContext = Depends(get_auth),
                 db: AsyncSession = Depends(get_tenant_db)):
    p = await db.scalar(select(IntentPrompt).where(
        IntentPrompt.id == task_id, IntentPrompt.tenant_id == auth.tenant_id))
    if not p:
        raise HTTPException(404, "Task not found")
    return IntentPromptOut.model_validate(p)


@router.get("/meetings/list", response_model=list[BookedMeetingOut])
async def meetings(auth: AuthContext = Depends(get_auth),
                 db: AsyncSession = Depends(get_tenant_db)):
    rows = (await db.scalars(select(BookedMeeting).where(
        BookedMeeting.tenant_id == auth.tenant_id)
        .order_by(BookedMeeting.meeting_time.desc().nullslast())
        .limit(100))).all()
    return [BookedMeetingOut.model_validate(r) for r in rows]


@router.get("/projects/list", response_model=list[ExternalProjectOut])
async def projects(auth: AuthContext = Depends(get_auth),
                   db: AsyncSession = Depends(get_tenant_db)):
    rows = (await db.scalars(select(ExternalProject).where(
        ExternalProject.tenant_id == auth.tenant_id)
        .order_by(ExternalProject.created_at.desc()).limit(50))).all()
    return [ExternalProjectOut.model_validate(r) for r in rows]


@router.get("/pipeline/summary")
async def pipeline(auth: AuthContext = Depends(get_auth),
                   db: AsyncSession = Depends(get_tenant_db)):
    base = select(TargetMatch).where(TargetMatch.tenant_id == auth.tenant_id)
    total = await db.scalar(select(func.count()).select_from(base.subquery()))
    by_status = dict((await db.execute(
        select(TargetMatch.outreach_status, func.count())
        .where(TargetMatch.tenant_id == auth.tenant_id)
        .group_by(TargetMatch.outreach_status))).all())
    meetings_count = await db.scalar(select(func.count()).select_from(
        select(BookedMeeting).where(
            BookedMeeting.tenant_id == auth.tenant_id).subquery()))
    return {"targets": total or 0, "by_status": by_status,
            "meetings_booked": meetings_count or 0}


# ------------------------------------------------------------ target actions


async def _tenant_match(task_db: AsyncSession, match_id: uuid.UUID,
                        tenant_id: uuid.UUID) -> TargetMatch:
    m = await task_db.scalar(select(TargetMatch).where(
        TargetMatch.id == match_id, TargetMatch.tenant_id == tenant_id))
    if not m:
        raise HTTPException(404, "Target not found")
    return m


@router.post("/matches/{match_id}/send", response_model=TargetMatchOut)
async def send_pitch(match_id: uuid.UUID,
                     auth: AuthContext = Depends(get_auth),
                     db: AsyncSession = Depends(get_tenant_db)):
    """Dispatch the drafted pitch for one target through the tenant's
    connected mailbox (suppression-checked)."""
    from app.models import Tenant
    from app.services import universal_agent_service as svc
    m = await _tenant_match(db, match_id, auth.tenant_id)
    if not m.entity_email:
        raise HTTPException(400, "No contact email — run 'Find email' first")
    if not (m.pitch_text or "").strip():
        raise HTTPException(400, "No pitch drafted for this target")
    if m.outreach_status in ("sent", "replied", "booked"):
        raise HTTPException(409, f"Already {m.outreach_status}")
    tenant = await db.get(Tenant, auth.tenant_id)
    m.outreach_status = await svc.send_match(db, tenant=tenant, match=m)
    await db.commit()
    if m.outreach_status == "pending":
        raise HTTPException(409, "No connected mailbox — connect one under "
                                 "Integrations, or use 'Open in mail'")
    if m.outreach_status == "failed":
        raise HTTPException(502, "Mailbox send failed — check credentials")
    return TargetMatchOut.model_validate(m)


@router.post("/matches/{match_id}/hunt", response_model=TargetMatchOut)
async def hunt_email(match_id: uuid.UUID,
                     auth: AuthContext = Depends(get_auth),
                     db: AsyncSession = Depends(get_tenant_db)):
    """Deep-scan the target's domain for published contact addresses
    (cached — repeat clicks are instant)."""
    from app.services import suppression
    from app.services.prospector import scan_contacts_cached
    m = await _tenant_match(db, match_id, auth.tenant_id)
    domain = m.entity_domain or (
        m.entity_email.split("@", 1)[1] if m.entity_email and "@" in m.entity_email
        else None)
    if not domain:
        raise HTTPException(400, "No domain to search for this target")
    leads = await scan_contacts_cached(db, auth.tenant_id, domain)
    email = None
    for lead in leads:
        cand = getattr(lead, "corporate_email", None)
        if cand and not await suppression.is_suppressed(db, auth.tenant_id, cand):
            email = cand
            break
    if email:
        m.entity_email = email
        data = dict(m.entity_data or {})
        phones = [getattr(l, "phone", None) for l in leads]
        linkedins = [getattr(l, "linkedin_url", None) for l in leads]
        data["phone"] = next((p for p in phones if p), data.get("phone"))
        data["linkedin"] = next((l for l in linkedins if l), data.get("linkedin"))
        data["email_source"] = "domain_scan"
        m.entity_data = data
        await db.commit()
    return TargetMatchOut.model_validate(m)


@router.post("/matches/{match_id}/book", status_code=201)
async def book_call(match_id: uuid.UUID,
                    auth: AuthContext = Depends(get_auth),
                    db: AsyncSession = Depends(get_tenant_db)):
    """Book the target into the next open Google Calendar slot with a Meet
    link — same path the reply auto-booker uses."""
    from app.models import Tenant
    m = await _tenant_match(db, match_id, auth.tenant_id)
    if not m.entity_email:
        raise HTTPException(400, "No contact email — run 'Find email' first")
    if m.outreach_status == "booked":
        raise HTTPException(409, "Already booked")
    tenant = await db.get(Tenant, auth.tenant_id)
    bm = await calendar_service.auto_book(db, tenant=tenant, match=m)
    if not bm:
        raise HTTPException(409, "No calendar connected or no free slots — "
                                 "paste a Google Calendar token in the input "
                                 "drawer, or set a Calendly link")
    await db.commit()
    return BookedMeetingOut.model_validate(bm)
