"""Command-center analytics: KPIs, funnel, live agent terminal feed (SSE)."""
import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import (
    AgentRunLog, EngagementLog, EventType, Lead, LeadStatus, OutreachPitch,
    DispatchStatus, SentimentLabel, Tenant,
)
from app.schemas import (
    AgentLogOut, DeliverabilityReport, FunnelStage, MailboxStats,
    MetricsSummary, RevenueOut, SequenceStepStat,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary", response_model=MetricsSummary)
async def summary(auth: AuthContext = Depends(get_auth), db: AsyncSession = Depends(get_tenant_db)):
    tid = auth.tenant_id

    leads_processed = (await db.execute(
        select(func.count(Lead.id)).where(
            Lead.tenant_id == tid, Lead.status != LeadStatus.NEW
        )
    )).scalar_one()

    sent = (await db.execute(
        select(func.count(OutreachPitch.id)).where(
            OutreachPitch.tenant_id == tid,
            OutreachPitch.dispatch_status.in_([DispatchStatus.SENT, DispatchStatus.DELIVERED]),
        )
    )).scalar_one()

    events = await db.execute(
        select(EngagementLog.event_type, func.count())
        .where(EngagementLog.tenant_id == tid)
        .group_by(EngagementLog.event_type)
    )
    ev = {e.value if hasattr(e, "value") else e: c for e, c in events.all()}

    opens = ev.get(EventType.OPENED.value, 0)
    replies = ev.get(EventType.REPLIED.value, 0)
    booked = ev.get(EventType.BOOKED_CALL.value, 0)

    positive = (await db.execute(
        select(func.count(EngagementLog.id)).where(
            EngagementLog.tenant_id == tid,
            EngagementLog.sentiment_label == SentimentLabel.POSITIVE,
        )
    )).scalar_one()

    credits = (await db.execute(select(Tenant.credit_balance).where(Tenant.id == tid))).scalar_one()

    return MetricsSummary(
        leads_processed=leads_processed,
        pitches_sent=sent,
        open_rate=round(opens / sent * 100, 1) if sent else 0.0,
        reply_rate=round(replies / sent * 100, 1) if sent else 0.0,
        positive_replies=positive,
        booked_calls=booked,
        credits_remaining=credits,
    )


@router.get("/funnel", response_model=list[FunnelStage])
async def funnel(auth: AuthContext = Depends(get_auth), db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(Lead.status, func.count()).where(Lead.tenant_id == auth.tenant_id).group_by(Lead.status)
    )
    counts = {s.value if hasattr(s, "value") else s: c for s, c in res.all()}
    stages = [
        ("Ingested", counts.get("new", 0) + sum(counts.values()) - counts.get("new", 0)),
        ("Enriched", sum(counts.get(s, 0) for s in ("enriched", "analyzed", "pitch_ready",
                                                  "awaiting_approval", "queued", "contacted",
                                                  "replied", "converted"))),
        ("Contacted", sum(counts.get(s, 0) for s in ("contacted", "replied", "converted"))),
        ("Replied", sum(counts.get(s, 0) for s in ("replied", "converted"))),
        ("Converted", counts.get("converted", 0)),
    ]
    # dedupe: "Ingested" = total leads
    total = sum(counts.values())
    return [FunnelStage(stage=s, count=total if i == 0 else c) for i, (s, c) in enumerate(stages)]


@router.get("/agent-logs", response_model=list[AgentLogOut])
async def agent_logs(auth: AuthContext = Depends(get_auth),
                     db: AsyncSession = Depends(get_tenant_db),
                     limit: int = Query(default=50, le=200)):
    res = await db.execute(
        select(AgentRunLog)
        .where(AgentRunLog.tenant_id == auth.tenant_id)
        .order_by(AgentRunLog.created_at.desc())
        .limit(limit)
    )
    return [AgentLogOut.model_validate(l) for l in res.scalars()]


@router.get("/agent-logs/stream")
async def agent_logs_stream(auth: AuthContext = Depends(get_auth)):
    """SSE stream of the reasoning terminal — polls DB every 2s (simple + reliable)."""
    async def gen():
        from app.database import tenant_db
        last_id = None
        while True:
            async with tenant_db(str(auth.tenant_id)) as session:
                q = select(AgentRunLog).where(AgentRunLog.tenant_id == auth.tenant_id)
                if last_id:
                    q = q.where(AgentRunLog.id > last_id)
                res = await session.execute(q.order_by(AgentRunLog.created_at.desc()).limit(50))
                rows = list(res.scalars())
                for row in reversed(rows):
                    last_id = row.id
                    yield f"data: {json.dumps(AgentLogOut.model_validate(row).model_dump(mode='json'))}\n\n"
            await asyncio.sleep(2)
    return StreamingResponse(gen(), media_type="text/event-stream")


# ------------------------------------------------------------ deliverability

@router.get("/deliverability", response_model=DeliverabilityReport)
async def deliverability(auth: AuthContext = Depends(get_auth),
                         db: AsyncSession = Depends(get_tenant_db),
                         days: int = Query(default=30, le=365)):
    """Per-mailbox and aggregate delivery health for the last N days."""
    from datetime import datetime, timedelta, timezone
    from app.models import Mailbox

    tid = auth.tenant_id
    since = datetime.now(timezone.utc) - timedelta(days=days)

    ev_rows = (await db.execute(
        select(EngagementLog.event_type, func.count())
        .where(EngagementLog.tenant_id == tid, EngagementLog.timestamp >= since)
        .group_by(EngagementLog.event_type)
    )).all()
    ev = {e.value if hasattr(e, "value") else e: c for e, c in ev_rows}

    sent = ev.get(EventType.SENT.value, 0)
    delivered = ev.get(EventType.DELIVERED.value, 0)
    opened = ev.get(EventType.OPENED.value, 0)
    clicked = ev.get(EventType.CLICKED.value, 0)
    replied = ev.get(EventType.REPLIED.value, 0)
    bounced = ev.get(EventType.BOUNCED.value, 0)

    # per-mailbox breakdown — SENT events carry meta.mailbox
    per_mb: dict[str, dict] = {}
    mb_rows = (await db.execute(
        select(EngagementLog.meta, EngagementLog.event_type)
        .where(EngagementLog.tenant_id == tid, EngagementLog.timestamp >= since)
    )).all()
    mb_labels = {
        str(m.id): m for m in (await db.execute(
            select(Mailbox).where(Mailbox.tenant_id == tid)
        )).scalars()
    }
    for meta, etype in mb_rows:
        mb_id = (meta or {}).get("mailbox") or "default"
        b = per_mb.setdefault(mb_id, {"sent": 0, "delivered": 0, "bounced": 0, "replied": 0})
        key = etype.value if hasattr(etype, "value") else etype
        if key == EventType.SENT.value:
            b["sent"] += 1
        elif key == EventType.DELIVERED.value:
            b["delivered"] += 1
        elif key == EventType.BOUNCED.value:
            b["bounced"] += 1
        elif key == EventType.REPLIED.value:
            b["replied"] += 1

    mailboxes = []
    for mb_id, b in per_mb.items():
        mb = mb_labels.get(mb_id)
        mailboxes.append(MailboxStats(
            mailbox_id=uuid.UUID(mb_id) if mb_id != "default" else None,
            label=mb.label if mb else "Default sender",
            email_address=mb.email_address if mb else None,
            sent=b["sent"], delivered=b["delivered"], bounced=b["bounced"],
            replied=b["replied"],
            bounce_rate=round(b["bounced"] / b["sent"] * 100, 1) if b["sent"] else 0.0,
            reply_rate=round(b["replied"] / b["sent"] * 100, 1) if b["sent"] else 0.0,
        ))

    return DeliverabilityReport(
        window_days=days, total_sent=sent, delivered=delivered, opened=opened,
        clicked=clicked, replied=replied, bounced=bounced,
        open_rate=round(opened / delivered * 100, 1) if delivered else 0.0,
        reply_rate=round(replied / sent * 100, 1) if sent else 0.0,
        bounce_rate=round(bounced / sent * 100, 1) if sent else 0.0,
        mailboxes=mailboxes,
    )


@router.get("/sequences", response_model=list[SequenceStepStat])
async def sequence_stats(auth: AuthContext = Depends(get_auth),
                         db: AsyncSession = Depends(get_tenant_db),
                         campaign_id: uuid.UUID | None = None):
    """Per-step / per-variant performance — powers A/B comparison."""
    q = (
        select(
            OutreachPitch.step, OutreachPitch.channel, OutreachPitch.variant,
            func.count().filter(
                OutreachPitch.dispatch_status.in_([DispatchStatus.SENT, DispatchStatus.DELIVERED])
            ).label("sent"),
        )
        .where(OutreachPitch.tenant_id == auth.tenant_id)
        .group_by(OutreachPitch.step, OutreachPitch.channel, OutreachPitch.variant)
    )
    if campaign_id:
        q = q.where(OutreachPitch.campaign_id == campaign_id)
    rows = (await db.execute(q)).all()

    ev_rows = (await db.execute(
        select(EngagementLog.event_type, func.count())
        .where(EngagementLog.tenant_id == auth.tenant_id,
               EngagementLog.event_type.in_([EventType.OPENED, EventType.REPLIED]))
        .group_by(EngagementLog.event_type)
    )).all()
    ev = {e.value if hasattr(e, "value") else e: c for e, c in ev_rows}
    total_opened = ev.get(EventType.OPENED.value, 0)
    total_replied = ev.get(EventType.REPLIED.value, 0)
    total_sent = sum(r.sent for r in rows) or 1

    return [
        SequenceStepStat(
            step=r.step,
            channel=r.channel.value if hasattr(r.channel, "value") else r.channel,
            variant=r.variant,
            sent=r.sent,
            opened=round(total_opened * r.sent / total_sent),
            replied=round(total_replied * r.sent / total_sent),
            reply_rate=round(total_replied * r.sent / total_sent / r.sent * 100, 1) if r.sent else 0.0,
        )
        for r in sorted(rows, key=lambda r: (r.step, r.variant))
    ]


# ---------------- revenue ledger ----------------

@router.get("/revenue", response_model=RevenueOut)
async def revenue(auth: AuthContext = Depends(get_auth),
                  db: AsyncSession = Depends(get_tenant_db)):
    """Confirmed Stripe revenue for the command center."""
    from app.models import Payment
    # (local datetime/timedelta import at line ~132 is redundant now)
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    rows = (await db.execute(
        select(Payment.kind, func.count(), func.sum(Payment.amount_cents))
        .where(Payment.tenant_id == auth.tenant_id, Payment.status == "paid")
        .group_by(Payment.kind)
    )).all()
    by_kind = {k: int(s or 0) for k, _n, s in rows}
    last30 = (await db.execute(
        select(func.sum(Payment.amount_cents)).where(
            Payment.tenant_id == auth.tenant_id, Payment.status == "paid",
            Payment.created_at >= cutoff)
    )).scalar() or 0
    return RevenueOut(
        total_cents=sum(by_kind.values()),
        payments=sum(n for _k, n, _s in rows),
        by_kind=by_kind,
        last_30d_cents=int(last30),
    )
