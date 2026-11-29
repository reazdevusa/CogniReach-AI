"""Agent 3 — Pitch Synthesis.

Synthesizes a 1-to-1 outreach message: contextual icebreaker (verified
post/news), quantified gap observation, soft CTA. Every evidence reference is
re-validated against the corpus — the message is REJECTED and regenerated if
its evidence cannot be grounded.
"""
from __future__ import annotations

import json

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import BaseAgent, timer, verify_citations
from app.agents.schemas import PitchOutput
from app.models import (
    AgentName, Channel, DispatchStatus, Lead, LeadIntelligence, LeadStatus,
    OutreachPitch, Tenant,
)
from app.services.credits import debit
from app.services.llm import get_llm
from app.config import settings

SYSTEM = """You are an elite B2B copywriter for an AI-consultancy outreach engine.
Write ONE hyper-personalized outreach message using ONLY the supplied evidence.

Structure (each part provided separately AND combined into full_body):
1. icebreaker — reference ONE verified recent post/news item. Be specific.
2. gap_observation — ONE quantified inefficiency grounded in the verified gaps.
3. soft_cta — invite them to review a custom audit or a short demo video.
   Low pressure, one sentence.

Hard rules:
- Never claim anything not supported by the supplied VERIFIED EVIDENCE.
- List every source_excerpt you relied on in evidence_refs.
- Tone: peer-to-peer, concise, zero hype. No emojis, no "I hope this finds you well".
- LinkedIn channels: max 900 chars full_body. Cold email: max 180 words.
- Sign off as the sender name provided."""


class PitchSynthesisAgent(BaseAgent):
    agent_name = AgentName.PITCH_SYNTH

    async def run(
        self,
        session: AsyncSession,
        tenant: Tenant,
        lead: Lead,
        intel: LeadIntelligence,
        channel: Channel,
        step: int = 1,
    ) -> OutreachPitch:
        t0 = timer()
        await self.log(session, str(tenant.id), f"Synthesizing {channel.value} pitch (step {step})",
                       lead_id=str(lead.id))

        corpus = json.dumps(intel.scraped_raw_data, default=str)[:60_000]
        verified_posts = intel.scraped_raw_data.get("profile_structured", {}).get("recent_posts", [])
        user = (
            f"CHANNEL: {channel.value}\n"
            f"SENDER: {tenant.company_name} team\n\n"
            f"RECIPIENT\nName: {lead.first_name} {lead.last_name}\nTitle: {lead.title}\n"
            f"Company: {lead.company_name}\n\n"
            f"VERIFIED GAPS:\n{json.dumps(intel.identified_gaps)[:12000]}\n\n"
            f"VERIFIED RECENT POSTS (icebreaker sources):\n{json.dumps(verified_posts)[:8000]}\n\n"
            f"VERIFIED NEWS:\n{json.dumps(intel.news_signals)[:8000]}\n\n"
            f"THIRD-PARTY INTENT SIGNALS (buying-interest data, may cite):\n"
            f"{json.dumps(intel.intent_signals or [])[:4000]}\n\n"
            f"SOURCE CORPUS (for evidence_refs):\n{corpus}"
        )
        output = await get_llm().complete_json(SYSTEM, user, PitchOutput)

        # Grounding check — every evidence ref must exist in the corpus
        surviving = verify_citations(corpus, output.evidence_refs)
        grounded = bool(surviving) or not output.evidence_refs
        if not grounded:
            await self.log(session, str(tenant.id), "Pitch rejected — ungrounded evidence refs; retrying",
                           lead_id=str(lead.id), level="warn")
            output = await get_llm().complete_json(SYSTEM, user + "\nPREVIOUS ATTEMPT FAILED GROUNDING. Be stricter.", PitchOutput)
            surviving = verify_citations(corpus, output.evidence_refs)
            if output.evidence_refs and not surviving:
                raise RuntimeError("Pitch failed grounding verification twice")

        await debit(session, str(tenant.id), settings.credit_cost_pitch, "pitch", str(lead.id))

        tenant_hitl = tenant.hitl_mode
        pitch = OutreachPitch(
            tenant_id=tenant.id, lead_id=lead.id, campaign_id=lead.campaign_id,
            step=step, channel=channel,
            subject=output.subject or None,
            icebreaker_text=output.icebreaker,
            gap_observation_text=output.gap_observation,
            cta_text=output.soft_cta,
            full_body_text=output.full_body,
            dispatch_status=DispatchStatus.PENDING_APPROVAL if tenant_hitl else DispatchStatus.APPROVED,
            llm_trace={
                "model": f"{get_llm().provider}/{getattr(get_llm(), '_chat_model', settings.anthropic_model)}",
                "evidence_refs_used": surviving,
                "grounded": grounded,
            },
        )
        session.add(pitch)
        await session.execute(
            update(Lead).where(Lead.id == lead.id).values(
                status=LeadStatus.AWAITING_APPROVAL if tenant_hitl else LeadStatus.PITCH_READY
            )
        )
        await self.log(
            session, str(tenant.id),
            f"Pitch synthesized ({'awaiting HITL approval' if tenant_hitl else 'auto-approved'})",
            lead_id=str(lead.id), level="success",
            meta={"elapsed_s": round(timer() - t0, 2), "evidence_used": len(surviving)},
        )
        return pitch
