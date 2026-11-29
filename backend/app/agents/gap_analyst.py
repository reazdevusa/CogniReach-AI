"""Agent 2 — Bottleneck & Gap Identifier.

Analyzes the enriched profile to detect missing AI workflows, technical gaps,
and operational inefficiencies. Hallucination control: every finding must cite
VERBATIM excerpts from the scraped corpus; `verify_citations` strips any claim
whose evidence is not present in the source text. Findings with zero surviving
evidence are discarded entirely.
"""
from __future__ import annotations

import json

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import BaseAgent, timer, verify_citations
from app.agents.schemas import GapAnalysisResult
from app.models import AgentName, Lead, LeadIntelligence, LeadStatus
from app.services.llm import get_llm

SYSTEM = """You are a senior AI-transformation analyst auditing a B2B prospect.
Identify concrete gaps ONLY from the provided evidence. Rules:
- NEVER invent facts. Every gap MUST cite verbatim source_excerpt(s) copied
  exactly from the supplied data.
- If the data does not support a gap, do not report it.
- Prefer: missing AI/automation workflows, manual processes implied by job
  postings or stack, legacy tech without modern equivalents, data silos,
  missing observability/analytics, absent self-serve or API surface.
- quantified_impact must be conservative and hedged when exact numbers are
  unavailable (e.g. "likely hours/week of manual work")."""


class GapAnalystAgent(BaseAgent):
    agent_name = AgentName.GAP_ANALYST

    async def run(self, session: AsyncSession, tenant_id: str, lead: Lead, intel: LeadIntelligence) -> list[dict]:
        t0 = timer()
        await self.log(session, tenant_id, "Analyzing scraped intelligence for gaps & bottlenecks",
                       lead_id=str(lead.id))

        corpus = json.dumps(intel.scraped_raw_data, default=str)[:60_000]
        user = (
            f"TARGET\nRole: {lead.title}\nCompany: {lead.company_name}\nDomain: {lead.company_domain}\n\n"
            f"TECH STACK DETECTED: {json.dumps(intel.tech_stack_json)}\n\n"
            f"NEWS SIGNALS: {json.dumps(intel.news_signals)[:8000]}\n\n"
            f"SCRAPED CORPUS (cite excerpts from this only):\n{corpus}"
        )
        result = await get_llm().complete_json(SYSTEM, user, GapAnalysisResult)

        verified: list[dict] = []
        dropped = 0
        for gap in result.gaps:
            survivors = verify_citations(corpus, [e.source_excerpt for e in gap.evidence])
            if not survivors:
                dropped += 1
                continue
            g = gap.model_dump()
            g["evidence"] = [e.model_dump() for e in gap.evidence if e.source_excerpt in survivors]
            g["verified"] = True
            verified.append(g)

        intel.identified_gaps = verified
        await session.execute(update(Lead).where(Lead.id == lead.id).values(status=LeadStatus.ANALYZED))
        await self.log(
            session, tenant_id,
            f"Gap analysis complete: {len(verified)} verified findings ({dropped} rejected — no source evidence)",
            lead_id=str(lead.id), level="success",
            meta={"elapsed_s": round(timer() - t0, 2), "gap_types": [g["gap_type"] for g in verified]},
        )
        return verified
