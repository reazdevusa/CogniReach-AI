"""Prospect Scout — agent-discovered, need-scored prospects + invitations.

Flow: POST /discover kicks off a scout sweep (celery). Discovered prospects
land in GET / with need scores + signal evidence. Users shortlist →
draft-invites (agent writes letters) → review/edit → send-invites promotes
them to real leads whose invites ride the normal dispatch machinery.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import (
    DiscoveredProspect, DiscoveryRun, Lead, ProspectStatus,
)
from app.schemas import (
    DiscoveryRunIn, DiscoveryRunOut, ProspectIdsIn, ProspectOut,
    ProspectPatch, ProspectStats, UrlAnalyzeIn, UrlAnalyzeOut,
)
from app.services import prospector

router = APIRouter(prefix="/prospects", tags=["prospect-scout"])


def _out(p: DiscoveredProspect, lead_status: str | None = None) -> ProspectOut:
    o = ProspectOut.model_validate(p)
    o.status = p.status.value if hasattr(p.status, "value") else str(p.status)
    o.lead_status = lead_status
    return o


# ---------------------------------------------------------------- runs


@router.post("/discover", response_model=DiscoveryRunOut, status_code=201)
async def start_discovery(body: DiscoveryRunIn,
                          auth: AuthContext = Depends(get_auth),
                          db: AsyncSession = Depends(get_tenant_db)):
    run = DiscoveryRun(
        tenant_id=auth.tenant_id, name=body.name,
        query_json=body.model_dump(exclude={"name"}), provider=body.provider,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    from app.workers.tasks import run_prospect_discovery
    run_prospect_discovery.apply_async(args=[str(run.id)], queue="scraping")
    return run


@router.get("/runs", response_model=list[DiscoveryRunOut])
async def list_runs(auth: AuthContext = Depends(get_auth),
                    db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(DiscoveryRun).where(DiscoveryRun.tenant_id == auth.tenant_id)
        .order_by(DiscoveryRun.created_at.desc()).limit(50)
    )
    return res.scalars().all()


@router.get("/stats", response_model=ProspectStats)
async def prospect_stats(auth: AuthContext = Depends(get_auth),
                         db: AsyncSession = Depends(get_tenant_db)):
    rows = (await db.execute(
        select(DiscoveredProspect.status, func.count())
        .where(DiscoveredProspect.tenant_id == auth.tenant_id)
        .group_by(DiscoveredProspect.status)
    )).all()
    by_status = {(s.value if hasattr(s, "value") else str(s)): c for s, c in rows}
    avg_need, avg_fit = (await db.execute(
        select(func.coalesce(func.avg(DiscoveredProspect.need_score), 0),
               func.coalesce(func.avg(DiscoveredProspect.fit_score), 0))
        .where(DiscoveredProspect.tenant_id == auth.tenant_id)
    )).one()
    runs = (await db.execute(
        select(func.count()).select_from(DiscoveryRun)
        .where(DiscoveryRun.tenant_id == auth.tenant_id)
    )).scalar_one()
    return ProspectStats(
        total=sum(by_status.values()),
        discovered=by_status.get("discovered", 0),
        shortlisted=by_status.get("shortlisted", 0),
        invite_drafted=by_status.get("invite_drafted", 0),
        invited=by_status.get("invited", 0),
        declined=by_status.get("declined", 0),
        avg_need_score=round(float(avg_need)),
        avg_fit_score=round(float(avg_fit)),
        runs=runs,
    )


@router.post("/analyze-url", response_model=UrlAnalyzeOut)
async def analyze_url(body: UrlAnalyzeIn, auth: AuthContext = Depends(get_auth)):
    """Fetch any app URL (localhost included — it's the user's own deployment)
    and derive the offer + buyer ICP. Falls back to the pasted notes when the
    page is unreachable, thin, or login-gated."""
    from app.services import url_analyzer
    res = await url_analyzer.analyze_target(body.url, body.extra_context)
    if res.profile is None:
        raise HTTPException(
            422 if res.reachable else 502,
            res.reason or "Couldn't derive a target profile from that URL.")
    p = res.profile
    return UrlAnalyzeOut(
        reachable=res.reachable, needs_manual=res.needs_manual, reason=res.reason,
        product_summary=p.product_summary, offer_context=p.offer_context,
        roles=p.roles, industries=p.industries, geographies=p.geographies,
        keywords=p.keywords, need_terms=p.need_terms,
    )


@router.get("/sources")
async def sources(auth: AuthContext = Depends(get_auth),
                  db: AsyncSession = Depends(get_tenant_db)):
    """Which discovery sources are usable right now — drives the launcher
    warning so runs can't be fired into an empty pipeline."""
    from app.config import settings
    from app.services.providers import configured_providers
    configured = sorted(await configured_providers(db, auth.tenant_id))
    licensed = bool(configured) or bool(settings.apify_api_token)
    return {
        "providers": configured,
        "apify": bool(settings.apify_api_token),
        "seed_domains": True,   # pasted target sites — free
        "web_search": True,     # autonomous public-web hunt — always available
        "licensed": licensed,
        "any": True,            # web_search means a run can never dead-end
    }


# ---------------------------------------------------------------- listing


@router.get("", response_model=list[ProspectOut])
async def list_prospects(
    auth: AuthContext = Depends(get_auth),
    db: AsyncSession = Depends(get_tenant_db),
    status: str | None = Query(None),
    run_id: uuid.UUID | None = Query(None),
    min_score: int = Query(0, ge=0, le=100),
    q: str | None = Query(None),
    limit: int = Query(500, ge=1, le=1000),
):
    stmt = (
        select(DiscoveredProspect, Lead.status)
        .outerjoin(Lead, DiscoveredProspect.lead_id == Lead.id)
        .where(DiscoveredProspect.tenant_id == auth.tenant_id,
               DiscoveredProspect.need_score >= min_score)
        .order_by(DiscoveredProspect.need_score.desc(),
                  DiscoveredProspect.created_at.desc())
        .limit(limit)
    )
    if status:
        stmt = stmt.where(DiscoveredProspect.status == status)
    if run_id:
        stmt = stmt.where(DiscoveredProspect.run_id == run_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            func.lower(func.coalesce(DiscoveredProspect.first_name, "") + " "
                       + func.coalesce(DiscoveredProspect.last_name, "") + " "
                       + func.coalesce(DiscoveredProspect.company_name, "") + " "
                       + func.coalesce(DiscoveredProspect.title, "")).like(like)
        )
    return [_out(p, (ls.value if hasattr(ls, "value") else ls)) for p, ls in
            (await db.execute(stmt)).all()]


async def _get_prospect(db: AsyncSession, tenant_id, prospect_id) -> DiscoveredProspect:
    res = await db.execute(
        select(DiscoveredProspect).where(
            DiscoveredProspect.id == prospect_id,
            DiscoveredProspect.tenant_id == tenant_id,
        )
    )
    p = res.scalar_one_or_none()
    if p is None:
        raise HTTPException(404, "Prospect not found")
    return p


async def _bulk(db: AsyncSession, tenant_id, ids: list[uuid.UUID]) -> list[DiscoveredProspect]:
    res = await db.execute(
        select(DiscoveredProspect).where(
            DiscoveredProspect.id.in_(ids),
            DiscoveredProspect.tenant_id == tenant_id,
        )
    )
    return res.scalars().all()


# ---------------------------------------------------------------- selection


@router.post("/shortlist")
async def shortlist(body: ProspectIdsIn, auth: AuthContext = Depends(get_auth),
                    db: AsyncSession = Depends(get_tenant_db)):
    prospects = [p for p in await _bulk(db, auth.tenant_id, body.prospect_ids)
                 if p.status == ProspectStatus.DISCOVERED]
    for p in prospects:
        p.status = ProspectStatus.SHORTLISTED
    await db.commit()
    return {"shortlisted": len(prospects)}


@router.post("/decline")
async def decline(body: ProspectIdsIn, auth: AuthContext = Depends(get_auth),
                  db: AsyncSession = Depends(get_tenant_db)):
    prospects = [p for p in await _bulk(db, auth.tenant_id, body.prospect_ids)
                 if p.status in (ProspectStatus.DISCOVERED, ProspectStatus.SHORTLISTED)]
    for p in prospects:
        p.status = ProspectStatus.DECLINED
    await db.commit()
    return {"declined": len(prospects)}


@router.post("/draft-invites")
async def draft_invites(body: ProspectIdsIn, auth: AuthContext = Depends(get_auth),
                        db: AsyncSession = Depends(get_tenant_db)):
    """Queue the scout agent to write invite letters for selected prospects."""
    eligible = [p for p in await _bulk(db, auth.tenant_id, body.prospect_ids)
                if p.status in (ProspectStatus.SHORTLISTED, ProspectStatus.DISCOVERED,
                                ProspectStatus.INVITE_DRAFTED)]
    if not eligible:
        raise HTTPException(400, "No eligible prospects — select discovered/shortlisted rows first")
    from app.workers.tasks import draft_prospect_invites
    draft_prospect_invites.apply_async(
        args=[str(auth.tenant_id), [str(p.id) for p in eligible]], queue="reasoning")
    return {"queued": len(eligible)}


@router.post("/send-invites")
async def send_invites(body: ProspectIdsIn, auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    """Promote prospects with drafted invites to real leads; the invite becomes
    an APPROVED cold-email pitch and the standard scheduler dispatches it
    (caps, mailbox rotation, suppression, unsubscribe, tracking all apply)."""
    from app.models import Tenant
    tenant = (await db.execute(
        select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    promoted = 0
    skipped = []
    for p in await _bulk(db, auth.tenant_id, body.prospect_ids):
        if p.status != ProspectStatus.INVITE_DRAFTED or not p.invite_body:
            skipped.append(str(p.id))
            continue
        if await prospector.promote_to_invite(db, tenant, p) is not None:
            promoted += 1
    await db.commit()
    return {"promoted": promoted, "skipped": skipped,
            "note": "Invites dispatch via the normal scheduler — they send within the next window."}


# ---------------------------------------------------------------- single-prospect ops


@router.get("/{prospect_id}", response_model=ProspectOut)
async def get_prospect(prospect_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    p = await _get_prospect(db, auth.tenant_id, prospect_id)
    lead_status = None
    if p.lead_id:
        ls = (await db.execute(select(Lead.status).where(Lead.id == p.lead_id))).scalar_one_or_none()
        lead_status = ls.value if hasattr(ls, "value") else ls
    return _out(p, lead_status)


@router.patch("/{prospect_id}", response_model=ProspectOut)
async def update_prospect(prospect_id: uuid.UUID, body: ProspectPatch,
                          auth: AuthContext = Depends(get_auth),
                          db: AsyncSession = Depends(get_tenant_db)):
    p = await _get_prospect(db, auth.tenant_id, prospect_id)
    if body.invite_subject is not None:
        p.invite_subject = body.invite_subject
    if body.invite_body is not None:
        p.invite_body = body.invite_body
    for field in ("first_name", "last_name", "title", "linkedin_url"):
        v = getattr(body, field)
        if v is not None:
            setattr(p, field, v.strip() or None)
    if body.corporate_email is not None:
        p.corporate_email = body.corporate_email.strip().lower() or None
    if body.phone is not None:
        p.phone = body.phone.strip() or None
    await db.commit()
    await db.refresh(p)
    return _out(p)


@router.post("/{prospect_id}/find-contact", response_model=ProspectOut)
async def find_contact(prospect_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    """On-demand contact hunt for one prospect. Fresh domain-cache hits
    (<7 days) return instantly — even the 'nothing published' outcome —
    otherwise the deep scan runs (~75s bound) and is stored. Always
    stamps contact_hunted_at so the outcome persists."""
    p = await _get_prospect(db, auth.tenant_id, prospect_id)
    domain = p.company_domain
    if not domain:
        raise HTTPException(422, "This prospect has no website to scan — add an email manually")
    from datetime import datetime, timezone
    leads = await prospector.scan_contacts_cached(db, auth.tenant_id, domain)
    p.contact_hunted_at = datetime.now(timezone.utc)
    with_email = [l for l in leads if l.corporate_email]
    with_li = [l for l in leads if l.linkedin_url]
    if not p.corporate_email and with_email:
        # prefer published person addresses > published generic > guesses
        generic = ("info@", "contact@", "support@", "hello@", "sales@",
                   "media@", "press@", "office@", "admin@", "team@")
        guessed = {l.corporate_email for l in with_email
                   if l.title == "Guessed email — verify before send"}
        personal = [l for l in with_email
                    if not l.corporate_email.startswith(generic)
                    and l.corporate_email not in guessed]
        published = [l for l in with_email if l.corporate_email not in guessed]
        pick = (personal or published or with_email)[0]
        p.corporate_email = pick.corporate_email
        if pick.title in ("Guessed email — verify before send",):
            p.title = pick.title
        if pick.first_name and not p.first_name:
            p.first_name = pick.first_name
        if pick.last_name and not p.last_name:
            p.last_name = pick.last_name
    if not p.linkedin_url and with_li:
        pick = with_li[0]
        p.linkedin_url = pick.linkedin_url
        if pick.first_name and not p.first_name:
            p.first_name = pick.first_name
        if pick.last_name and not p.last_name:
            p.last_name = pick.last_name
    if not p.phone:
        p.phone = next((l.phone for l in leads if l.phone), None)
    if p.title in (None, "", "Company contact") and (with_email or with_li):
        p.title = "Company contact"
    await db.commit()
    await db.refresh(p)
    return _out(p)


@router.delete("/{prospect_id}", status_code=204)
async def delete_prospect(prospect_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                          db: AsyncSession = Depends(get_tenant_db)):
    p = await _get_prospect(db, auth.tenant_id, prospect_id)
    await db.delete(p)
    await db.commit()


@router.post("/{prospect_id}/redraft")
async def redraft_invite(prospect_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                         db: AsyncSession = Depends(get_tenant_db)):
    p = await _get_prospect(db, auth.tenant_id, prospect_id)
    if p.status == ProspectStatus.INVITED:
        raise HTTPException(400, "Invite already sent — edit the lead's pitch instead")
    from app.workers.tasks import draft_prospect_invites
    draft_prospect_invites.apply_async(
        args=[str(auth.tenant_id), [str(p.id)]], queue="reasoning")
    return {"queued": 1}
