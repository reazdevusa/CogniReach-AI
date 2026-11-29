"""AI Growth Engine — business-description analysis → ranked opportunities.

POST /analyze embeds the tenant's business description, semantic-matches
it against active marketplace sell listings and the shared
company_intelligence moat, then LLM-synthesizes ranked recommendations.
Runs inline by default; `?background=true` dispatches the Celery task for
heavy async use (the worker also re-runs this when a profile updates).
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import RecStatus, Tenant
from app.schemas import (
    CompanyIntelOut, EnrichIn, GrowthAnalyzeIn, RecommendationOut,
    RecommendationPage, RecommendationPatch,
)
from app.services import enrichment_service, growth_engine_service as growth

router = APIRouter(prefix="/growth", tags=["growth-engine"])


def _out(r) -> RecommendationOut:
    o = RecommendationOut.model_validate(r)
    o.status = r.status.value if hasattr(r.status, "value") else str(r.status)
    return o


# ------------------------------------------------------------ profile


@router.get("/profile")
async def get_profile(auth: AuthContext = Depends(get_auth),
                      db: AsyncSession = Depends(get_tenant_db)):
    tenant = await db.get(Tenant, auth.tenant_id)
    return {"business_description": (tenant.settings_json or {}).get(
        "business_description", "")}


# ------------------------------------------------------------ analysis


@router.post("/analyze")
async def analyze(body: GrowthAnalyzeIn,
                  background: bool = False,
                  auth: AuthContext = Depends(get_auth),
                  db: AsyncSession = Depends(get_tenant_db)):
    """Trigger business-profile analysis & matchmaking. Persists the
    description on the tenant profile, then generates recommendations."""
    tenant = await db.get(Tenant, auth.tenant_id)
    if tenant:
        sj = dict(tenant.settings_json or {})
        sj["business_description"] = body.business_description
        tenant.settings_json = sj
        await db.flush()

    if background:
        from app.workers.tasks import growth_analyze_task
        growth_analyze_task.delay(str(auth.tenant_id),
                                  body.business_description)
        await db.commit()
        return {"status": "queued"}

    recs = await growth.analyze_business(
        db, tenant_id=auth.tenant_id,
        business_description=body.business_description)
    await db.commit()
    return {"status": "done", "recommendations": [_out(r) for r in recs]}


@router.get("/recommendations", response_model=RecommendationPage)
async def recommendations(
        status: str | None = Query(default=None,
                                   pattern="^(new|saved|dismissed|connected)$"),
        page: int = Query(default=1, ge=1),
        per_page: int = Query(default=20, ge=1, le=100),
        auth: AuthContext = Depends(get_auth),
        db: AsyncSession = Depends(get_tenant_db)):
    rows, total = await growth.list_recommendations(
        db, tenant_id=auth.tenant_id,
        status=RecStatus(status) if status else None,
        page=page, per_page=per_page)
    return RecommendationPage(items=[_out(r) for r in rows], total=total)


@router.patch("/recommendations/{rec_id}", response_model=RecommendationOut)
async def patch_recommendation(rec_id: uuid.UUID, body: RecommendationPatch,
                               auth: AuthContext = Depends(get_auth),
                               db: AsyncSession = Depends(get_tenant_db)):
    rec = await growth.set_rec_status(db, tenant_id=auth.tenant_id,
                                      rec_id=rec_id,
                                      status=RecStatus(body.status))
    if not rec:
        raise HTTPException(404, "Recommendation not found")
    await db.commit()
    return _out(rec)


# ------------------------------------------------------------ enrichment


@router.post("/enrich", response_model=CompanyIntelOut)
async def enrich(body: EnrichIn,
                 auth: AuthContext = Depends(get_auth),
                 db: AsyncSession = Depends(get_tenant_db)):
    """Enrich a company domain into the shared intelligence moat (public
    web data — crawls the company's own site, extracts tech stack and a
    grounded LLM business summary, embeds it)."""
    row = await enrichment_service.enrich_domain(
        db, body.domain, force=body.force)
    if not row:
        raise HTTPException(422, "Domain yielded no usable public data")
    await db.commit()
    return CompanyIntelOut.model_validate(row)


@router.get("/companies")
async def company_moat(domain: str | None = None,
                       industry: str | None = None,
                       page: int = Query(default=1, ge=1),
                       per_page: int = Query(default=20, ge=1, le=100),
                       auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    from sqlalchemy import func
    from app.models import CompanyIntelligence
    base = select(CompanyIntelligence)
    if domain:
        base = base.where(CompanyIntelligence.domain == domain.strip().lower())
    if industry:
        base = base.where(CompanyIntelligence.industry.ilike(f"%{industry}%"))
    total = await db.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    rows = (await db.scalars(
        base.order_by(CompanyIntelligence.last_enriched_at.desc().nullslast())
            .offset((page - 1) * per_page).limit(per_page))).all()
    return {"items": [CompanyIntelOut.model_validate(r) for r in rows],
            "total": total}
