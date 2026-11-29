"""AI Natural Language Intent & Business Action Orchestrator.

Pipeline (runs inside a Celery task; progress events are appended to the
intent_prompts.progress_events JSONB column which the SSE endpoint polls):

  1. classify + extract — LLM structured extraction, with a deterministic
     rule-based fallback when the LLM is unreachable/quota-limited so the
     orchestrator never hard-fails on provider outages
  2. embed the prompt (JSONB vector; pgvector-swappable)
  3. hybrid retrieval — cosine over company_intelligence + active
     marketplace_listings, keyword scoring over the tenant's discovered
     prospects (they carry no embedding yet)
  4. below-threshold escape valve — explicit domains in the prompt are
     queued for enrichment into the shared moat
  5. rank + reason — LLM batch rerank when available, else template
     reasoning; persist IntentMatchResult rows (score 0.0-1.0)
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timezone

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CompanyIntelligence, DiscoveredProspect, IntentMatchResult, IntentPrompt,
    ListingStatus, MarketplaceListing,
)
from app.services.llm import get_llm
from app.services.marketplace_service import cosine, embed_text

log = logging.getLogger(__name__)

INTENT_TYPES = (
    "TALENT_ACQUISITION", "FUNDING_INVESTMENT", "VENDOR_PARTNERSHIP",
    "CUSTOM_GROWTH_REQUEST",
)
MATCH_THRESHOLD = 3
TOP_MATCHES = 10
CANDIDATE_LIMIT = 400


# ------------------------------------------------------------ classification


class _Extraction(BaseModel):
    intent: str
    target_role: str | None = None
    budget_funding_amount: str | None = None
    geography: str | None = None
    key_skills: list[str] = []
    urgency: str | None = None
    summary: str


_INTENT_HINTS: dict[str, list[str]] = {
    "TALENT_ACQUISITION": [
        "developer", "engineer", "designer", "marketer", "sales", "hire",
        "hiring", "recruit", "candidate", "advisor", "freelancer",
        "contractor", "react", "python", "devops", "talent", "employee",
        "staff", "চাকরি", "developer in",
    ],
    "FUNDING_INVESTMENT": [
        "investor", "investment", "funding", "fund", "raise", "raising",
        "angel", "vc", "venture", "seed", "pre-seed", "series a", "grant",
        "capital", "backer", "pitch deck",
    ],
    "VENDOR_PARTNERSHIP": [
        "vendor", "supplier", "partner", "partnership", "white-label",
        "whitelabel", "agency", "outsource", "supply chain", "reseller",
        "distributor", "manufacturer", "provider", "contract",
    ],
    "CUSTOM_GROWTH_REQUEST": [
        "lead", "leads", "client", "clients", "customer", "customers",
        "buy", "sell", "outreach", "growth", "acquisition", "asset",
    ],
}

_SKILL_WORDS = [
    "react native", "react", "python", "django", "fastapi", "node",
    "typescript", "javascript", "java", "golang", "rust", "aws", "gcp",
    "azure", "kubernetes", "docker", "ml", "ai", "llm", "devops",
    "data engineering", "mlops", "flutter", "ios", "android", "solidity",
    "figma", "seo", "ppc", "salesforce", "hubspot", "sap",
]

_GEO_WORDS = [
    "new york", "nyc", "san francisco", "sf", "london", "berlin", "paris",
    "toronto", "singapore", "dubai", "austin", "boston", "seattle",
    "los angeles", "chicago", "miami", "bangalore", "mumbai",
    "delhi", "dhaka", "remote", "europe", "usa", "us", "uk", "canada",
    "india", "bangladesh", "germany", "france", "apac", "emea", "latam",
    "texas", "california", "florida", "new jersey", "virginia", "ohio",
    "georgia", "illinois", "washington", "colorado", "arizona",
]

_URGENCY_WORDS = {
    "urgent": "high", "asap": "high", "immediately": "high",
    "this week": "high", "soon": "medium", "this month": "medium",
    "exploring": "low", "eventually": "low",
}

_AMOUNT_RE = re.compile(
    r"(\$\s?[\d,.]+\s?[kmbKMB]?|\b\d+[\d,.]*\s?(?:million|billion|lakh|crore)\b)")


def _classify_rules(prompt: str) -> dict:
    """Deterministic fallback: keyword scoring + regex extraction. Honest
    classification — used whenever the LLM is unavailable."""
    low = prompt.lower()
    scores = {k: sum(1 for w in ws if w in low)
              for k, ws in _INTENT_HINTS.items()}
    intent = max(scores, key=scores.get) if any(scores.values()) \
        else "CUSTOM_GROWTH_REQUEST"

    # word-boundary matching — 'ai' must not hit 'ch**ai**n'
    skills = [w for w in _SKILL_WORDS
              if re.search(rf"\b{re.escape(w)}\b", low)]
    geos = [g for g in _GEO_WORDS if re.search(rf"\b{re.escape(g)}\b", low)]
    # generic "in <Place>" capture for geographies outside the list
    if not geos:
        gm = re.search(r"\bin\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)\b",
                       prompt)
        if gm and gm.group(1).lower() not in _SKILL_WORDS:
            geos = [gm.group(1)]
    amount = _AMOUNT_RE.search(prompt)
    urgency = next((v for w, v in _URGENCY_WORDS.items() if w in low), None)

    role = None
    m = re.search(
        r"(?:a|an|need|want|hire|find|looking for)\s+(?:a\s+)?"
        r"(senior|sr\.?|junior|lead|principal|staff)?\s*"
        r"((?:[a-zA-Z+#.]+\s){0,3}(?:developer|engineer|designer|marketer|"
        r"manager|consultant|analyst|advisor|scientist|architect))",
        low)
    if m:
        role = " ".join(filter(None, [m.group(1), m.group(2)])).strip()

    return {
        "intent": intent,
        "target_role": role,
        "budget_funding_amount": amount.group(0).strip() if amount else None,
        "geography": geos[0].title() if geos else None,
        "key_skills": skills,
        "urgency": urgency,
        "summary": prompt.strip()[:200],
    }


async def classify_intent(prompt: str) -> dict:
    """LLM structured extraction → rule-based fallback on any failure."""
    try:
        data = await get_llm().complete_json(
            system="You classify B2B natural-language requests. "
                   "intent must be one of: " + ", ".join(INTENT_TYPES),
            user=f"Classify and extract parameters from this request "
                 f"(may be in any language — translate entities to English):\n\n{prompt}",
            schema=_Extraction)
        out = data.model_dump()
        if out["intent"] not in INTENT_TYPES:
            out["intent"] = "CUSTOM_GROWTH_REQUEST"
        return out
    except Exception as e:
        log.warning("intent LLM classification failed (%s) — rule fallback", e)
        return _classify_rules(prompt)


# ------------------------------------------------------------ events


def _event(prompt: IntentPrompt, step: str, detail: str = "") -> None:
    """Append a progress event (worker flushes each append so SSE sees it)."""
    evs = list(prompt.progress_events or [])
    evs.append({"step": step, "detail": detail,
                "ts": datetime.now(timezone.utc).isoformat()})
    prompt.progress_events = evs


# ------------------------------------------------------------ matching


def _keywords(params: dict) -> set[str]:
    words: set[str] = set()
    for f in ("target_role", "geography", "summary"):
        v = params.get(f)
        if v:
            words.update(w for w in re.findall(r"[a-zA-Z+#.]+", str(v).lower())
                         if len(w) > 2)
    words.update(str(s).lower() for s in params.get("key_skills") or [])
    return words


def _kw_score(kws: set[str], text: str) -> float:
    if not kws or not text:
        return 0.0
    low = text.lower()
    hits = sum(1 for w in kws if w in low)
    return min(1.0, hits / max(3, len(kws) * 0.6))


async def _gather_candidates(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    params: dict, pvec: list[float] | None,
) -> list[dict]:
    """Hybrid retrieve → [{entity_type, data, vec_score, kw_score}]."""
    intent = params.get("intent") or "CUSTOM_GROWTH_REQUEST"
    kws = _keywords(params)
    cands: list[dict] = []

    listings = (await session.scalars(select(MarketplaceListing).where(
        MarketplaceListing.status == ListingStatus.ACTIVE,
        MarketplaceListing.tenant_id != tenant_id,
    ).limit(CANDIDATE_LIMIT))).all()
    for l in listings:
        text = f"{l.title} {l.description} {l.target_icp or ''}"
        cands.append({
            "entity_type": "listing",
            "id": str(l.id),
            "name": l.company_name or l.title,
            "domain": l.company_domain,
            "summary": l.description[:400],
            "context": f"{l.listing_type.value}: {text}"[:600],
            "vec": cosine(pvec, l.embedding),
            "kw": _kw_score(kws, text),
        })

    intel = (await session.scalars(select(CompanyIntelligence).limit(
        CANDIDATE_LIMIT))).all()
    ci_type = {"FUNDING_INVESTMENT": "investor",
               "VENDOR_PARTNERSHIP": "vendor"}.get(intent, "vendor")
    for c in intel:
        text = f"{c.company_name or ''} {c.industry or ''} " \
               f"{c.business_summary or ''} {' '.join(c.tech_stack or [])}"
        cands.append({
            "entity_type": ci_type,
            "id": str(c.id), "name": c.company_name or c.domain,
            "domain": c.domain,
            "summary": (c.business_summary or "")[:400],
            "context": text[:600],
            "vec": cosine(pvec, c.summary_embedding),
            "kw": _kw_score(kws, text),
        })

    if intent == "TALENT_ACQUISITION":
        prospects = (await session.scalars(select(DiscoveredProspect).where(
            DiscoveredProspect.tenant_id == tenant_id,
        ).limit(CANDIDATE_LIMIT))).all()
        role_words = set(re.findall(
            r"[a-zA-Z+#.]+", (params.get("target_role") or "").lower()))
        for p in prospects:
            text = f"{p.first_name or ''} {p.last_name or ''} " \
                   f"{p.title or ''} {p.company_name or ''} " \
                   f"{p.company_domain or ''}"
            kw = _kw_score(kws, text)
            # role-term bonus: prospect titles aren't stored separately;
            # key_skills hits count double for talent searches
            role_hit = bool(role_words & kws) and kw > 0
            cands.append({
                "entity_type": "candidate",
                "id": str(p.id),
                "name": " ".join(filter(None, [p.first_name, p.last_name]))
                        or p.company_name or p.company_domain or "Prospect",
                "domain": p.company_domain,
                "summary": f"{p.company_name or ''} — {p.corporate_email or 'no email'}",
                "context": text[:600],
                "vec": 0.0,
                "kw": min(1.0, kw * (1.5 if role_hit else 1.0)),
            })
    return cands


# ------------------------------------------------------------ actions


_ACTION_FOR = {
    "listing": "book_call",
    "candidate": "send_pitch",
    "investor": "book_call",
    "vendor": "send_pitch",
}


class _RankItem(BaseModel):
    name: str
    score: float
    reasoning: str


class _RankBatch(BaseModel):
    ranked: list[_RankItem]


async def _rerank(prompt_text: str, params: dict,
                  cands: list[dict]) -> dict[str, tuple[float, str]]:
    """LLM batch rerank → {name: (score_0_100, reasoning)}; empty on failure."""
    lines = [
        f"{i+1}. [{c['entity_type']}] {c['name']} "
        f"(domain: {c.get('domain') or 'n/a'})\n   {c['context']}"
        for i, c in enumerate(cands[:12])]
    try:
        data = await get_llm().complete_json(
            system="You rank B2B match candidates for a user's request. "
                   "Score real fit 0-100 and give one crisp reason.",
            user=f"Request: {prompt_text}\n\nIntent: {params.get('intent')}\n"
                 f"Parameters: {params}\n\nCandidates:\n"
                 + "\n".join(lines)
                 + "\n\nFill 'ranked' — one entry per candidate, best first.",
            schema=_RankBatch)
        return {r.name: (min(100.0, max(0.0, r.score)), r.reasoning)
                for r in data.ranked}
    except Exception as e:
        log.warning("intent rerank failed: %s", e)
        return {}


# ------------------------------------------------------------ orchestration


async def run_orchestration(
    session: AsyncSession, *, prompt_id: uuid.UUID, tenant_id: uuid.UUID,
) -> list[IntentMatchResult]:
    prompt = await session.get(IntentPrompt, prompt_id)
    if not prompt:
        return []

    async def emit(step: str, detail: str = "") -> None:
        _event(prompt, step, detail)
        await session.flush()
        await session.commit()

    try:
        await emit("parsing", "Parsing intent…")
        params = await classify_intent(prompt.raw_prompt)
        prompt.classified_intent = params["intent"]
        prompt.extracted_parameters = params
        await emit("classified",
                   f"Intent: {params['intent']}" +
                   (f" — role: {params['target_role']}"
                    if params.get("target_role") else "") +
                   (f" — geo: {params['geography']}"
                    if params.get("geography") else "") +
                   (f" — budget: {params['budget_funding_amount']}"
                    if params.get("budget_funding_amount") else ""))

        await emit("embedding", "Generating prompt embedding…")
        pvec = await embed_text(prompt.raw_prompt)
        prompt.prompt_embedding = pvec
        await emit("embedded",
                   "Embedding ready" if pvec else
                   "Embedding provider unavailable — keyword matching active")

        await emit("searching", "Searching vector DB…")
        cands = await _gather_candidates(
            session, tenant_id=tenant_id, params=params, pvec=pvec)
        scored = sorted(
            cands, key=lambda c: 0.65 * c["vec"] + 0.35 * c["kw"],
            reverse=True)
        top = [c for c in scored
               if (c["vec"] > 0.15 or c["kw"] > 0.2)][:TOP_MATCHES]
        await emit("searched", f"{len(top)} strong candidates from "
                               f"{len(cands)} scanned")

        if len(top) < MATCH_THRESHOLD:
            domains = re.findall(
                r"\b(?:[a-z0-9-]+\.)+(?:com|io|ai|net|org|co)\b",
                prompt.raw_prompt.lower())
            if domains:
                from app.workers.tasks import enrich_company_task
                for d in set(domains):
                    enrich_company_task.delay(d)
                await emit("enriching",
                           f"Internal matches thin — enriching {len(set(domains))} "
                           f"named domain(s) into the moat")
            else:
                await emit("thin",
                           "Few internal matches — results reflect best "
                           "available internal data")

        await emit("ranking", "Ranking candidates…")
        reranked = await _rerank(prompt.raw_prompt, params, top)

        results: list[IntentMatchResult] = []
        for c in top:
            base = round(0.65 * c["vec"] + 0.35 * c["kw"], 3)
            llm = reranked.get(c["name"])
            score = round(0.5 * base + 0.5 * (llm[0] / 100), 3) if llm else base
            reason = llm[1] if llm else (
                f"Semantically aligned with your "
                f"{(params.get('intent') or 'request').lower().replace('_', ' ')}"
                f" — {c['entity_type']} match")
            r = IntentMatchResult(
                tenant_id=tenant_id, prompt_id=prompt_id,
                matched_entity_type=c["entity_type"],
                matched_entity_data={
                    "id": c["id"], "name": c["name"],
                    "domain": c.get("domain"), "summary": c["summary"],
                },
                match_score=min(1.0, max(0.0, score)),
                match_reasoning=reason,
                recommended_action=_ACTION_FOR.get(
                    c["entity_type"], "export_lead"),
            )
            session.add(r)
            results.append(r)

        prompt.status = "completed"
        await emit("done", f"{len(results)} ranked matches ready")
        return results

    except Exception as e:
        log.exception("orchestration failed for prompt %s", prompt_id)
        prompt.status = "failed"
        _event(prompt, "error", str(e)[:300])
        await session.commit()
        raise
