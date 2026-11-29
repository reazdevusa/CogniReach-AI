"""Multi-step sequence engine.

`campaign.sequence_json.steps` drives progression:

    [{"channel": "cold_email", "delay_days": 0},
     {"channel": "cold_email", "delay_days": 3},
     {"channel": "linkedin_connect", "delay_days": 5},
     {"channel": "cold_email", "delay_days": 9, "fallback": true}]

- delay_days is measured from the PREVIOUS step's send time.
- `condition` gates a step, evaluated AT DISPATCH TIME (not creation):
    always        — default, always runs
    not_connected — no LinkedIn CONNECTION_ACCEPTED event (classic fallback)
    no_reply      — lead hasn't replied (belt-and-suspenders vs circuit breaker)
    opened        — lead opened a previous email
    not_opened    — lead never opened
    clicked       — lead clicked a tracked link
    not_clicked   — lead never clicked
    bounced       — a previous send bounced
  `fallback: true` is kept as shorthand for `condition: "not_connected"`.
- A/B: leads are deterministically bucketed into variant A/B by lead_id so a
  step can hold two variants; `step.variants` (optional) maps A/B to template
  hints passed to the pitch synthesizer.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.caps import next_business_time
from app.models import (
    Campaign, Channel, DispatchStatus, EngagementLog, EventType, Lead,
    OutreachPitch, Tenant,
)

DEFAULT_STEPS = [
    {"channel": "linkedin_connect", "delay_days": 0},
    {"channel": "cold_email", "delay_days": 3, "fallback": True},
]


def steps_for(campaign: Campaign) -> list[dict]:
    steps = (campaign.sequence_json or {}).get("steps")
    return steps if isinstance(steps, list) and steps else DEFAULT_STEPS


def variant_for(lead_id: object, step_index: int) -> str:
    """Deterministic 50/50 A/B bucket — stable per lead+step."""
    h = hashlib.sha256(f"{lead_id}:{step_index}".encode()).digest()
    return "A" if h[0] % 2 == 0 else "B"


def step_def_for(campaign: Campaign, step_no: int) -> dict | None:
    steps = steps_for(campaign)
    return steps[step_no - 1] if 1 <= step_no <= len(steps) else None


def condition_for(step_def: dict | None) -> str:
    if not step_def:
        return "always"
    cond = step_def.get("condition")
    if cond:
        return str(cond)
    return "not_connected" if step_def.get("fallback") else "always"


async def _has_event(session: AsyncSession, lead: Lead, event: EventType) -> bool:
    res = await session.execute(
        select(EngagementLog.id).where(
            EngagementLog.lead_id == lead.id, EngagementLog.event_type == event
        ).limit(1)
    )
    return res.scalar_one_or_none() is not None


async def condition_met(session: AsyncSession, lead: Lead, condition: str) -> bool:
    """Dispatch-time gate for a sequence step. Unknown conditions fail open."""
    checks = {
        "always": lambda: True,
        "not_connected": lambda: _has_event(session, lead, EventType.CONNECTION_ACCEPTED),
        "no_reply": lambda: _has_event(session, lead, EventType.REPLIED),
        "opened": lambda: _has_event(session, lead, EventType.OPENED),
        "not_opened": lambda: _has_event(session, lead, EventType.OPENED),
        "clicked": lambda: _has_event(session, lead, EventType.CLICKED),
        "not_clicked": lambda: _has_event(session, lead, EventType.CLICKED),
        "bounced": lambda: _has_event(session, lead, EventType.BOUNCED),
    }
    if condition == "always":
        return True
    if condition not in checks:
        return True
    negated = condition.startswith("not_") or condition == "no_reply"
    return not await checks[condition]() if negated else await checks[condition]()


async def next_step_pitch(
    session: AsyncSession,
    tenant: Tenant,
    lead: Lead,
    campaign: Campaign,
    after_step: int,
) -> OutreachPitch | None:
    """Create the pitch for the next sequence step, or None when the sequence
    is exhausted. Conditions are NOT evaluated here — they're checked at
    dispatch time so delay_days have room to produce the gating event."""
    steps = steps_for(campaign)
    idx = after_step  # `step` numbers are 1-based positions in `steps`
    while idx < len(steps):
        step_def = steps[idx]
        idx += 1
        channel = Channel(step_def.get("channel", "cold_email"))
        step_no = idx
        exists = (await session.execute(
            select(OutreachPitch.id).where(
                OutreachPitch.lead_id == lead.id, OutreachPitch.step == step_no
            )
        )).scalar_one_or_none()
        if exists:
            continue

        from app.agents.pitch_synth import PitchSynthesisAgent
        from app.models import LeadIntelligence
        intel = (await session.execute(
            select(LeadIntelligence).where(LeadIntelligence.lead_id == lead.id)
        )).scalar_one_or_none()
        if intel is None:
            return None

        pitch = await PitchSynthesisAgent().run(session, tenant, lead, intel, channel, step=step_no)
        pitch.variant = variant_for(lead.id, step_no)
        delay = timedelta(days=float(step_def.get("delay_days", 0)))
        if pitch.dispatch_status == DispatchStatus.APPROVED:
            pitch.dispatch_status = DispatchStatus.SCHEDULED
            pitch.scheduled_for = next_business_time(
                datetime.now(timezone.utc) + delay,
                tz_name=lead.timezone,
                window=(campaign.schedule_window_json or None),
            )
        return pitch
    return None
