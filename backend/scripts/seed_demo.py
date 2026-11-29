"""Seed a fully-populated demo workspace for sales demos / screenshots.

    venv/Scripts/python.exe scripts/seed_demo.py

Creates demo@cognireach.dev / DemoPass123! — a tenant with leads across every
lifecycle status, pitches in every dispatch state, meetings, engagement
events, credits and revenue. Idempotent: re-running refreshes nothing, it
just reports the existing workspace.
"""
from __future__ import annotations

import asyncio
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.database import SessionFactory  # noqa: E402
from app.models import (  # noqa: E402
    Campaign, Channel, DispatchStatus, EngagementLog, EventType, Lead,
    LeadStatus, Meeting, OutreachPitch, Payment, Tenant, UsageLedger, User,
)

DEMO_EMAIL = "demo@cognireach.dev"
DEMO_PASS = "DemoPass123!"

LEADS = [
    # (first, last, company, title, domain, status, score)
    ("Maya", "Chen", "OutboundOS", "Founder", "outboundos.io", "contacted", 91),
    ("Derek", "Voss", "PipeGen Labs", "VP Sales", "pipegenlabs.com", "meeting_booked", 88),
    ("Sofia", "Marino", "ClearPipe", "Head of Growth", "clearpipe.io", "replied", 94),
    ("Anton", "Reyes", "SalesForge", "Founder", "salesforge.ai", "meeting_attended", 86),
    ("Priya", "Nair", "LeadSpring", "CEO", "leadspring.co", "deal_closed", 97),
    ("Tom", "Wheeler", "QuotaPath", "Sales Director", "quotapath.io", "no_show", 71),
    ("Lena", "Kovač", "DriftSell", "Founder", "driftsell.com", "pitch_ready", 82),
    ("Marcus", "Bell", "ApexOutbound", "VP Revenue", "apexoutbound.com", "contacted", 78),
    ("Nina", "Osei", "WarmPipe", "Head of Sales", "warmpipe.io", "paused", 69),
    ("Jonah", "Falk", "SignalRow", "Founder", "signalrow.com", "new", 64),
]

PITCHES = [
    ("Quick question about {c} outbound", "pending_approval"),
    ("Scaling {c} without more SDRs", "scheduled"),
    ("{c} + autonomous research", "sent"),
    ("Re: {c} pipeline coverage", "sent"),
    ("Idea for {c}'s Q4 targets", "delivered"),
    ("{c} demo follow-up", "cancelled"),
]

NOW = datetime.now(timezone.utc)


async def seed() -> None:
    async with SessionFactory() as db:
        if (await db.execute(select(User).where(User.email == DEMO_EMAIL))).scalar_one_or_none():
            print(f"Demo workspace already exists — log in as {DEMO_EMAIL} / {DEMO_PASS}")
            return

        tenant = Tenant(company_name="Demo Workspace", slug="demo-workspace",
                        credit_balance=1430, onboarded_at=NOW - timedelta(days=12))
        db.add(tenant)
        await db.flush()
        db.add(User(tenant_id=tenant.id, email=DEMO_EMAIL, full_name="Demo Admin",
                    password_hash=hash_password(DEMO_PASS), role="admin",
                    email_verified=True))

        camp = Campaign(
            tenant_id=tenant.id, name="Agency founders — Q3 blitz", status="active",
            target_icp_json={"roles": ["Founder", "VP Sales"], "industries": ["lead gen agency"]},
            sequence_json={"steps": [
                {"channel": "cold_email", "delay_days": 0},
                {"channel": "cold_email", "delay_days": 3, "condition": "no_reply"}]},
        )
        db.add(camp)
        await db.flush()

        lead_objs: list[Lead] = []
        for first, last, comp, title, dom, status, score in LEADS:
            lead = Lead(
                tenant_id=tenant.id, campaign_id=camp.id,
                corporate_email=f"{first.lower()}.{last.lower().replace('č', 'c')}@{dom}",
                first_name=first, last_name=last, title=title,
                company_name=comp, company_domain=dom,
                linkedin_url=f"https://linkedin.com/in/{first.lower()}-{last.lower()}",
                status=LeadStatus(status), source="demo", priority_score=score,
                email_verification="valid",
            )
            db.add(lead)
            lead_objs.append(lead)
        await db.flush()

        # pitches spread across the funnel on the most-advanced leads
        for i, (subj, ds) in enumerate(PITCHES):
            lead = lead_objs[i % len(lead_objs)]
            sub = subj.format(c=lead.company_name)
            p = OutreachPitch(
                tenant_id=tenant.id, lead_id=lead.id, campaign_id=camp.id,
                channel=Channel.COLD_EMAIL, subject=sub,
                icebreaker_text=f"Hi {lead.first_name} — {comp}'s growth caught my eye.",
                gap_observation_text="Each new client seat usually means another SDR hire.",
                cta_text="15-min demo? calendly.com/cognireach/demo",
                full_body_text=f"Hi {lead.first_name},\n\n{comp}'s growth caught my eye. "
                               f"Most agencies hit a ceiling where every new client needs another SDR. "
                               f"CogniReach runs research→personalized outreach autonomously.\n\n"
                               f"Worth a 15-min demo? calendly.com/cognireach/demo",
                dispatch_status=DispatchStatus(ds),
                scheduled_for=NOW - timedelta(hours=random.randint(2, 96)),
            )
            db.add(p)

        # engagement history
        for lead in lead_objs[:6]:
            db.add(EngagementLog(tenant_id=tenant.id, lead_id=lead.id,
                                 event_type=EventType.SENT,
                                 meta={"step": 1, "channel": "cold_email", "via": "demo_seed"}))
        db.add(EngagementLog(tenant_id=tenant.id, lead_id=lead_objs[2].id,
                             event_type=EventType.REPLIED,
                             meta={"sentiment": "positive", "via": "demo_seed"}))
        db.add(EngagementLog(tenant_id=tenant.id, lead_id=lead_objs[1].id,
                             event_type=EventType.BOOKED_CALL,
                             meta={"provider": "calendly", "via": "demo_seed"}))

        # meetings across the lifecycle
        for lead, st, days in [(lead_objs[1], "booked", 2), (lead_objs[3], "attended", -1),
                               (lead_objs[4], "closed", -3), (lead_objs[5], "no_show", -1)]:
            db.add(Meeting(
                tenant_id=tenant.id, lead_id=lead.id, provider="calendly",
                external_event_uri=f"demo://{lead.id}",
                invitee_email=lead.corporate_email,
                scheduled_start=NOW + timedelta(days=days, hours=3),
                scheduled_end=NOW + timedelta(days=days, hours=3, minutes=30),
                meeting_url="https://zoom.us/j/demo123", status=st,
            ))

        # revenue + credits ledger
        db.add(Payment(tenant_id=tenant.id, stripe_object_id="in_demo_001",
                       kind="subscription", amount_cents=49900, status="paid",
                       meta={"plan": "pro"}))
        db.add(UsageLedger(tenant_id=tenant.id, delta=2000, reason="plan_cycle",
                           ref_id="sub_demo", balance_after=2000))
        db.add(UsageLedger(tenant_id=tenant.id, delta=250, reason="welcome_credits",
                           ref_id="verify:demo", balance_after=2250))
        db.add(UsageLedger(tenant_id=tenant.id, delta=-820, reason="enrichment",
                           ref_id="demo", balance_after=1430))

        await db.commit()
        print(f"Seeded demo workspace: {DEMO_EMAIL} / {DEMO_PASS}")
        print(f"  10 leads across statuses · 6 pitches · 4 meetings · 1 payment · 1,430 credits")


if __name__ == "__main__":
    asyncio.run(seed())
