"""Agent 1 — Scraper & Profiler.

Ingests raw lead data (LinkedIn profile, domain tech footprint, news), chunks
it, embeds it, and stores vectors in the tenant's Qdrant collection. Persists
structured output to lead_intelligence.
"""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import BaseAgent, timer
from app.models import AgentName, Lead, LeadIntelligence, LeadStatus
from app.services.llm import get_llm
from app.services.scraper import DomainProfiler, NewsAgent, ProfileScraper
from app.services.vector_store import get_vector_store


def _chunks(text: str, size: int = 1200, overlap: int = 150) -> list[str]:
    if not text:
        return []
    out, i = [], 0
    while i < len(text):
        out.append(text[i:i + size])
        i += size - overlap
    return [c for c in out if c.strip()]


class ProfilerAgent(BaseAgent):
    agent_name = AgentName.PROFILER

    def __init__(self) -> None:
        self.profile_scraper = ProfileScraper()
        self.domain_profiler = DomainProfiler()
        self.news_agent = NewsAgent()

    async def run(self, session: AsyncSession, tenant_id: str, lead: Lead) -> LeadIntelligence:
        t0 = timer()
        await self.log(session, tenant_id, f"Ingesting profile + domain for {lead.company_name or lead.linkedin_url}",
                       lead_id=str(lead.id))
        await session.execute(update(Lead).where(Lead.id == lead.id).values(status=LeadStatus.SCRAPING))

        profile = await self.profile_scraper.scrape(lead.linkedin_url) if lead.linkedin_url else None
        domain = await self.domain_profiler.profile(lead.company_domain or "")
        news = await self.news_agent.scan(lead.company_name or "", lead.company_domain or "")

        raw = {
            "profile": profile.raw if profile else {},
            "profile_structured": {
                "full_name": profile.full_name if profile else "",
                "headline": profile.headline if profile else "",
                "summary": profile.summary if profile else "",
                "work_history": profile.work_history if profile else [],
                "skills": profile.skills if profile else [],
                "recent_posts": profile.recent_posts if profile else [],
            },
            "domain": {
                "title": domain.title, "description": domain.description,
                "services": domain.services, "tech_stack": domain.tech_stack,
            },
            "domain_text": domain.raw_text,
        }
        checksum = hashlib.sha256(json.dumps(raw, sort_keys=True, default=str).encode()).hexdigest()

        # ---- embed & store in vector DB ----
        corpus_parts = [
            domain.raw_text,
            json.dumps(raw["profile_structured"], default=str),
            " ".join(n.snippet for n in news),
        ]
        corpus = "\n".join(corpus_parts)
        chunks = _chunks(corpus)
        vector_ids: list[str] = []
        if chunks:
            vectors = await get_llm().embed(chunks)
            payloads = [{"text": c, "lead_id": str(lead.id), "doc_type": "lead_intel"} for c in chunks]
            vector_ids = await get_vector_store().upsert(tenant_id, vectors, payloads)

        res = await session.execute(select(LeadIntelligence).where(LeadIntelligence.lead_id == lead.id))
        intel = res.scalar_one_or_none()
        values = dict(
            scraped_raw_data=raw,
            tech_stack_json=domain.tech_stack,
            news_signals=[n.__dict__ for n in news],
            vector_ids=vector_ids,
            profile_checksum=checksum,
        )
        if intel is None:
            intel = LeadIntelligence(tenant_id=tenant_id, lead_id=lead.id, **values)
            session.add(intel)
        else:
            for k, v in values.items():
                setattr(intel, k, v)

        await session.execute(update(Lead).where(Lead.id == lead.id).values(status=LeadStatus.ENRICHED))
        await self.log(
            session, tenant_id,
            f"Enriched: {len(domain.tech_stack)} tech signals, {len(news)} news items, {len(vector_ids)} vectors",
            lead_id=str(lead.id), level="success",
            meta={"elapsed_s": round(timer() - t0, 2), "tech_stack": domain.tech_stack},
        )
        return intel
