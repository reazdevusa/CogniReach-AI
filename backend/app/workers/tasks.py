"""Celery tasks — async pipeline executed via asyncio.run in workers."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from celery.utils.log import get_task_logger
from sqlalchemy import select, update

from app.agents.circuit_breaker import CircuitBreakerAgent
from app.agents.orchestrator import enrich_and_pitch
from app.config import settings
from app.core.caps import consume_quota, next_business_time, next_dispatch_time
from app.database import worker_db
from app.models import (
    AgentName, AgentRunLog, Campaign, Channel, DispatchStatus, EngagementLog,
    EventType, Lead, LeadStatus, OutreachPitch, Tenant,
)
from app.services.emailer import EmailSender
from app.services.linkedin import linkedin_client_for_tenant
from app.services.webhook_engine import deliver
from app.workers.celery_app import celery

log = get_task_logger(__name__)


def _run(coro):
    return asyncio.run(coro)


async def _log_run(session, tenant_id, agent, message, *, lead_id=None, level="info", meta=None):
    session.add(AgentRunLog(
        tenant_id=tenant_id, agent=agent, lead_id=lead_id, level=level,
        message=message, meta=meta or {},
    ))


# ---------------------------------------------------------------- ingestion


@celery.task(bind=True, max_retries=2)
def scrape_and_enrich(self, tenant_id: str, lead_id: str) -> None:
    async def work():
        async with worker_db() as session:
            lead = (await session.execute(select(Lead).where(Lead.id == lead_id))).scalar_one()
            tenant = (await session.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one()
            try:
                await enrich_and_pitch(session, tenant, lead)
                await session.commit()
            except Exception as exc:
                await session.rollback()
                async with worker_db() as s2:
                    await _log_run(s2, tenant_id, AgentName.PROFILER, f"Pipeline failed: {exc}",
                                   lead_id=lead_id, level="error")
                    await s2.commit()
                raise
    try:
        _run(work())
    except Exception as exc:
        raise self.retry(exc=exc, countdown=60)


@celery.task(bind=True, max_retries=2)
def ingest_linkedin_search_task(self, tenant_id: str, campaign_id: str, search_url: str) -> None:
    """Resolve a LinkedIn search URL into leads via Apify, then dedup-ingest."""
    async def work():
        from apify_client import ApifyClientAsync
        from app.services import dedup

        client = ApifyClientAsync(settings.apify_api_token)
        run = await client.actor("curious_coder/linkedin-search-scraper").call(
            run_input={"searchUrls": [search_url], "maxResults": 200}
        )
        items = [i async for i in client.dataset(run["defaultDatasetId"]).iterate_items()]

        async with worker_db() as session:
            accepted = 0
            for it in items:
                li = it.get("profileUrl") or it.get("linkedinUrl")
                if not li:
                    continue
                key = dedup.identity_key(it.get("email"), li)
                if await dedup.seen_recently(session, tenant_id, key):
                    continue
                await dedup.register(session, tenant_id, key)
                session.add(Lead(
                    tenant_id=tenant_id, campaign_id=campaign_id, linkedin_url=li,
                    corporate_email=it.get("email"), first_name=it.get("firstName"),
                    last_name=it.get("lastName"), title=it.get("title"),
                    company_name=it.get("companyName"), source="linkedin_search",
                ))
                accepted += 1
            await _log_run(session, tenant_id, AgentName.PROFILER,
                           f"LinkedIn search ingestion: {accepted} new leads", level="success")
            await session.commit()
    try:
        _run(work())
    except Exception as exc:
        raise self.retry(exc=exc, countdown=120)


# ---------------------------------------------------------------- prospect scout


@celery.task(bind=True, max_retries=2)
def run_prospect_discovery(self, run_id: str) -> None:
    """Execute a Prospect Scout sweep: source candidates, scan need signals,
    score need/fit (heuristic + LLM refinement)."""
    async def work():
        from app.models import DiscoveredProspect  # noqa: F401  (register model)
        from app.models import DiscoveryRun, Tenant
        from app.services.prospector import run_discovery

        async with worker_db() as session:
            run = (await session.execute(
                select(DiscoveryRun).where(DiscoveryRun.id == run_id))).scalar_one()
            tenant = (await session.execute(
                select(Tenant).where(Tenant.id == run.tenant_id))).scalar_one()
            try:
                await run_discovery(session, run, tenant)
                await session.commit()
            except Exception as exc:
                await session.rollback()
                async with worker_db() as s2:
                    r2 = (await s2.execute(
                        select(DiscoveryRun).where(DiscoveryRun.id == run_id))).scalar_one()
                    r2.status = "failed"
                    r2.error = str(exc)[:2000]
                    r2.completed_at = datetime.now(timezone.utc)
                    await _log_run(s2, str(r2.tenant_id), AgentName.PROSPECT_SCOUT,
                                   f"Discovery run failed: {exc}", level="error")
                    await s2.commit()
                raise
    try:
        _run(work())
    except Exception as exc:
        raise self.retry(exc=exc, countdown=120)


@celery.task(bind=True, max_retries=2)
def draft_prospect_invites(self, tenant_id: str, prospect_ids: list[str]) -> None:
    """Agent drafts a personalized invitation letter per shortlisted prospect."""
    async def work():
        from app.agents.prospect_scout import ProspectScoutAgent
        from app.models import DiscoveredProspect, DiscoveryRun, ProspectStatus, Tenant
        from app.services import prospector

        async with worker_db() as session:
            tenant = (await session.execute(
                select(Tenant).where(Tenant.id == tenant_id))).scalar_one()
            scout = ProspectScoutAgent()
            for pid in prospect_ids:
                p = (await session.execute(
                    select(DiscoveredProspect).where(
                        DiscoveredProspect.id == pid,
                        DiscoveredProspect.tenant_id == tenant_id,
                    ))).scalar_one_or_none()
                if p is None or p.status == ProspectStatus.INVITED:
                    continue
                offer = ""
                run = (await session.execute(
                    select(DiscoveryRun).where(DiscoveryRun.id == p.run_id))).scalar_one_or_none()
                if run:
                    offer = (run.query_json or {}).get("offer_context") or ""
                try:
                    out = await scout.draft_invite(session, tenant, p, offer)
                    p.invite_subject, p.invite_body = out.subject, out.body
                except Exception as exc:
                    await _log_run(session, tenant_id, AgentName.PROSPECT_SCOUT,
                                   f"LLM invite failed for {p.company_name or p.id} — templated fallback: {exc}",
                                   level="warn")
                    p.invite_subject, p.invite_body = prospector.templated_invite(tenant, p, offer)
                p.status = ProspectStatus.INVITE_DRAFTED
                await session.flush()
            await session.commit()
    try:
        _run(work())
    except Exception as exc:
        raise self.retry(exc=exc, countdown=90)


# ---------------------------------------------------------------- dispatch


@celery.task
def reschedule_approved_pitches() -> None:
    """Every 5 min: APPROVED pitches -> SCHEDULED with humanized delay."""
    async def work():
        async with worker_db() as session:
            res = await session.execute(
                select(OutreachPitch).where(OutreachPitch.dispatch_status == DispatchStatus.APPROVED)
            )
            pitches = res.scalars().all()
            for p in pitches:
                lead = (await session.execute(select(Lead).where(Lead.id == p.lead_id))).scalar_one()
                campaign = (await session.execute(
                    select(Campaign).where(Campaign.id == p.campaign_id)
                )).scalar_one()
                p.dispatch_status = DispatchStatus.SCHEDULED
                p.scheduled_for = next_business_time(
                    next_dispatch_time(), tz_name=lead.timezone,
                    window=campaign.schedule_window_json or None,
                )
                await session.execute(
                    update(Lead).where(Lead.id == p.lead_id).values(status=LeadStatus.QUEUED)
                )
                await _log_run(session, str(p.tenant_id), AgentName.PITCH_SYNTH,
                               f"Pitch scheduled for {p.scheduled_for.isoformat()}", lead_id=str(p.lead_id))
            await session.commit()
            return len(pitches)
    n = _run(work())
    if n:
        log.info("Scheduled %s approved pitches", n)


@celery.task
def dispatch_due_pitches() -> None:
    """Every 30s: fan out due pitches, respecting daily caps."""
    async def work():
        async with worker_db() as session:
            now = datetime.now(timezone.utc)
            res = await session.execute(
                select(OutreachPitch).where(
                    OutreachPitch.dispatch_status == DispatchStatus.SCHEDULED,
                    OutreachPitch.scheduled_for <= now,
                ).limit(100)
            )
            due = res.scalars().all()
            for pitch in due:
                campaign = (await session.execute(
                    select(Campaign).where(Campaign.id == pitch.campaign_id)
                )).scalar_one()
                ok = await consume_quota(str(pitch.tenant_id), campaign, pitch.channel)
                if not ok:
                    # push to tomorrow's window — cap reached
                    pitch.scheduled_for = next_dispatch_time()
                    await _log_run(session, str(pitch.tenant_id), AgentName.CIRCUIT_BREAKER,
                                   "Daily cap reached — deferred dispatch", lead_id=str(pitch.lead_id), level="warn")
                    continue
                pitch.dispatch_status = DispatchStatus.APPROVED  # re-lock until sender confirms
                dispatch_pitch.apply_async(args=[str(pitch.id)], queue="dispatch")
            await session.commit()
            return len(due)
    _run(work())


@celery.task(bind=True, max_retries=3)
def dispatch_pitch(self, pitch_id: str) -> None:
    async def work():
        async with worker_db() as session:
            pitch = (await session.execute(
                select(OutreachPitch).where(OutreachPitch.id == pitch_id)
            )).scalar_one()
            lead = (await session.execute(select(Lead).where(Lead.id == pitch.lead_id))).scalar_one()
            tenant = (await session.execute(select(Tenant).where(Tenant.id == pitch.tenant_id))).scalar_one()

            # circuit breaker — never send to a lead who already replied/paused
            if lead.status in (LeadStatus.REPLIED, LeadStatus.PAUSED, LeadStatus.UNSUBSCRIBED):
                pitch.dispatch_status = DispatchStatus.CANCELLED
                await session.commit()
                return

            # ---- sequence condition gate (dispatch-time evaluation) ----
            campaign = (await session.execute(
                select(Campaign).where(Campaign.id == pitch.campaign_id)
            )).scalar_one()
            from app.services import sequences
            cond = sequences.condition_for(sequences.step_def_for(campaign, pitch.step))
            if not await sequences.condition_met(session, lead, cond):
                pitch.dispatch_status = DispatchStatus.CANCELLED
                await _log_run(session, str(pitch.tenant_id), AgentName.CIRCUIT_BREAKER,
                               f"Sequence step {pitch.step} skipped — condition '{cond}' unmet",
                               lead_id=str(lead.id))
                # continue the chain — the next step evaluates its own gate
                nxt = await sequences.next_step_pitch(session, tenant, lead, campaign, pitch.step)
                if nxt is not None:
                    await _log_run(session, str(pitch.tenant_id), AgentName.PITCH_SYNTH,
                                   f"Sequence advanced to step {nxt.step} ({nxt.channel.value})",
                                   lead_id=str(lead.id))
                await session.commit()
                return

            # ---- pre-send gates: suppression, verification, compliance ----
            from app.services import compliance, suppression
            from app.services.email_verify import verify_email

            if pitch.channel == Channel.COLD_EMAIL:
                if await suppression.is_suppressed(session, pitch.tenant_id, lead.corporate_email):
                    pitch.dispatch_status = DispatchStatus.CANCELLED
                    await _log_run(session, str(pitch.tenant_id), AgentName.CIRCUIT_BREAKER,
                                   "Suppressed recipient — send cancelled", lead_id=str(lead.id), level="warn")
                    await session.commit()
                    return
                allowed, basis = compliance.can_email(lead)
                if not allowed:
                    pitch.dispatch_status = DispatchStatus.CANCELLED
                    await _log_run(session, str(pitch.tenant_id), AgentName.CIRCUIT_BREAKER,
                                   f"Compliance blocked send ({basis})", lead_id=str(lead.id), level="warn")
                    await session.commit()
                    return
                tcfg = tenant.settings_json or {}
                if tcfg.get("verify_before_send") or lead.email_verification == "unverified":
                    verdict = await verify_email(lead.corporate_email or "")
                    lead.email_verification = verdict
                    if verdict == "invalid":
                        pitch.dispatch_status = DispatchStatus.CANCELLED
                        await session.execute(
                            update(Lead).where(Lead.id == lead.id).values(status=LeadStatus.BOUNCED)
                        )
                        await _log_run(session, str(pitch.tenant_id), AgentName.CIRCUIT_BREAKER,
                                       "Email failed verification — lead bounced", lead_id=str(lead.id), level="warn")
                        await session.commit()
                        return

            try:
                if pitch.channel in (Channel.LINKEDIN_CONNECT, Channel.LINKEDIN_MESSAGE, Channel.LINKEDIN_INMAIL):
                    client = await linkedin_client_for_tenant(session, str(pitch.tenant_id))
                    provider_id = lead.linkedin_url or ""
                    if pitch.channel == Channel.LINKEDIN_CONNECT:
                        ext_id = await client.send_connection_request(provider_id, pitch.full_body_text)
                    elif pitch.channel == Channel.LINKEDIN_INMAIL:
                        ext_id = await client.send_inmail(provider_id, pitch.subject or "Quick question", pitch.full_body_text)
                    else:
                        ext_id = await client.send_message(provider_id, pitch.full_body_text)
                    await client.aclose()
                else:
                    from app.core.security import unsub_signature
                    tcfg = tenant.settings_json or {}
                    tracking_domain = (tcfg.get("tracking_domain") or "").strip().lower() or None
                    link_base = f"https://{tracking_domain}" if tracking_domain else settings.api_base_url
                    unsub_url = (
                        f"{link_base}/api/v1/public/unsubscribe"
                        f"?lead={lead.id}&sig={unsub_signature(lead.id)}"
                    )

                    # mailbox rotation — pick least-loaded active mailbox
                    from app.services import mailboxes as mbx
                    mailbox = await mbx.pick_mailbox(session, pitch.tenant_id)
                    smtp_password = None
                    if mailbox is not None:
                        smtp_password = await mbx.mailbox_password(session, mailbox)

                    # tracking proxy — rewrite links + open pixel on the tenant's
                    # own domain when configured (keeps shared trackers off the mail)
                    html_part = None
                    if tracking_domain:
                        import html as _html
                        import re as _re
                        from app.routers.public import tracked_pixel, tracked_url
                        def _rw(m: "_re.Match") -> str:
                            url = m.group(0)
                            if tracking_domain in url or "unsubscribe" in url:
                                return url
                            return tracked_url(tracking_domain, pitch.id, url)
                        tracked_body = _re.sub(r"https?://[^\s<>()]+", _rw, pitch.full_body_text)
                        html_part = (
                            "<html><body>"
                            + _html.escape(tracked_body).replace("\n", "<br>")
                            + f'<img src="{tracked_pixel(tracking_domain, pitch.id)}" width="1" height="1" alt="">'
                            + "</body></html>"
                        )

                    sending_domain = tcfg.get("sending_domain") or f"{tenant.slug}.{settings.email_from_domain}"
                    sender = EmailSender()
                    res = await sender.send(
                        to=lead.corporate_email or "",
                        subject=pitch.subject or f"Quick question, {lead.first_name or 'there'}",
                        body=pitch.full_body_text,
                        from_name=(mailbox.from_name if mailbox else None) or tenant.company_name,
                        from_addr=(mailbox.email_address if mailbox else f"outreach@{sending_domain}"),
                        unsub_url=unsub_url,
                        mailbox=mailbox, smtp_password=smtp_password,
                        html=html_part,
                        postal_address=tcfg.get("postal_address"),
                    )
                    if not res.ok:
                        if mailbox is not None:
                            mailbox.health = "degraded"
                            mailbox.last_error = (res.error or "")[:500]
                        raise RuntimeError(res.error or "email send failed")
                    if mailbox is not None:
                        await mbx.record_send(session, mailbox)
                        pitch.mailbox_id = mailbox.id
                    ext_id = res.provider_message_id

                pitch.dispatch_status = DispatchStatus.SENT
                pitch.sent_at = datetime.now(timezone.utc)
                pitch.external_message_id = ext_id
                await session.execute(update(Lead).where(Lead.id == lead.id).values(status=LeadStatus.CONTACTED))
                session.add(EngagementLog(
                    tenant_id=pitch.tenant_id, pitch_id=pitch.id, lead_id=lead.id,
                    event_type=EventType.SENT,
                    meta={"channel": pitch.channel.value, "step": pitch.step,
                          "variant": pitch.variant,
                          "mailbox": str(pitch.mailbox_id) if pitch.mailbox_id else "default"},
                ))
                await _log_run(session, str(pitch.tenant_id), AgentName.PITCH_SYNTH,
                               f"Dispatched {pitch.channel.value} step {pitch.step} (variant {pitch.variant})",
                               lead_id=str(lead.id), level="success")

                # sequence advancement — queue the next step after its delay
                nxt = await sequences.next_step_pitch(session, tenant, lead, campaign, pitch.step)
                if nxt is not None:
                    await _log_run(session, str(pitch.tenant_id), AgentName.PITCH_SYNTH,
                                   f"Sequence step {nxt.step} queued ({nxt.channel.value})",
                                   lead_id=str(lead.id))
                await session.commit()

            except Exception as exc:
                await session.rollback()
                async with worker_db() as s2:
                    p2 = (await s2.execute(select(OutreachPitch).where(OutreachPitch.id == pitch_id))).scalar_one()
                    p2.dispatch_status = DispatchStatus.FAILED
                    await _log_run(s2, str(p2.tenant_id), AgentName.CIRCUIT_BREAKER,
                                   f"Dispatch failed: {exc}", lead_id=str(p2.lead_id), level="error")
                    # multi-channel fallback: LinkedIn failure -> cold email next step
                    if p2.channel != Channel.COLD_EMAIL:
                        lead2 = (await s2.execute(select(Lead).where(Lead.id == p2.lead_id))).scalar_one()
                        tenant2 = (await s2.execute(select(Tenant).where(Tenant.id == p2.tenant_id))).scalar_one()
                        if lead2.corporate_email:
                            from app.agents.orchestrator import schedule_next_step
                            try:
                                await schedule_next_step(s2, tenant2, lead2, p2.step + 1, Channel.COLD_EMAIL)
                            except Exception:
                                pass
                    await s2.commit()
                raise
    try:
        _run(work())
    except Exception as exc:
        raise self.retry(exc=exc, countdown=120)


# ---------------------------------------------------------------- inbound monitoring


@celery.task
def poll_inbound_replies() -> None:
    """IMAP polling fallback (Unipile/Resend webhooks are the real-time path)."""
    async def work():
        if not (settings.imap_host and settings.imap_user):
            return 0
        import imapclient
        import ssl

        processed = 0
        ctx = ssl.create_default_context()
        with imapclient.IMAPClient(settings.imap_host, ssl_context=ctx) as client:
            client.login(settings.imap_user, settings.imap_password or "")
            client.select_folder("INBOX")
            uids = client.search(["UNSEEN"])
            for uid in uids[:50]:
                raw = client.fetch([uid], ["RFC822"])[uid][b"RFC822"]
                import email
                msg = email.message_from_bytes(raw)
                from_addr = email.utils.parseaddr(msg.get("From", ""))[1].lower()
                body = ""
                if msg.is_multipart():
                    for part in msg.walk():
                        if part.get_content_type() == "text/plain":
                            body = part.get_payload(decode=True).decode(errors="replace")
                            break
                else:
                    body = msg.get_payload(decode=True).decode(errors="replace") if msg.get_payload(decode=True) else ""

                async with worker_db() as session:
                    res = await session.execute(
                        select(Lead).where(Lead.corporate_email == from_addr)
                    )
                    lead = res.scalars().first()
                    if lead and lead.status in (LeadStatus.CONTACTED, LeadStatus.QUEUED):
                        await CircuitBreakerAgent().handle_reply(
                            session, str(lead.tenant_id), lead, body[:8000], source="imap"
                        )
                        await session.commit()
                        processed += 1
                client.add_flags([uid], [b"\\Seen"])
        return processed
    _run(work())


# ---------------------------------------------------------------- webhooks


@celery.task(bind=True, max_retries=5)
def deliver_webhook(self, endpoint_id: str, url: str, provider: str, secret: str, body: dict) -> None:
    try:
        ok = _run(deliver(url, provider, secret, body))
        if not ok:
            raise RuntimeError(f"Webhook delivery to {url} returned non-2xx")
    except Exception as exc:
        raise self.retry(exc=exc, countdown=30 * (self.request.retries + 1))


# ---------------------------------------------------------------- meetings


@celery.task
def check_meeting_attendance() -> None:
    """Every 15 min: booked meetings whose end time has passed are auto-marked
    `attended` (attendance heuristic — Calendly/Google Calendar don't report
    presence; hosts can flag a no-show from the tracker afterward)."""
    async def work():
        from app.models import Meeting
        from app.services import meetings as mtg
        async with worker_db() as session:
            now = datetime.now(timezone.utc)
            due = (await session.execute(
                select(Meeting).where(
                    Meeting.status == "booked",
                    Meeting.scheduled_end.is_not(None),
                    Meeting.scheduled_end <= now,
                ).limit(200)
            )).scalars().all()
            for m in due:
                await mtg.transition(session, m, "attended",
                                     meta_extra={"via": "auto_attendance_check"})
            if due:
                await session.commit()
            return len(due)
    n = _run(work())
    if n:
        log.info("Auto-marked %s meetings attended", n)


# ------------------------------------------------ marketplace + growth


@celery.task(bind=True, max_retries=2)
def enrich_company_task(self, domain: str, force: bool = False) -> None:
    """Crawl a company domain's public site → company_intelligence moat row."""
    from app.services.enrichment_service import enrich_domain

    async def work():
        async with worker_db() as session:
            row = await enrich_domain(session, domain, force=force)
            await session.commit()
            return bool(row)
    try:
        ok = _run(work())
        log.info("Enriched %s: %s", domain, "ok" if ok else "no data")
    except Exception as exc:
        log.warning("enrich_company_task %s failed: %s", domain, exc)
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))


@celery.task(bind=True, max_retries=2)
def growth_analyze_task(self, tenant_id: str,
                        business_description: str) -> None:
    """Embed a tenant's business description and regenerate ranked
    growth recommendations. Triggered by /growth/analyze and by profile
    business-description updates."""
    import uuid as _uuid
    from app.services import growth_engine_service

    async def work():
        async with worker_db() as session:
            # worker sessions are unscoped; RLS treats them as service role
            recs = await growth_engine_service.analyze_business(
                session, tenant_id=_uuid.UUID(tenant_id),
                business_description=business_description)
            await session.commit()
            return len(recs)
    try:
        n = _run(work())
        log.info("growth_analyze tenant=%s → %d recommendations", tenant_id, n)
    except Exception as exc:
        log.warning("growth_analyze_task tenant=%s failed: %s", tenant_id, exc)
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))


@celery.task(bind=True, max_retries=1)
def run_intent_orchestration(self, prompt_id: str, tenant_id: str) -> None:
    """Execute the NL-intent pipeline: classify → embed → hybrid search →
    rank → persist IntentMatchResult rows. Progress events land on the
    prompt row for the SSE stream to relay."""
    import uuid as _uuid
    from app.services import intent_orchestrator_service as orch

    async def work():
        async with worker_db() as session:
            results = await orch.run_orchestration(
                session, prompt_id=_uuid.UUID(prompt_id),
                tenant_id=_uuid.UUID(tenant_id))
            await session.commit()
            return len(results)
    try:
        n = _run(work())
        log.info("intent_orchestration prompt=%s → %d matches", prompt_id, n)
    except Exception as exc:
        log.warning("run_intent_orchestration prompt=%s failed: %s",
                    prompt_id, exc)
        raise self.retry(exc=exc, countdown=30)


@celery.task(bind=True, max_retries=1)
def run_universal_execution(self, prompt_id: str, tenant_id: str,
                            project_url: str | None = None,
                            source_app_id: str | None = None) -> None:
    """Universal engine pipeline: ingest project (URL scrape → ICP) →
    classify → embed → match → pitch → dispatch outreach. Events stream
    via prompt.progress_events."""
    import uuid as _uuid
    from app.services import universal_agent_service as eng
    from app.models import IntentPrompt

    async def work():
        async with worker_db() as session:
            pid, tid = _uuid.UUID(prompt_id), _uuid.UUID(tenant_id)
            prompt = await session.get(IntentPrompt, pid)
            if not prompt:
                return 0
            project = await eng.ingest_project(
                session, tenant_id=tid, project_url=project_url,
                prompt=prompt.raw_prompt, source_app_id=source_app_id)
            prompt.project_id = project.id
            await session.commit()
            results = await eng.run_execution(
                session, prompt_id=pid, tenant_id=tid)
            await session.commit()
            return len(results)
    try:
        n = _run(work())
        log.info("universal_execution prompt=%s → %d targets", prompt_id, n)
    except Exception as exc:
        log.warning("run_universal_execution prompt=%s failed: %s",
                    prompt_id, exc)
        raise self.retry(exc=exc, countdown=30)


@celery.task
def universal_reply_monitor() -> None:
    """Every 2 min: positive inbound replies to engine outreach → auto-book
    the next open calendar slot (Google) for the matched target."""
    from app.services.universal_agent_service import monitor_replies

    async def work():
        async with worker_db() as session:
            n = await monitor_replies(session)
            await session.commit()
            return n
    n = _run(work())
    if n:
        log.info("universal_reply_monitor booked %d meetings", n)
