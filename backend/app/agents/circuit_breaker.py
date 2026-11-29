"""Agent 4 — Sentiment & Circuit Breaker.

Classifies inbound replies and pauses the lead's sequence within the 3-second
SLA: on reply detection we (a) cancel pending scheduled pitches, (b) flip lead
status to REPLIED/PAUSED, (c) fire outbound webhooks for positive sentiment.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import BaseAgent, timer
from app.agents.schemas import SentimentResult
from app.models import (
    AgentName, DispatchStatus, EngagementLog, EventType, InboxMessage, Lead,
    LeadStatus, OutreachPitch, SentimentLabel,
)
from app.services.llm import get_llm
from app.services.webhook_engine import dispatch_event

SYSTEM = """Classify the sentiment of an inbound reply to a cold outreach message.
Labels: positive (wants to talk/meet), info_requested (asks questions),
objection (pushback but engaged), not_interested, neutral, out_of_office.
suggested_action: book_call for clear meeting intent; notify_human for
positive/info_requested/objection; nurture for neutral; unsubscribe for
not_interested. Pause the sequence for ALL replies."""


class CircuitBreakerAgent(BaseAgent):
    agent_name = AgentName.CIRCUIT_BREAKER

    async def handle_reply(
        self,
        session: AsyncSession,
        tenant_id: str,
        lead: Lead,
        response_text: str,
        *,
        source: str = "email",
    ) -> SentimentResult:
        t0 = timer()
        result = await get_llm().complete_json(
            SYSTEM,
            f"INBOUND REPLY (source={source}):\n{response_text[:8000]}",
            SentimentResult,
        )
        try:
            label = SentimentLabel(result.label)
        except ValueError:
            label = SentimentLabel.NEUTRAL

        # ---- circuit breaker: cancel every not-yet-sent pitch for this lead ----
        res = await session.execute(
            update(OutreachPitch)
            .where(
                OutreachPitch.lead_id == lead.id,
                OutreachPitch.dispatch_status.in_([
                    DispatchStatus.PENDING_APPROVAL, DispatchStatus.APPROVED,
                    DispatchStatus.SCHEDULED,
                ]),
            )
            .values(dispatch_status=DispatchStatus.CANCELLED)
            .returning(OutreachPitch.id)
        )
        cancelled = len(res.all())

        new_status = LeadStatus.REPLIED if label in (
            SentimentLabel.POSITIVE, SentimentLabel.INFO_REQUESTED, SentimentLabel.OBJECTION,
        ) else LeadStatus.PAUSED
        await session.execute(update(Lead).where(Lead.id == lead.id).values(status=new_status))

        session.add(EngagementLog(
            tenant_id=tenant_id, lead_id=lead.id, event_type=EventType.REPLIED,
            sentiment_label=label, response_text=response_text[:10_000],
            meta={"source": source, "suggested_action": result.suggested_action,
                  "confidence": result.confidence, "cancelled_pitches": cancelled},
        ))
        # unified inbox — every reply surfaces for human handling
        last_pitch = (await session.execute(
            select(OutreachPitch).where(OutreachPitch.lead_id == lead.id)
            .order_by(OutreachPitch.created_at.desc()).limit(1)
        )).scalar_one_or_none()
        session.add(InboxMessage(
            tenant_id=tenant_id, lead_id=lead.id,
            pitch_id=last_pitch.id if last_pitch else None,
            direction="inbound", channel=source,
            from_addr=lead.corporate_email, subject=last_pitch.subject if last_pitch else None,
            body=response_text[:10_000], sentiment_label=label,
        ))
        session.add(EngagementLog(
            tenant_id=tenant_id, lead_id=lead.id, event_type=EventType.SEQUENCE_PAUSED,
            meta={"reason": "reply_detected", "sla_s": round(timer() - t0, 3)},
        ))

        elapsed = timer() - t0
        await self.log(
            session, tenant_id,
            f"Reply classified '{label.value}' ({result.confidence:.0%}) — sequence paused in {elapsed:.2f}s, {cancelled} sends cancelled",
            lead_id=str(lead.id), level="warn",
            meta={"sentiment": label.value, "action": result.suggested_action},
        )

        if label in (SentimentLabel.POSITIVE, SentimentLabel.INFO_REQUESTED):
            await dispatch_event(session, tenant_id, "positive_reply", {
                "lead": f"{lead.first_name or ''} {lead.last_name or ''}".strip() or lead.company_name,
                "lead_id": str(lead.id),
                "sentiment": label.value,
                "snippet": response_text[:300],
                "suggested_action": result.suggested_action,
            })
            # CRM sync — upsert the engaged lead into every connected CRM
            try:
                from app.services import crm
                pushed = await crm.push_lead(session, tenant_id, lead)
                if any(pushed.values()):
                    session.add(EngagementLog(
                        tenant_id=tenant_id, lead_id=lead.id,
                        event_type=EventType.CRM_SYNCED, meta=pushed,
                    ))
            except Exception as exc:
                await self.log(session, tenant_id, f"CRM push failed: {exc}",
                               lead_id=str(lead.id), level="warn")
        return result
