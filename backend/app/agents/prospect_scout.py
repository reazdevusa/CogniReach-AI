"""Agent 5 — Prospect Scout.

Two jobs:
  1. need_scoring — reads the heuristic signals detected by services/prospector
     and produces an LLM-refined need_score + plain-English reasoning.
  2. draft_invite — writes the personalized invitation letter for a shortlisted
     prospect, grounded ONLY in the detected need signals + company facts.

Both degrade gracefully: if the LLM is unavailable the caller keeps the
heuristic score / templated letter, so the feature never hard-blocks on
provider credits.
"""
from __future__ import annotations

import json

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import BaseAgent, timer
from app.agents.schemas import InviteOutput, NeedScoreOutput
from app.models import AgentName, DiscoveredProspect, Tenant
from app.services.llm import get_llm

SCORE_SYSTEM = """You are a B2B sales-intelligence analyst. Given a prospect's
identity and the NEED SIGNALS already detected about their company, judge how
likely they are to benefit from the OFFER described. Be skeptical — only high
scores for people with real, evidenced pain. Respond with strict JSON."""

INVITE_SYSTEM = """You are writing a personal business invitation letter on
behalf of the sender. The recipient was identified by an AI scout because
their company shows concrete signals that they need what is being offered.

Rules:
- Open with the single most relevant detected signal — be specific, cite it
  naturally ("saw you're hiring outbound reps" / "noticed your team still
  runs prospecting manually").
- Explain the offer in one or two sentences, framed around THEIR detected
  need — not a generic product pitch.
- Close with one low-pressure CTA (short call or reply).
- Peer-to-peer tone, zero hype, no emojis, no "I hope this finds you well".
- Max 170 words in body. Never invent facts beyond the supplied signals.
- Sign off as the sender name provided."""


class ProspectScoutAgent(BaseAgent):
    agent_name = AgentName.PROSPECT_SCOUT

    async def refine_score(
        self,
        session: AsyncSession,
        tenant: Tenant,
        prospect: DiscoveredProspect,
        offer_context: str,
    ) -> NeedScoreOutput:
        t0 = timer()
        user = (
            f"OFFER (what the sender sells):\n{offer_context or 'B2B outreach & sales automation'}\n\n"
            f"PROSPECT:\nName: {prospect.first_name or ''} {prospect.last_name or ''}\n"
            f"Title: {prospect.title}\nCompany: {prospect.company_name} ({prospect.company_domain})\n\n"
            f"DETECTED NEED SIGNALS:\n{json.dumps(prospect.need_signals)[:10000]}\n\n"
            f"HEURISTIC SCORES: need={prospect.need_score} fit={prospect.fit_score}\n"
            f"Adjust the need_score if the signals warrant it, and explain."
        )
        out = await get_llm().complete_json(SCORE_SYSTEM, user, NeedScoreOutput, max_tokens=600)
        await self.log(
            session, str(tenant.id),
            f"Scored {prospect.company_name or 'prospect'}: need {out.need_score}/100 — {out.top_signal or 'signals reviewed'}",
            meta={"elapsed_s": round(timer() - t0, 2), "signals": len(prospect.need_signals)},
        )
        return out

    async def draft_invite(
        self,
        session: AsyncSession,
        tenant: Tenant,
        prospect: DiscoveredProspect,
        offer_context: str,
    ) -> InviteOutput:
        t0 = timer()
        await self.log(
            session, str(tenant.id),
            f"Drafting invitation for {prospect.first_name or ''} @ {prospect.company_name or '?'}",
        )
        user = (
            f"SENDER: {tenant.company_name} team\n"
            f"OFFER:\n{offer_context or f'{tenant.company_name} — B2B outreach & sales automation'}\n\n"
            f"RECIPIENT:\nName: {prospect.first_name or 'there'} {prospect.last_name or ''}\n"
            f"Title: {prospect.title}\nCompany: {prospect.company_name}\n\n"
            f"THEIR DETECTED NEED SIGNALS (cite the strongest first):\n"
            f"{json.dumps(prospect.need_signals)[:10000]}\n\n"
            f"SCOUT REASONING: {prospect.need_reasoning or ''}"
        )
        out = await get_llm().complete_json(INVITE_SYSTEM, user, InviteOutput, max_tokens=900)
        await self.log(
            session, str(tenant.id),
            f"Invitation drafted for {prospect.company_name or 'prospect'}",
            level="success", meta={"elapsed_s": round(timer() - t0, 2)},
        )
        return out
