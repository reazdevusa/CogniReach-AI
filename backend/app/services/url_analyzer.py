"""Target-app analyzer — "what are you selling?" derived from a URL.

The user points the scout at ANY application URL — including localhost or
private addresses, since this is their own deployment analyzing their own
product page on their machine. When the URL is unreachable, auth-gated, or
too thin, `needs_manual` is flagged and the user's pasted context text takes
over — the agent never gets blocked by a login wall.

Safety bounds: http/https only, GET, 15s timeout, ~1.5MB body cap. In a
hosted deployment set ANALYZE_BLOCK_PRIVATE=1 to refuse loopback/RFC1918
targets (SSRF hardening); default off because localhost analysis is an
intended feature here.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from app.config import settings

MAX_BODY = 1_500_000

# keyword tables for the no-LLM fallback — decent defaults, not deep inference
_ROLE_HINTS = {
    "agency": ["Founder", "CEO", "Managing Director", "Head of Growth"],
    "saas": ["Founder", "CEO", "CTO", "VP Product", "Head of Engineering"],
    "ecommerce": ["Founder", "Owner", "Head of Ecommerce", "Marketing Director"],
    "sales": ["VP Sales", "Head of Sales", "CRO", "Sales Director", "Founder"],
    "marketing": ["CMO", "Marketing Director", "Head of Marketing", "Founder"],
    "crm": ["VP Sales", "RevOps", "Head of Sales", "Founder"],
    "recruit": ["Founder", "CEO", "Head of Talent", "Recruiting Manager"],
    "fintech": ["Founder", "CEO", "CFO", "Head of Finance"],
    "ai": ["CTO", "VP Engineering", "Head of AI", "Founder"],
    "security": ["CISO", "CTO", "Head of Security", "Founder"],
    "health": ["Founder", "CEO", "Practice Manager", "Clinical Director"],
    "education": ["Founder", "CEO", "Head of Admissions", "Program Director"],
}
_INDUSTRY_HINTS = {
    "agency": ["marketing agency", "consulting", "b2b services"],
    "saas": ["software", "saas", "technology"],
    "ecommerce": ["ecommerce", "retail", "d2c"],
    "sales": ["sales", "b2b services"],
    "marketing": ["marketing", "advertising"],
    "crm": ["software", "sales"],
    "recruit": ["staffing", "recruiting", "hr"],
    "fintech": ["fintech", "finance", "accounting"],
    "ai": ["artificial intelligence", "software", "technology"],
    "security": ["cybersecurity", "software"],
    "health": ["healthcare", "clinics", "wellness"],
    "education": ["education", "edtech", "training"],
}
_NEED_HINTS = {
    "lead generation": "lead generation", "outbound": "outbound", "sales": "sales team",
    "marketing": "demand generation", "recruit": "hiring", "appointments": "appointment setting",
    "onboarding": "customer onboarding", "support": "support team", "automation": "automation",
    "analytics": "data analyst", "scheduling": "scheduling", "billing": "billing",
}


class TargetProfile(BaseModel):
    """Structured derivation of the offer + who buys it — the LLM output
    contract, and the shape returned to the launcher."""
    product_summary: str = Field(description="1-2 sentence plain description of what the app does")
    offer_context: str = Field(description="How the offer should be phrased inside an invite letter")
    roles: list[str] = Field(description="Job titles most likely to buy this")
    industries: list[str] = Field(description="Industries that buy this")
    geographies: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(description="Search keywords for candidate sourcing")
    need_terms: list[str] = Field(description="Pain terms to scan prospect sites/careers for")


class AnalyzeResult(BaseModel):
    reachable: bool
    needs_manual: bool = False
    reason: str = ""
    profile: TargetProfile | None = None


def _looks_auth_walled(text: str) -> bool:
    if len(text) < 400:
        return True
    lower = text.lower()
    auth_hits = sum(lower.count(k) for k in ("sign in", "log in", "password", "username"))
    return len(text) < 1200 and auth_hits >= 2


async def fetch_url_text(url: str) -> tuple[str, dict, str]:
    """GET the URL and return (visible_text, meta, error). Never raises."""
    parsed = urlparse(url if "://" in url else f"https://{url}")
    if parsed.scheme not in ("http", "https"):
        return "", {}, "Only http(s) URLs can be analyzed."

    host = parsed.hostname or ""
    private = host in ("localhost", "127.0.0.1", "::1") or host.startswith(("192.168.", "10.", "172."))
    if private and getattr(settings, "analyze_block_private", False):
        return "", {}, "Private/local addresses are blocked on this deployment (ANALYZE_BLOCK_PRIVATE)."

    try:
        async with httpx.AsyncClient(
            timeout=15.0, follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (compatible; CogniReach-Scout/1.0)"},
        ) as c:
            r = await c.get(url if "://" in url else f"https://{url}")
            if r.status_code >= 400:
                return "", {}, f"{host or url} returned HTTP {r.status_code}"
            body = r.content[:MAX_BODY]
            try:
                # many servers mislabel utf-8 pages — try it first, then
                # honor the declared charset on decode failure
                html = body.decode("utf-8")
            except UnicodeDecodeError:
                html = body.decode(r.encoding or "utf-8", errors="replace")
    except Exception as exc:
        return "", {}, f"Couldn't reach {url} ({type(exc).__name__}: {str(exc)[:160]})"

    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    meta = {
        "title": (soup.title.string if soup.title else "") or "",
        "description": (soup.find("meta", attrs={"name": "description"})
                        or soup.find("meta", attrs={"property": "og:description"}) or {}
                       ).get("content", ""),
        "h1s": [h.get_text(strip=True) for h in soup.find_all(["h1", "h2"])][:8],
    }
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))[:18_000]
    return text, meta, ""


def _heuristic_profile(text: str, meta: dict, extra: str) -> TargetProfile:
    """No-LLM fallback — keyword-driven profile from page copy + user notes."""
    hay = _norm = re.sub(r"\s+", " ", (text + " " + " ".join(meta.get("h1s", [])) + " "
                                     + meta.get("description", "") + " " + extra).lower())
    roles: list[str] = ["Founder", "CEO"]
    industries: list[str] = []
    seen: set[str] = set()
    for key, rs in _ROLE_HINTS.items():
        if key in hay and key not in seen:
            roles = rs
            industries = _INDUSTRY_HINTS[key]
            seen.add(key)
    summary = meta.get("description") or (meta.get("h1s") or [meta.get("title", "")])[0] or text[:160]
    summary = summary.strip()[:300] or "A software product analyzed from the provided URL."
    need_terms = [v for k, v in _NEED_HINTS.items() if k in hay]
    keywords = [w for w in re.findall(r"[a-z]{4,}", hay[:4000])
                if w not in ("the", "and", "with", "your", "that", "this", "from", "have", "will")][:12]
    return TargetProfile(
        product_summary=summary,
        offer_context=f"{summary} — we help teams get more of it done with less manual work.",
        roles=roles, industries=industries or ["b2b services"],
        geographies=["United States"],
        keywords=list(dict.fromkeys(keywords))[:10],
        need_terms=need_terms or ["hiring", "manual", "spreadsheet"],
    )


async def analyze_target(url: str, extra_context: str = "") -> AnalyzeResult:
    """Fetch → extract → LLM-derive (or heuristic fallback). Public entrypoint."""
    text, meta, err = await fetch_url_text(url)
    if err:
        return AnalyzeResult(reachable=False, needs_manual=True, reason=err)
    # error pages can arrive with status 200 — don't ingest them as product copy
    if re.search(
        r"(?i)(detailed error|internal server error|page not found|"
        r"404 not found|403 forbidden|502 bad gateway|503 service "
        r"unavailable|error\s*-\s*\d{3})",
        (meta.get("title") or "") + " " + text[:200],
    ):
        return AnalyzeResult(
            reachable=False, needs_manual=True,
            reason=f"Got an error page: {(meta.get('title') or text[:80])[:80]}")
    if _looks_auth_walled(text) and not extra_context.strip():
        return AnalyzeResult(
            reachable=True, needs_manual=True,
            reason="The page looks login-gated or too thin to analyze — paste details "
                   "(features, pricing, target market) in the notes field and analyze again.")
    if _looks_auth_walled(text) and extra_context.strip():
        text = extra_context  # the pasted notes ARE the source of truth

    user = (
        f"TARGET URL: {url}\n"
        f"TITLE: {meta.get('title', '')}\nDESCRIPTION: {meta.get('description', '')}\n"
        f"HEADINGS: {meta.get('h1s', [])}\n\n"
        f"PAGE TEXT:\n{text[:14000]}\n\n"
        f"USER'S OWN NOTES (treat as ground truth — fills gaps the page can't show):\n"
        f"{extra_context[:6000] or '(none)'}"
    )
    try:
        from app.services.llm import get_llm
        profile = await get_llm().complete_json(
            "You analyze a product/app page and derive who would BUY it — the "
            "ideal customer profile for outbound prospecting. Use only what's "
            "evidenced on the page plus the user's notes. Reply strict JSON.",
            user, TargetProfile, max_tokens=900,
        )
        return AnalyzeResult(reachable=True, profile=profile)
    except Exception:
        # no LLM / quota — heuristic still produces a usable profile
        return AnalyzeResult(reachable=True, profile=_heuristic_profile(text, meta, extra_context))
