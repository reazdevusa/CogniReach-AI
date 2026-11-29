"""Universal CogniReach Engine — autonomous growth director.

One execute() call runs the full pipeline as a Celery task:
  ingest project (URL scrape → ICP extraction) → classify intent →
  embed → hybrid-match targets (prospects/leads/company-intel/listings)
  → draft personalized pitches with a booking CTA → dispatch outreach
  through the tenant's mailbox (suppression-checked) → reply monitor
  auto-books interested prospects onto the tenant's calendar.

Progress events append to the intent_prompts.progress_events JSONB column;
the SSE endpoint polls it (same pattern as the intent orchestrator).
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CompanyIntelligence, DiscoveredProspect, ExternalProject, IntentPrompt,
    Lead, LeadStatus, ListingStatus, MarketplaceListing, SentimentLabel,
    TargetMatch, Tenant, InboxMessage, BookedMeeting,
)
from app.services import calendar_service, graph_service
from app.services.intent_orchestrator_service import (
    _keywords, _kw_score, classify_intent,
)
from app.services.llm import get_llm
from app.services.marketplace_service import cosine, embed_text

log = logging.getLogger(__name__)

UNIVERSAL_INTENTS = (
    "FUNDING_RAISING", "TALENT_ACQUISITION", "B2B_SALES_OUTREACH",
    "MARKETPLACE_MATCHING",
)
TOP_MATCHES = 10
CANDIDATE_LIMIT = 400

# internal 4-bucket → spec taxonomy
_INTENT_MAP = {
    "FUNDING_INVESTMENT": "FUNDING_RAISING",
    "TALENT_ACQUISITION": "TALENT_ACQUISITION",
    "VENDOR_PARTNERSHIP": "B2B_SALES_OUTREACH",
    "CUSTOM_GROWTH_REQUEST": "B2B_SALES_OUTREACH",
}
_ENTITY_FOR = {
    "FUNDING_RAISING": "investor",
    "TALENT_ACQUISITION": "candidate",
    "B2B_SALES_OUTREACH": "buyer",
    "MARKETPLACE_MATCHING": "vendor",
}

_MARKETPLACE_SIGNALS = (
    "sell my", "sell our", "buy a company", "acquire", "acquisition",
    "marketplace", "asset sale", "list my", "for sale", "exit",
)

# scraped company fields often hold the raw <title> tag — "Home - Acme
# Corp", "Best Plumbers in Austin | Joe's Plumbing". Split on common
# separators, prefer the segment that overlaps the domain, and fall back
# to a prettified domain when the "name" is really a sentence-title.
_NAME_SEP = re.compile(r"\s*(?:\||–|—|»|·| - | : )\s*")
_NAME_NOISE = re.compile(
    r"(?i)^(home|welcome|index|official site|official website|main)$")


def _pretty_domain(domain: str) -> str:
    parts = domain.lower().split(".")
    base = parts[-2] if len(parts) > 2 else parts[0]
    return re.sub(r"[-_]+", " ", base).title()


def _clean_name(name: str | None, domain: str | None) -> str | None:
    name = (name or "").strip()
    if not name:
        return _pretty_domain(domain) if domain else name
    segs = [s.strip() for s in _NAME_SEP.split(name)
            if s.strip() and not _NAME_NOISE.match(s.strip())]
    if not segs:
        segs = [name]
    domkey = re.sub(r"[^a-z0-9]", "",
                    domain.split(".")[-2] if domain and "." in domain else "")

    def _dom_match(seg: str) -> bool:
        key = re.sub(r"[^a-z0-9]", "", seg.lower())
        return bool(domkey) and (domkey in key or key in domkey)

    best = max(segs, key=lambda s: (_dom_match(s), len(s)))
    if len(best.split()) > 8 and domain:
        return _pretty_domain(domain)
    return best


# ------------------------------------------------------------ project ingest


async def ingest_project(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    project_url: str | None, prompt: str, source_app_id: str | None,
) -> ExternalProject:
    """Create the ExternalProject row. When a URL/repo is given, scrape it
    through the existing analyzer (LLM ICP extraction with heuristic
    fallback) and embed the combined description."""
    icp: dict = {}
    name = None
    description = prompt.strip()

    if project_url:
        url = project_url.strip()
        # rescue "host://port" typos like "localhost://3000" (parses as a
        # bogus scheme) and normalize bare inputs to a real URL for both
        # storage/dedupe and analysis
        hostport = re.match(r"^([\w.-]+)://(\d{1,5})(/.*)?$", url)
        if hostport and not re.match(r"^https?://", url, re.I):
            url = f"{hostport.group(1)}:{hostport.group(2)}{hostport.group(3) or ''}"
        if not re.match(r"^https?://", url, re.I):
            url = f"https://{url}"
        try:
            from app.services.url_analyzer import analyze_target
            result = await analyze_target(url)
            if result.reachable and result.profile:
                pr = result.profile
                icp = {
                    "product_summary": pr.product_summary,
                    "offer_context": pr.offer_context,
                    "roles": pr.roles, "industries": pr.industries,
                    "geographies": pr.geographies, "keywords": pr.keywords,
                    "need_terms": pr.need_terms,
                }
                description = pr.product_summary or description
            elif not result.reachable:
                icp = {"note": f"URL unreachable: {result.reason}"}
        except Exception as e:
            log.warning("project ingest scrape failed for %s: %s", url, e)
        m = re.sub(r"^https?://|/$", "", url)
        name = m.split("/")[0].split(".")[0].replace("-", " ").title() or None
    else:
        url = None

    project = ExternalProject(
        tenant_id=tenant_id, source_app_id=source_app_id,
        project_name=name, project_url=url,
        raw_description=description[:8000], extracted_icp=icp,
        project_embedding=await embed_text(
            f"{name or ''}\n{description}\n{prompt}"),
    )
    session.add(project)
    await session.flush()
    return project


# ------------------------------------------------------------ intent


async def classify_universal(prompt: str) -> dict:
    """Reuse the intent extractor, then remap to the spec taxonomy —
    marketplace/asset-trade phrasing gets its own bucket."""
    params = await classify_intent(prompt)
    low = prompt.lower()
    if any(s in low for s in _MARKETPLACE_SIGNALS):
        intent = "MARKETPLACE_MATCHING"
    else:
        intent = _INTENT_MAP.get(params.get("intent") or "",
                                 "B2B_SALES_OUTREACH")
    params["intent"] = intent
    return params


# ------------------------------------------------------------ matching


async def _targets(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    params: dict, pvec: list[float] | None,
) -> list[dict]:
    """Hybrid candidates → unified dicts with entity_type + email where
    the data moat already holds one."""
    intent = params.get("intent", "B2B_SALES_OUTREACH")
    kws = _keywords(params)
    cands: list[dict] = []

    # discovered prospects (tenant's own scout pool — real people, real emails)
    prospects = (await session.scalars(select(DiscoveredProspect).where(
        DiscoveredProspect.tenant_id == tenant_id,
    ).limit(CANDIDATE_LIMIT))).all()
    for p in prospects:
        text = f"{p.first_name or ''} {p.last_name or ''} {p.title or ''} " \
               f"{p.company_name or ''} {p.company_domain or ''}"
        kw = _kw_score(kws, text)
        if kw <= 0:
            continue
        cands.append({
            "entity_type": _ENTITY_FOR.get(intent, "buyer"),
            "name": " ".join(filter(None, [p.first_name, p.last_name]))
                    or _clean_name(p.company_name, p.company_domain),
            "email": p.corporate_email, "domain": p.company_domain,
            "summary": f"{p.title or ''} at {p.company_name or ''}".strip(" at"),
            "vec": 0.0, "kw": kw, "source": "prospect_scout",
        })

    # leads (CSV-ingested, provider-sourced — real contacts)
    leads = (await session.scalars(select(Lead).where(
        Lead.tenant_id == tenant_id,
        Lead.status.in_([LeadStatus.NEW, LeadStatus.ENRICHED,
                         LeadStatus.ANALYZED, LeadStatus.PITCH_READY]),
    ).limit(CANDIDATE_LIMIT))).all()
    for l in leads:
        text = f"{l.first_name or ''} {l.last_name or ''} {l.title or ''} " \
               f"{l.company_name or ''} {l.company_domain or ''}"
        kw = _kw_score(kws, text)
        if kw <= 0:
            continue
        cands.append({
            "entity_type": _ENTITY_FOR.get(intent, "buyer"),
            "name": " ".join(filter(None, [l.first_name, l.last_name]))
                    or _clean_name(l.company_name, l.company_domain),
            "email": l.corporate_email, "domain": l.company_domain,
            "summary": f"{l.title or ''} at {l.company_name or ''}".strip(" at"),
            "vec": 0.0, "kw": kw, "source": "crm",
        })

    # shared company-intelligence moat (companies — no direct email)
    intel = (await session.scalars(
        select(CompanyIntelligence).limit(CANDIDATE_LIMIT))).all()
    for c in intel:
        text = f"{c.company_name or ''} {c.industry or ''} " \
               f"{c.business_summary or ''} {' '.join(c.tech_stack or [])}"
        vec, kw = cosine(pvec, c.summary_embedding), _kw_score(kws, text)
        if vec <= 0.15 and kw <= 0.15:
            continue
        cands.append({
            "entity_type": _ENTITY_FOR.get(intent, "buyer"),
            "name": _clean_name(c.company_name, c.domain), "email": None,
            "domain": c.domain,
            "summary": (c.business_summary or "")[:300],
            "vec": vec, "kw": kw, "source": "intelligence_moat",
        })

    # marketplace listings (cross-tenant buy/sell demand)
    listings = (await session.scalars(select(MarketplaceListing).where(
        MarketplaceListing.status == ListingStatus.ACTIVE,
        MarketplaceListing.tenant_id != tenant_id,
    ).limit(CANDIDATE_LIMIT))).all()
    for l in listings:
        text = f"{l.title} {l.description} {l.target_icp or ''}"
        vec, kw = cosine(pvec, l.embedding), _kw_score(kws, text)
        if vec <= 0.15 and kw <= 0.15:
            continue
        cands.append({
            "entity_type": "vendor" if l.listing_type.value == "sell" else "buyer",
            "name": _clean_name(l.company_name, l.company_domain) or l.title,
            "email": None,
            "domain": l.company_domain,
            "summary": l.description[:300],
            "vec": vec, "kw": kw, "source": "marketplace",
            "listing_id": str(l.id),
        })

    for c in cands:
        c["score"] = round(min(1.0, 0.65 * c["vec"] + 0.35 * c["kw"]), 3)
    cands.sort(key=lambda c: c["score"], reverse=True)
    # de-dup by email/domain
    seen: set[str] = set()
    out = []
    for c in cands:
        key = (c.get("email") or c.get("domain") or c["name"] or "").lower()
        if key and key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out[:TOP_MATCHES]


# ------------------------------------------------------------ pitch + send


async def _pitch(project: ExternalProject | None, params: dict,
                 match: dict, booking_cta: str) -> str:
    """Personalized outreach — LLM synthesis grounded in the match's real
    data, template fallback."""
    try:
        from pydantic import BaseModel

        class _P(BaseModel):
            subject: str
            body: str

        what = (project.extracted_icp.get("product_summary")
                or project.raw_description) if project else params.get("summary")
        data = await get_llm().complete_json(
            system="You write short, specific B2B outreach. Grounded, "
                   "no hype, 4-6 sentences max.",
            user=f"Our product: {what}\n\n"
                 f"Target: {match['name']} ({match['entity_type']}) — "
                 f"{match['summary']}\n\n"
                 f"User's goal: {params.get('summary')}\n\n"
                 f"Write a cold outreach email. End with this call to "
                 f"action verbatim: {booking_cta}",
            schema=_P)
        return f"Subject: {data.subject}\n\n{data.body}"
    except Exception as e:
        log.warning("pitch synthesis failed: %s", e)
        what = (project.raw_description or params.get("summary", "")
                if project else params.get("summary", ""))
        return (
            f"Subject: Quick question, {match['name']}\n\n"
            f"Hi — I came across {match['name']} while researching "
            f"{(params.get('intent') or 'partners').lower().replace('_', ' ')} "
            f"fits for what we're building.\n\n{what[:300]}\n\n"
            f"{booking_cta}")


async def send_match(
    session: AsyncSession, *, tenant: Tenant, match: TargetMatch,
) -> str:
    """Dispatch through the tenant's mailbox if one is connected and the
    address isn't suppressed. Returns the resulting outreach_status."""
    if not match.entity_email:
        return "pending"
    from app.services import suppression
    if await suppression.is_suppressed(session, tenant.id,
                                       match.entity_email):
        return "suppressed"
    from app.services.mailboxes import pick_mailbox, mailbox_password
    mailbox = await pick_mailbox(session, tenant.id)
    if not mailbox:
        return "pending"
    try:
        from app.services.emailer import EmailSender
        subject, _, body = (match.pitch_text or "").partition("\n\n")
        res = await EmailSender().send(
            to=match.entity_email,
            subject=subject.removeprefix("Subject:").strip() or "Quick intro",
            body=body or match.pitch_text or "",
            from_name=mailbox.from_name or tenant.company_name,
            from_addr=mailbox.email_address,
            mailbox=mailbox,
            smtp_password=await mailbox_password(session, mailbox))
        if getattr(res, "ok", False):
            match.sent_at = datetime.now(timezone.utc)
            return "sent"
        log.warning("send to %s failed: %s", match.entity_email,
                    getattr(res, "error", "?"))
        return "failed"
    except Exception as e:
        log.warning("send to %s errored: %s", match.entity_email, e)
        return "failed"


# ------------------------------------------------------------ orchestration


async def run_execution(
    session: AsyncSession, *, prompt_id: uuid.UUID, tenant_id: uuid.UUID,
) -> list[TargetMatch]:
    prompt = await session.get(IntentPrompt, prompt_id)
    if not prompt:
        return []

    async def emit(step: str, detail: str = "") -> None:
        evs = list(prompt.progress_events or [])
        evs.append({"step": step, "detail": detail,
                    "ts": datetime.now(timezone.utc).isoformat()})
        prompt.progress_events = evs
        await session.flush()
        await session.commit()

    try:
        tenant = await session.get(Tenant, tenant_id)
        project = await session.get(ExternalProject, prompt.project_id) \
            if prompt.project_id else None

        await emit("classifying", "Classifying intent & extracting parameters…")
        params = await classify_universal(prompt.raw_prompt)
        prompt.classified_intent = params["intent"]
        prompt.extracted_parameters = params
        await emit("classified",
                   f"Intent: {params['intent'].replace('_', ' ')}" +
                   (f" — role: {params['target_role']}"
                    if params.get("target_role") else "") +
                   (f" — geo: {params['geography']}"
                    if params.get("geography") else ""))

        await emit("embedding", "Embedding request + project context…")
        basis = prompt.raw_prompt
        if project and project.raw_description:
            basis += "\n" + project.raw_description[:1000]
        pvec = await embed_text(basis)
        prompt.prompt_embedding = pvec
        await emit("embedded",
                   "Vector ready" if pvec else
                   "Embedding unavailable — keyword matching active")

        await emit("searching", "Searching moat, marketplace & pipeline…")
        cands = await _targets(session, tenant_id=tenant_id,
                               params=params, pvec=pvec)
        await emit("searched", f"{len(cands)} targets selected")

        booking_cta = ("Pick a time that suits you: " +
                       calendar_service.calendly_link(tenant)
                       if tenant and calendar_service.calendly_link(tenant)
                       else "Reply with a time that works and I'll send a "
                            "calendar invite straight to your inbox.")

        await emit("pitching", "Synthesizing personalized outreach…")
        out: list[TargetMatch] = []
        for c in cands:
            m = TargetMatch(
                tenant_id=tenant_id, prompt_id=prompt_id,
                entity_type=c["entity_type"], entity_name=c["name"],
                entity_email=c.get("email"), entity_domain=c.get("domain"),
                entity_data={"source": c["source"],
                             "listing_id": c.get("listing_id")},
                match_score=c["score"],
                reasoning=f"Matched via {c['source'].replace('_', ' ')} "
                          f"(score {c['score']:.0%})")
            m.pitch_text = await _pitch(project, params, c, booking_cta)
            session.add(m)
            await session.flush()
            out.append(m)
        await emit("pitched", f"{len(out)} pitches drafted")

        await emit("dispatching", "Dispatching outreach…")
        sent = suppressed = 0
        for m in out:
            m.outreach_status = await send_match(session, tenant=tenant, match=m)
            sent += m.outreach_status == "sent"
            suppressed += m.outreach_status == "suppressed"

        # Mirror the tenant→company match graph into Neo4j — fire-and-forget;
        # a down/unconfigured graph never blocks or fails the pipeline.
        for m in out:
            await graph_service.link_match(
                tenant_id, m.id, domain=m.entity_domain, name=m.entity_name,
                score=m.match_score, status=m.outreach_status,
                prompt_id=prompt_id)
        detail = f"{sent} sent"
        if suppressed:
            detail += f", {suppressed} skipped (suppression list)"
        if sent == 0 and any(m.entity_email for m in out):
            detail += " — no connected mailbox, pitches held as drafts"
        if not any(m.entity_email for m in out):
            detail = "No direct emails found — targets queued, use Connect CTAs"
        await emit("dispatched", detail)

        prompt.status = "completed"
        await emit("done", f"{len(out)} targets · {sent} outreach sent")
        return out

    except Exception as e:
        log.exception("universal execution failed for %s", prompt_id)
        prompt.status = "failed"
        evs = list(prompt.progress_events or [])
        evs.append({"step": "error", "detail": str(e)[:300],
                    "ts": datetime.now(timezone.utc).isoformat()})
        prompt.progress_events = evs
        await session.commit()
        raise


# ------------------------------------------------------------ reply monitor


async def monitor_replies(session: AsyncSession) -> int:
    """Scan inbound replies → positive sentiment → auto-book the matching
    outreach target onto the tenant's calendar (Google) or flag for
    Calendly attribution."""
    recent = (await session.scalars(select(InboxMessage).where(
        InboxMessage.direction == "inbound",
        InboxMessage.sentiment_label.in_(
            [SentimentLabel.POSITIVE, SentimentLabel.INFO_REQUESTED]),
    ).order_by(InboxMessage.created_at.desc()).limit(100))).all()
    booked = 0
    for msg in recent:
        if not msg.from_addr:
            continue
        match = await session.scalar(select(TargetMatch).where(
            TargetMatch.entity_email == msg.from_addr.lower(),
            TargetMatch.outreach_status == "sent"))
        if not match:
            continue
        match.outreach_status = "replied"
        tenant = await session.get(Tenant, match.tenant_id)
        if tenant:
            bm = await calendar_service.auto_book(
                session, tenant=tenant, match=match)
            if bm:
                booked += 1
        await session.flush()
    return booked
