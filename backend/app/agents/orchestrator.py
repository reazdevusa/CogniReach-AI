"""Pipeline orchestrator: lead -> A1 ingest -> A2 gaps -> A3 pitch -> queue.

Multi-channel fallback: if LinkedIn dispatch fails or the lead never accepts,
the next sequence step falls back to cold email (sequence_json controls this).
"""
from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.gap_analyst import GapAnalystAgent
from app.agents.pitch_synth import PitchSynthesisAgent
from app.agents.profiler import ProfilerAgent
from app.config import settings
from app.core.caps import next_dispatch_time
from app.models import (
    Campaign, Channel, DispatchStatus, Lead, LeadIntelligence, LeadStatus,
    OutreachPitch, Tenant,
)
from app.services.credits import debit


async def enrich_and_pitch(session: AsyncSession, tenant: Tenant, lead: Lead) -> None:
    profiler = ProfilerAgent()
    analyst = GapAnalystAgent()
    synth = PitchSynthesisAgent()

    await debit(session, str(tenant.id), settings.credit_cost_enrichment, "enrichment", str(lead.id))

    intel = await profiler.run(session, str(tenant.id), lead)
    await analyst.run(session, str(tenant.id), lead, intel)
    await session.refresh(intel)

    res = await session.execute(select(Campaign).where(Campaign.id == lead.campaign_id))
    campaign = res.scalar_one()
    sequence = campaign.sequence_json.get("steps") or [
        {"channel": "linkedin_connect"}, {"channel": "cold_email", "fallback": True},
    ]
    first = sequence[0]
    channel = Channel(first.get("channel", "linkedin_connect"))
    await synth.run(session, tenant, lead, intel, channel, step=1)


async def schedule_next_step(session: AsyncSession, tenant: Tenant, lead: Lead, step: int, channel: Channel) -> OutreachPitch:
    """Queue the next sequence step with humanized delay — used for fallbacks."""
    res = await session.execute(
        select(OutreachPitch).where(OutreachPitch.lead_id == lead.id, OutreachPitch.step == step)
    )
    if res.scalar_one_or_none():
        raise RuntimeError(f"Step {step} already exists for lead {lead.id}")

    intel_res = await session.execute(
        select(LeadIntelligence).where(LeadIntelligence.lead_id == lead.id)
    )
    intel = intel_res.scalar_one()
    pitch = await PitchSynthesisAgent().run(session, tenant, lead, intel, channel, step=step)
    if pitch.dispatch_status == DispatchStatus.APPROVED:
        pitch.dispatch_status = DispatchStatus.SCHEDULED
        pitch.scheduled_for = next_dispatch_time()
        await session.execute(update(Lead).where(Lead.id == lead.id).values(status=LeadStatus.QUEUED))
    return pitch
