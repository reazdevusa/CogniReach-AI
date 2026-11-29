"""AI Growth Engine — turns a tenant's business description into ranked,
actionable business-development opportunities.

Flow (runs in a Celery task):
  1. embed the tenant's business description
  2. cosine-rank it against every active SELL listing on the marketplace
     and every enriched company_intelligence row
  3. ask the LLM to synthesize step-by-step recommendations for the top
     candidates — grounded in each target's real metadata
  4. upsert growth_recommendations rows (deduped per target)
"""
from __future__ import annotations

import logging
import uuid

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CompanyIntelligence, GrowthRecommendation, ListingStatus, ListingType,
    MarketplaceListing, RecStatus,
)
from app.services.llm import get_llm
from app.services.marketplace_service import cosine, embed_text

log = logging.getLogger(__name__)

TOP_CANDIDATES = 8
REC_CANDIDATE_LIMIT = 500


async def analyze_business(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    business_description: str,
) -> list[GrowthRecommendation]:
    """Full analysis → persisted recommendations. Returns the ranked rows."""
    desc = (business_description or "").strip()
    if not desc:
        return []
    dvec = await embed_text(desc)
    if not dvec:
        log.warning("growth: no embedding for tenant %s", tenant_id)
        return []

    candidates = await _rank_candidates(session, tenant_id, dvec)
    if not candidates:
        return []

    synth = await _synthesize(desc, candidates)
    by_target = {s.get("target"): s for s in synth if s.get("target")}

    recs: list[GrowthRecommendation] = []
    for cand in candidates[:TOP_CANDIDATES]:
        name = cand["name"]
        advice = by_target.get(name) or {}
        # blend vector score with the LLM's judgement when present
        score = cand["score"]
        if isinstance(advice.get("score"), (int, float)):
            score = round(0.5 * score + 0.5 * min(100, max(0, advice["score"])), 1)

        rec = await _upsert_rec(
            session, tenant_id=tenant_id,
            intel_id=cand.get("intel_id"), listing_id=cand.get("listing_id"),
            name=name, domain=cand.get("domain"),
            score=score,
            reason=advice.get("reason") or cand.get("fallback_reason"),
            action=advice.get("action"),
            pitch=advice.get("pitch"),
        )
        if rec:
            recs.append(rec)

    recs.sort(key=lambda r: r.match_score, reverse=True)
    log.info("growth: %d recommendations for tenant %s", len(recs), tenant_id)
    return recs


async def _rank_candidates(
    session: AsyncSession, tenant_id: uuid.UUID, dvec: list[float],
) -> list[dict]:
    """Cosine-rank the description against sell listings + company intel."""
    cands: list[dict] = []

    listings = (await session.scalars(select(MarketplaceListing).where(
        MarketplaceListing.listing_type == ListingType.SELL,
        MarketplaceListing.status == ListingStatus.ACTIVE,
        MarketplaceListing.tenant_id != tenant_id,   # don't recommend own listings
    ).limit(REC_CANDIDATE_LIMIT))).all()
    for l in listings:
        s = cosine(dvec, l.embedding)
        if s > 0.2:
            cands.append({
                "kind": "marketplace listing", "name": l.company_name or l.title,
                "domain": l.company_domain, "listing_id": l.id,
                "intel_id": None, "score": round(s * 100, 1),
                "context": f"{l.title} — {l.description[:300]}",
                "fallback_reason": "Their marketplace offering aligns with "
                                   "your business profile.",
            })

    intel = (await session.scalars(select(CompanyIntelligence).where(
        CompanyIntelligence.summary_embedding.isnot(None),
    ).limit(REC_CANDIDATE_LIMIT))).all()
    for c in intel:
        s = cosine(dvec, c.summary_embedding)
        if s > 0.2:
            cands.append({
                "kind": "company", "name": c.company_name or c.domain,
                "domain": c.domain, "listing_id": None, "intel_id": c.id,
                "score": round(s * 100, 1),
                "context": (c.business_summary or "")[:300],
                "fallback_reason": "Their business profile is semantically "
                                   "similar to yours — potential partner or "
                                   "customer.",
            })

    cands.sort(key=lambda c: c["score"], reverse=True)
    # de-dup by domain so a company doesn't appear as both a listing + intel row
    seen: set[str] = set()
    out = []
    for c in cands:
        key = (c.get("domain") or c["name"] or "").lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out[:TOP_CANDIDATES]


class _RecItem(BaseModel):
    target: str
    score: float
    reason: str | None = None
    action: str | None = None
    pitch: str | None = None


class _RecBatch(BaseModel):
    recommendations: list[_RecItem]


async def _synthesize(desc: str, candidates: list[dict]) -> list[dict]:
    """LLM writes the recommendation text for the top candidates, grounded
    in each candidate's real context."""
    lines = [
        f"{i+1}. {c['name']} ({c['kind']}, domain: {c.get('domain') or 'n/a'}, "
        f"vector match {c['score']}%)\n   {c['context']}"
        for i, c in enumerate(candidates)
    ]
    prompt = f"""A company's business description:

\"\"\"{desc[:1500]}\"\"\"

Potential business-development targets (ranked by semantic similarity):

{chr(10).join(lines)}

For EACH target produce one recommendation:
  "target" — the exact company name as listed above
  "score" — real business-fit relevance 0-100 (not just text similarity)
  "reason" — 1-2 sentences: the concrete business reason this is an opportunity
  "action" — one clear next step (e.g. "Inquire on their marketplace
             listing", "Propose a partnership")
  "pitch" — a 2-3 sentence opening pitch the tenant could send
Fill the "recommendations" array best-first."""
    try:
        data = await get_llm().complete_json(
            system="You are a B2B business-development strategist. Grounded, "
                   "specific, no fluff.",
            user=prompt, schema=_RecBatch)
        return [r.model_dump() for r in data.recommendations]
    except Exception as e:
        log.warning("growth synthesize failed: %s", e)
        return []


async def _upsert_rec(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    intel_id: uuid.UUID | None, listing_id: uuid.UUID | None,
    name: str | None, domain: str | None, score: float,
    reason: str | None, action: str | None, pitch: str | None,
) -> GrowthRecommendation:
    """One rec per (tenant, target) — re-analysis refreshes the score and
    copy instead of duplicating the row."""
    q = select(GrowthRecommendation).where(
        GrowthRecommendation.tenant_id == tenant_id)
    if intel_id:
        q = q.where(GrowthRecommendation.target_intel_id == intel_id)
    else:
        q = q.where(GrowthRecommendation.listing_id == listing_id)
    rec = await session.scalar(q)
    if rec and rec.status == RecStatus.DISMISSED:
        return None   # don't resurrect dismissed targets
    if not rec:
        rec = GrowthRecommendation(tenant_id=tenant_id,
                                   target_intel_id=intel_id,
                                   listing_id=listing_id)
        session.add(rec)
    rec.match_score = score
    rec.match_reason = reason
    rec.recommended_action = action
    rec.suggested_pitch = pitch
    rec.target_name = name
    rec.target_domain = domain
    await session.flush()
    return rec


async def list_recommendations(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    status: RecStatus | None = None, page: int = 1, per_page: int = 20,
) -> tuple[list[GrowthRecommendation], int]:
    from sqlalchemy import func
    base = select(GrowthRecommendation).where(
        GrowthRecommendation.tenant_id == tenant_id)
    if status:
        base = base.where(GrowthRecommendation.status == status)
    else:
        base = base.where(GrowthRecommendation.status != RecStatus.DISMISSED)
    total = await session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    rows = (await session.scalars(
        base.order_by(GrowthRecommendation.match_score.desc())
            .offset((page - 1) * per_page).limit(per_page))).all()
    return list(rows), total


async def set_rec_status(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    rec_id: uuid.UUID, status: RecStatus,
) -> GrowthRecommendation | None:
    rec = await session.scalar(select(GrowthRecommendation).where(
        GrowthRecommendation.id == rec_id,
        GrowthRecommendation.tenant_id == tenant_id))
    if not rec:
        return None
    rec.status = status
    await session.flush()
    return rec
