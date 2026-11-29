"""Lead intelligence feed — filterable table + per-lead detail."""
import csv
import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import Lead, LeadIntelligence, LeadStatus, Meeting, OutreachPitch
from app.schemas import LeadDetail, LeadIntelligenceOut, LeadOut

router = APIRouter(prefix="/leads", tags=["leads"])


def _gaps_text(intel: LeadIntelligence | None) -> str:
    if not intel or not intel.identified_gaps:
        return ""
    parts = []
    for g in intel.identified_gaps:
        if isinstance(g, dict):
            parts.append(str(g.get("gap") or g.get("title") or g.get("description") or g))
        else:
            parts.append(str(g))
    return " | ".join(parts)


@router.get("/export.csv")
async def export_leads_csv(auth: AuthContext = Depends(get_auth),
                           db: AsyncSession = Depends(get_tenant_db)):
    """Full lead table as CSV — name, company, gaps, generated pitch, status,
    and booking/webhook details. Declared before /{lead_id} so the literal path
    wins over the path parameter."""
    leads = (await db.execute(
        select(Lead).where(Lead.tenant_id == auth.tenant_id)
        .order_by(Lead.created_at.desc()).limit(5000)
    )).scalars().all()
    lead_ids = [l.id for l in leads]

    intel_map: dict = {}
    if lead_ids:
        for i in (await db.execute(
                select(LeadIntelligence).where(LeadIntelligence.lead_id.in_(lead_ids)))).scalars():
            intel_map[i.lead_id] = i
    pitch_map: dict = {}
    if lead_ids:
        for p in (await db.execute(
                select(OutreachPitch).where(OutreachPitch.lead_id.in_(lead_ids))
                .order_by(OutreachPitch.created_at.desc()))).scalars():
            pitch_map.setdefault(p.lead_id, p)   # latest pitch wins
    meet_map: dict = {}
    if lead_ids:
        for m in (await db.execute(
                select(Meeting).where(Meeting.lead_id.in_(lead_ids))
                .order_by(Meeting.created_at.desc()))).scalars():
            meet_map.setdefault(m.lead_id, m)    # latest meeting wins

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Lead Name", "Email", "Company", "Title", "LinkedIn",
                "Status", "Priority Score", "Scraped Gaps",
                "Pitch Subject", "Generated Pitch", "Pitch Status",
                "Booking Provider", "Meeting Status", "Meeting Scheduled",
                "Meeting URL", "Booking Event URI", "Ingested At"])
    for l in leads:
        intel, pitch, mtg = intel_map.get(l.id), pitch_map.get(l.id), meet_map.get(l.id)
        w.writerow([
            f"{l.first_name or ''} {l.last_name or ''}".strip(),
            l.corporate_email or "", l.company_name or "", l.title or "",
            l.linkedin_url or "", l.status.value, l.priority_score,
            _gaps_text(intel),
            pitch.subject if pitch else "",
            pitch.full_body_text if pitch else "",
            pitch.dispatch_status.value if pitch else "",
            mtg.provider if mtg else "", mtg.status if mtg else "",
            mtg.scheduled_start.isoformat() if mtg and mtg.scheduled_start else "",
            mtg.meeting_url if mtg else "",
            mtg.external_event_uri if mtg else "",
            l.created_at.isoformat() if l.created_at else "",
        ])
    return Response(
        buf.getvalue(), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="cognireach-leads.csv"'},
    )


@router.get("", response_model=list[LeadOut])
async def list_leads(
    auth: AuthContext = Depends(get_auth),
    db: AsyncSession = Depends(get_tenant_db),
    campaign_id: uuid.UUID | None = None,
    status: str | None = None,
    search: str | None = None,
    limit: int = Query(default=100, le=500),
    offset: int = 0,
):
    q = select(Lead).where(Lead.tenant_id == auth.tenant_id)
    if campaign_id:
        q = q.where(Lead.campaign_id == campaign_id)
    if status:
        try:
            q = q.where(Lead.status == LeadStatus(status))
        except ValueError:
            raise HTTPException(400, f"Invalid status filter: {status}") from None
    if search:
        like = f"%{search}%"
        q = q.where(
            Lead.company_name.ilike(like) | Lead.corporate_email.ilike(like)
            | Lead.first_name.ilike(like) | Lead.last_name.ilike(like)
        )
    res = await db.execute(q.order_by(Lead.created_at.desc()).limit(limit).offset(offset))
    return [LeadOut.model_validate(l) for l in res.scalars()]


@router.get("/{lead_id}", response_model=LeadDetail)
async def get_lead(lead_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                   db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(select(Lead).where(Lead.id == lead_id, Lead.tenant_id == auth.tenant_id))
    lead = res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(404, "Lead not found")
    detail = LeadDetail.model_validate(lead)
    res_i = await db.execute(select(LeadIntelligence).where(LeadIntelligence.lead_id == lead.id))
    intel = res_i.scalar_one_or_none()
    if intel:
        detail.intelligence = LeadIntelligenceOut(
            tech_stack=intel.tech_stack_json,
            news_signals=intel.news_signals,
            identified_gaps=intel.identified_gaps,
            intent_signals=intel.intent_signals,
            scraped_at=intel.updated_at,
        )
    return detail


class IntentSignalIn(BaseModel):
    """Third-party intent datum — from Bombora, G2, Demandbase or your own
    scoring. Feeds the Gap Analyst / Pitch Synthesizer context."""
    provider: str                     # bombora | g2 | demandbase | custom
    topic: str                        # e.g. "Sales engagement platform"
    score: float | None = None        # provider's surge/score value
    signal_date: str | None = None    # ISO date the intent was observed
    meta: dict = {}                   # raw provider payload


@router.post("/{lead_id}/intent", status_code=201)
async def add_intent_signal(lead_id: uuid.UUID, body: IntentSignalIn,
                            auth: AuthContext = Depends(get_auth),
                            db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(select(Lead).where(Lead.id == lead_id, Lead.tenant_id == auth.tenant_id))
    lead = res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(404, "Lead not found")
    res_i = await db.execute(select(LeadIntelligence).where(LeadIntelligence.lead_id == lead.id))
    intel = res_i.scalar_one_or_none()
    if intel is None:
        intel = LeadIntelligence(tenant_id=auth.tenant_id, lead_id=lead.id)
        db.add(intel)
        await db.flush()
    intel.intent_signals = [
        *(intel.intent_signals or []),
        body.model_dump(exclude_none=True),
    ]
    # intent surge bumps prioritization
    if body.score and body.score > lead.priority_score:
        lead.priority_score = int(min(body.score, 100))
    await db.commit()
    return {"ok": True, "signals": len(intel.intent_signals)}


@router.post("/{lead_id}/reprocess", status_code=202)
async def reprocess_lead(lead_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                         db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(select(Lead).where(Lead.id == lead_id, Lead.tenant_id == auth.tenant_id))
    lead = res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(404, "Lead not found")
    from app.workers.tasks import scrape_and_enrich
    scrape_and_enrich.apply_async(args=[str(auth.tenant_id), str(lead.id)], queue="scraping")
    return {"queued": True}
