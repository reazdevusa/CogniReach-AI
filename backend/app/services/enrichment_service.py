"""Company intelligence enrichment — the shared data moat.

Given a domain, crawls its public website (same guarded pipeline the
prospect scanner uses — robots-aware, anti-bot handling), extracts tech
stack and services, asks the LLM for a grounded business summary +
industry + employee-band estimate, embeds the summary, and upserts a
`company_intelligence` row keyed on domain. Rows are shared across tenants
(public data, not tenant data) and refreshed when stale.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CompanyIntelligence
from app.services.llm import get_llm
from app.services.marketplace_service import embed_text
from app.services.scraper import DomainProfiler

log = logging.getLogger(__name__)

ENRICH_TTL_DAYS = 14


async def enrich_domain(
    session: AsyncSession, domain: str, *, force: bool = False,
) -> CompanyIntelligence | None:
    """Enrich one domain into company_intelligence; returns the row or None
    when the domain yields nothing usable. Skips fresh rows unless forced."""
    domain = (domain or "").strip().lower()
    if not domain:
        return None

    row = await session.scalar(
        select(CompanyIntelligence).where(CompanyIntelligence.domain == domain))
    if (row and not force and row.last_enriched_at and
            row.last_enriched_at >
            datetime.now(timezone.utc) - timedelta(days=ENRICH_TTL_DAYS)):
        return row   # fresh enough

    profile = await DomainProfiler().profile(domain)
    if not profile.raw_text and not profile.description:
        log.info("enrichment: %s yielded no usable public data", domain)
        return row   # keep stale row if one exists

    fields = await _summarize(domain, profile)
    summary = fields.get("business_summary") or profile.description or ""

    embed_source = "\n".join(filter(None, [
        fields.get("company_name") or profile.title or domain,
        fields.get("industry") or "",
        summary,
        "Services: " + ", ".join(profile.services[:8]) if profile.services else "",
    ]))

    if not row:
        row = CompanyIntelligence(domain=domain)
        session.add(row)
    row.company_name = fields.get("company_name") or profile.title or domain
    row.industry = fields.get("industry")
    row.employee_count = fields.get("employee_count")
    row.tech_stack = profile.tech_stack or []
    row.scraped_raw_text = profile.raw_text[:20000] if profile.raw_text else None
    row.business_summary = summary[:4000] if summary else None
    row.summary_embedding = await embed_text(embed_source)
    row.last_enriched_at = datetime.now(timezone.utc)
    await session.flush()
    log.info("enrichment: %s → %s (%s)", domain, row.company_name, row.industry)
    return row


class _CompanyFields(BaseModel):
    company_name: str | None = None
    industry: str | None = None
    employee_count: int | None = None
    business_summary: str | None = None


async def _summarize(domain: str, profile) -> dict:
    """LLM-extract structured company fields from the crawled profile.
    Grounded — only the scraped text is provided; missing facts stay None."""
    context = (profile.raw_text or profile.description or "")[:6000]
    if not context:
        return {}
    prompt = f"""Extract structured company data from this public website text for {domain}.

Website text:
{context}

Fill the schema from the text: company_name = official company name;
industry = primary industry (max 5 words); employee_count = integer
headcount only if stated or clearly implied; business_summary = 2-3
sentence factual summary of what the company does, who it serves, and its
core offerings. Only report what the text supports — null otherwise."""
    try:
        data = await get_llm().complete_json(
            system="You extract structured company data from website text.",
            user=prompt, schema=_CompanyFields)
        return data.model_dump()
    except Exception as e:
        log.warning("enrichment summarize failed for %s: %s", domain, e)
        return {}
