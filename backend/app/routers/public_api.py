"""Public REST API — `X-API-Key` authenticated surface for programmatic access.

Mounted at /api/public/v1. Keys are `crk_…` secrets created in Settings → API
keys, stored sha256-hashed, scope-checked per endpoint.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ratelimit import rate_limit
from app.database import SessionFactory, tenant_db
from app.models import (
    ApiKey, Campaign, EventType, EngagementLog, Lead, ListingType,
    OutreachPitch,
)
from app.schemas import (
    CampaignOut, EnrichIn, GrowthAnalyzeIn, InquireIn, IntentSubmitIn,
    LeadIngestItem, LeadOut, ListingIn, UniversalExecuteIn,
)

router = APIRouter(tags=["public-api"])

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
# SDK/embed integrations authenticate with the branded header; either works.
_sdk_key_header = APIKeyHeader(name="X-CogniReach-API-Key", auto_error=False)


class ApiAuth:
    def __init__(self, tenant_id: uuid.UUID, scopes: list[str], key_id: uuid.UUID):
        self.tenant_id = tenant_id
        self.scopes = scopes
        self.key_id = key_id


async def get_api_auth(api_key: str | None = Security(_api_key_header),
                       sdk_key: str | None = Security(_sdk_key_header)) -> ApiAuth:
    api_key = api_key or sdk_key
    if not api_key:
        raise HTTPException(401, "Missing X-API-Key / X-CogniReach-API-Key header")
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()
    async with SessionFactory() as db:  # unscoped — key lookup precedes tenancy
        res = await db.execute(select(ApiKey).where(ApiKey.key_hash == key_hash))
        key = res.scalar_one_or_none()
        if key is None or not key.is_active:
            raise HTTPException(401, "Invalid or revoked API key")
        key.last_used_at = datetime.now(timezone.utc)
        await db.commit()
        return ApiAuth(key.tenant_id, list(key.scopes or []), key.id)


def need(scope: str):
    async def checker(auth: ApiAuth = Depends(get_api_auth)) -> ApiAuth:
        if scope not in auth.scopes and "*" not in auth.scopes:
            raise HTTPException(403, f"API key lacks scope '{scope}'")
        return auth
    return checker


@router.get("/v1/me")
async def api_me(auth: ApiAuth = Depends(get_api_auth)):
    return {"tenant_id": str(auth.tenant_id), "key_id": str(auth.key_id), "scopes": auth.scopes}


@router.get("/v1/leads", response_model=list[LeadOut])
async def api_list_leads(auth: ApiAuth = Depends(need("leads:read")),
                         campaign_id: uuid.UUID | None = None,
                         status: str | None = None, limit: int = 100, offset: int = 0):
    async with tenant_db(str(auth.tenant_id)) as db:
        q = select(Lead).where(Lead.tenant_id == auth.tenant_id)
        if campaign_id:
            q = q.where(Lead.campaign_id == campaign_id)
        if status:
            q = q.where(Lead.status == status)
        res = await db.execute(q.order_by(Lead.created_at.desc()).limit(min(limit, 500)).offset(offset))
        return [LeadOut.model_validate(l) for l in res.scalars()]


@router.post("/v1/leads", status_code=202)
async def api_create_lead(body: LeadIngestItem, campaign_id: uuid.UUID,
                          auth: ApiAuth = Depends(need("leads:write"))):
    from app.services import dedup
    async with tenant_db(str(auth.tenant_id)) as db:
        campaign = (await db.execute(
            select(Campaign).where(Campaign.id == campaign_id, Campaign.tenant_id == auth.tenant_id)
        )).scalar_one_or_none()
        if campaign is None:
            raise HTTPException(404, "Campaign not found")
        key = dedup.identity_key(body.corporate_email, body.linkedin_url)
        if await dedup.seen_recently(db, str(auth.tenant_id), key):
            return {"queued": False, "reason": "duplicate"}
        await dedup.register(db, str(auth.tenant_id), key)
        lead = Lead(
            tenant_id=auth.tenant_id, campaign_id=campaign_id,
            corporate_email=body.corporate_email, linkedin_url=body.linkedin_url,
            first_name=body.first_name, last_name=body.last_name,
            title=body.title, company_name=body.company_name,
            company_domain=body.company_domain, source="public_api",
        )
        db.add(lead)
        await db.commit()
        from app.workers.tasks import scrape_and_enrich
        scrape_and_enrich.apply_async(args=[str(auth.tenant_id), str(lead.id)], queue="scraping")
        return {"queued": True, "lead_id": str(lead.id)}


class VisitorIngestItem(BaseModel):
    """Website-visitor payload from a deanonymization provider (RB2B,
    Clearbit Reveal, Albacross…). Identity fields are all optional — a visit
    with only a company domain still becomes a company-level lead."""
    company_name: str | None = None
    company_domain: str | None = None
    corporate_email: EmailStr | None = None
    linkedin_url: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    title: str | None = None
    country: str | None = None
    page_url: str | None = None       # the page they visited
    visited_at: str | None = None
    visitor_id: str | None = None     # provider's stable anonymous-visitor id
    provider: str | None = None       # rb2b | clearbit | albacross | custom
    extra: dict | None = None         # anything else the provider sent


@router.post("/v1/visitors", status_code=202)
async def api_ingest_visitor(body: VisitorIngestItem, campaign_id: uuid.UUID,
                             auth: ApiAuth = Depends(need("leads:write"))):
    """Website-visitor → lead pipeline. Point the provider's webhook at Zapier/
    Make and forward here (or call directly). Suppression + 90-day dedup apply.
    """
    from app.services import dedup, suppression
    async with tenant_db(str(auth.tenant_id)) as db:
        campaign = (await db.execute(
            select(Campaign).where(Campaign.id == campaign_id, Campaign.tenant_id == auth.tenant_id)
        )).scalar_one_or_none()
        if campaign is None:
            raise HTTPException(404, "Campaign not found")
        if not (body.corporate_email or body.linkedin_url or body.company_domain or body.company_name):
            raise HTTPException(422, "Visitor payload must carry at least one identity field")
        if await suppression.is_suppressed(db, auth.tenant_id, body.corporate_email):
            return {"queued": False, "reason": "suppressed"}
        # Dedup basis, strongest identity first: person-level (email/LinkedIn),
        # then the provider's anonymous visitor id, then company domain so repeat
        # visits by the same firm within the dedup window don't stack up leads.
        if body.corporate_email or body.linkedin_url:
            key = dedup.identity_key(body.corporate_email, body.linkedin_url)
        else:
            import hashlib
            basis = (f"visitor:{body.visitor_id}" if body.visitor_id
                     else f"domain:{(body.company_domain or body.company_name or '').strip().lower()}")
            key = hashlib.sha256(basis.encode()).hexdigest()
        if await dedup.seen_recently(db, str(auth.tenant_id), key):
            return {"queued": False, "reason": "duplicate"}
        await dedup.register(db, str(auth.tenant_id), key)
        lead = Lead(
            tenant_id=auth.tenant_id, campaign_id=campaign_id,
            corporate_email=body.corporate_email, linkedin_url=body.linkedin_url,
            first_name=body.first_name, last_name=body.last_name,
            title=body.title, company_name=body.company_name or body.company_domain,
            company_domain=body.company_domain, country=body.country,
            source=f"visitor:{body.provider or 'api'}",
            custom_fields={
                "visitor_page": body.page_url, "visited_at": body.visited_at,
                "visitor_id": body.visitor_id,
                **(body.extra or {}),
            },
        )
        db.add(lead)
        await db.commit()
        from app.workers.tasks import scrape_and_enrich
        scrape_and_enrich.apply_async(args=[str(auth.tenant_id), str(lead.id)], queue="scraping")
        return {"queued": True, "lead_id": str(lead.id)}


@router.get("/v1/campaigns", response_model=list[CampaignOut])
async def api_list_campaigns(auth: ApiAuth = Depends(need("campaigns:read"))):
    async with tenant_db(str(auth.tenant_id)) as db:
        res = await db.execute(
            select(Campaign, func.count(Lead.id))
            .outerjoin(Lead, Lead.campaign_id == Campaign.id)
            .where(Campaign.tenant_id == auth.tenant_id)
            .group_by(Campaign.id).order_by(Campaign.created_at.desc())
        )
        out = []
        for campaign, count in res.all():
            c = CampaignOut.model_validate(campaign)
            c.lead_count = count
            out.append(c)
        return out


@router.get("/v1/stats")
async def api_stats(auth: ApiAuth = Depends(need("stats:read"))):
    async with tenant_db(str(auth.tenant_id)) as db:
        sent = (await db.execute(
            select(func.count()).select_from(EngagementLog).where(
                EngagementLog.tenant_id == auth.tenant_id,
                EngagementLog.event_type == EventType.SENT,
            )
        )).scalar_one()
        replied = (await db.execute(
            select(func.count()).select_from(EngagementLog).where(
                EngagementLog.tenant_id == auth.tenant_id,
                EngagementLog.event_type == EventType.REPLIED,
            )
        )).scalar_one()
        leads = (await db.execute(
            select(func.count()).select_from(Lead).where(Lead.tenant_id == auth.tenant_id)
        )).scalar_one()
        return {"leads": leads, "sent": sent, "replied": replied,
                "reply_rate": round(replied / sent, 4) if sent else 0.0}


# ------------------------------------------------------------ marketplace
# Pluggable SDK surface — third-party apps embed the marketplace & growth
# engine via these endpoints using X-CogniReach-API-Key (or X-API-Key).
# Scopes: marketplace:read / marketplace:write / growth:read / growth:write.


@router.post("/v1/marketplace/listings", status_code=201)
async def api_create_listing(body: ListingIn,
                             auth: ApiAuth = Depends(need("marketplace:write")),
    _rl=Depends(rate_limit("public_api_write", 60, 60))):
    from app.services import marketplace_service as svc
    async with tenant_db(str(auth.tenant_id)) as db:
        listing = await svc.create_listing(
            db, tenant_id=auth.tenant_id, user_id=None,
            listing_type=ListingType(body.listing_type),
            title=body.title, description=body.description,
            category=body.category, pricing_model=body.pricing_model,
            target_icp=body.target_icp, company_name=body.company_name,
            company_domain=body.company_domain)
        await db.commit()
        return {"listing_id": str(listing.id), "status": listing.status.value}


@router.get("/v1/marketplace/listings")
async def api_list_listings(type: str | None = None, q: str | None = None,
                            page: int = 1, per_page: int = 20,
                            auth: ApiAuth = Depends(need("marketplace:read"))):
    from app.services import marketplace_service as svc
    async with tenant_db(str(auth.tenant_id)) as db:
        rows, scores, total = await svc.list_listings(
            db, tenant_id=auth.tenant_id,
            listing_type=ListingType(type) if type in ("sell", "buy") else None,
            query=q, page=page, per_page=min(per_page, 100))
        return {"items": [{
            "id": str(r.id), "type": r.listing_type.value,
            "title": r.title, "category": r.category,
            "description": r.description, "pricing_model": r.pricing_model,
            "company_name": r.company_name, "company_domain": r.company_domain,
            "status": r.status.value, "score": s,
        } for r, s in zip(rows, scores)], "total": total, "page": page}


@router.get("/v1/marketplace/matches/{listing_id}")
async def api_matches(listing_id: uuid.UUID,
                      auth: ApiAuth = Depends(need("marketplace:read"))):
    from app.services import marketplace_service as svc
    async with tenant_db(str(auth.tenant_id)) as db:
        result = await svc.find_matches(db, tenant_id=auth.tenant_id,
                                        listing_id=listing_id)
        if not result:
            raise HTTPException(404, "Listing not found")
        _, matches = result
        return {"matches": [{
            "id": str(m.id), "type": m.listing_type.value, "title": m.title,
            "company_name": m.company_name, "company_domain": m.company_domain,
            "score": s,
        } for m, s in matches]}


@router.post("/v1/marketplace/inquire", status_code=201)
async def api_inquire(body: InquireIn,
                      auth: ApiAuth = Depends(need("marketplace:write")),
    _rl=Depends(rate_limit("public_api_write", 60, 60))):
    from app.services import marketplace_service as svc
    async with tenant_db(str(auth.tenant_id)) as db:
        deal = await svc.inquire(db, tenant_id=auth.tenant_id,
                                 user_id=None,
                                 listing_id=body.listing_id,
                                 message=body.message)
        if not deal:
            raise HTTPException(400, "Listing unavailable or is your own")
        await db.commit()
        return {"deal_id": str(deal.id), "status": deal.status.value}


@router.post("/v1/growth/analyze")
async def api_growth_analyze(body: GrowthAnalyzeIn,
                             auth: ApiAuth = Depends(need("growth:write")),
    _rl=Depends(rate_limit("public_api_write", 60, 60))):
    from app.workers.tasks import growth_analyze_task
    growth_analyze_task.delay(str(auth.tenant_id), body.business_description)
    return {"status": "queued"}


@router.get("/v1/growth/recommendations")
async def api_growth_recs(page: int = 1, per_page: int = 20,
                          auth: ApiAuth = Depends(need("growth:read"))):
    from app.services import growth_engine_service as growth
    async with tenant_db(str(auth.tenant_id)) as db:
        rows, total = await growth.list_recommendations(
            db, tenant_id=auth.tenant_id, page=page,
            per_page=min(per_page, 100))
        return {"items": [{
            "id": str(r.id), "match_score": r.match_score,
            "target_name": r.target_name, "target_domain": r.target_domain,
            "reason": r.match_reason, "action": r.recommended_action,
            "pitch": r.suggested_pitch, "status": r.status.value,
        } for r in rows], "total": total}


@router.post("/v1/growth/enrich", status_code=202)
async def api_enrich(body: EnrichIn,
                     auth: ApiAuth = Depends(need("growth:write")),
    _rl=Depends(rate_limit("public_api_write", 60, 60))):
    from app.workers.tasks import enrich_company_task
    enrich_company_task.delay(body.domain, body.force)
    return {"status": "queued", "domain": body.domain}


# ------------------------------------------------------------ intent
# NL intent orchestration via X-CogniReach-API-Key. Scopes: intent:write/read.


@router.post("/v1/intent/submit", status_code=201)
async def api_intent_submit(body: IntentSubmitIn,
                            auth: ApiAuth = Depends(need("intent:write")),
    _rl=Depends(rate_limit("public_api_write", 60, 60))):
    from app.models import IntentPrompt
    async with tenant_db(str(auth.tenant_id)) as db:
        prompt = IntentPrompt(tenant_id=auth.tenant_id, user_id=None,
                              raw_prompt=body.raw_prompt.strip(),
                              status="processing", progress_events=[])
        db.add(prompt)
        await db.commit()
        from app.workers.tasks import run_intent_orchestration
        run_intent_orchestration.delay(str(prompt.id), str(auth.tenant_id))
        return {"prompt_id": str(prompt.id), "status": "processing"}


@router.get("/v1/intent/{prompt_id}/matches")
async def api_intent_matches(prompt_id: uuid.UUID,
                             auth: ApiAuth = Depends(need("intent:read"))):
    from app.models import IntentMatchResult, IntentPrompt
    async with tenant_db(str(auth.tenant_id)) as db:
        p = await db.scalar(select(IntentPrompt).where(
            IntentPrompt.id == prompt_id,
            IntentPrompt.tenant_id == auth.tenant_id))
        if not p:
            raise HTTPException(404, "Prompt not found")
        rows = (await db.scalars(select(IntentMatchResult).where(
            IntentMatchResult.prompt_id == prompt_id)
            .order_by(IntentMatchResult.match_score.desc()))).all()
        return {
            "status": p.status,
            "classified_intent": p.classified_intent,
            "extracted_parameters": p.extracted_parameters,
            "matches": [{
                "id": str(r.id), "type": r.matched_entity_type,
                "data": r.matched_entity_data, "score": r.match_score,
                "reasoning": r.match_reasoning,
                "action": r.recommended_action,
            } for r in rows],
        }


# ------------------------------------------------------------ universal
# Full autonomous engine via X-CogniReach-API-Key. Scopes:
# universal:write / universal:read.


@router.post("/v1/universal/execute", status_code=201)
async def api_universal_execute(body: UniversalExecuteIn,
                                auth: ApiAuth = Depends(need("universal:write")),
    _rl=Depends(rate_limit("public_api_write", 60, 60))):
    from app.models import IntentPrompt, Tenant
    async with tenant_db(str(auth.tenant_id)) as db:
        if body.calendar_token:
            from app.services import calendar_service
            tenant = await db.get(Tenant, auth.tenant_id)
            if tenant:
                await calendar_service.save_calendar_token(
                    db, tenant, body.calendar_token)
        prompt = IntentPrompt(tenant_id=auth.tenant_id, user_id=None,
                              raw_prompt=body.prompt.strip(),
                              status="processing", progress_events=[])
        db.add(prompt)
        await db.commit()
        from app.workers.tasks import run_universal_execution
        run_universal_execution.delay(
            str(prompt.id), str(auth.tenant_id),
            project_url=body.project_url, source_app_id=body.source_app_id)
        return {"task_id": str(prompt.id), "status": "processing"}


@router.get("/v1/universal/{task_id}/matches")
async def api_universal_matches(task_id: uuid.UUID,
                                auth: ApiAuth = Depends(need("universal:read"))):
    from app.models import IntentPrompt, TargetMatch
    async with tenant_db(str(auth.tenant_id)) as db:
        p = await db.scalar(select(IntentPrompt).where(
            IntentPrompt.id == task_id,
            IntentPrompt.tenant_id == auth.tenant_id))
        if not p:
            raise HTTPException(404, "Task not found")
        rows = (await db.scalars(select(TargetMatch).where(
            TargetMatch.prompt_id == task_id)
            .order_by(TargetMatch.match_score.desc()))).all()
        return {
            "status": p.status,
            "classified_intent": p.classified_intent,
            "extracted_parameters": p.extracted_parameters,
            "events": p.progress_events or [],
            "matches": [{
                "id": str(m.id), "entity_type": m.entity_type,
                "name": m.entity_name, "email": m.entity_email,
                "domain": m.entity_domain, "score": m.match_score,
                "reasoning": m.reasoning, "pitch": m.pitch_text,
                "outreach_status": m.outreach_status,
            } for m in rows],
        }
