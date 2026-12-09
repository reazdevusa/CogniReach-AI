"""Prospect Scout engine — find people who NEED the tenant's product.

Pipeline per discovery run:
  1. Source candidates — the tenant's configured licensed provider
     (Apollo/PDL/ZoomInfo/Cognism BYOK), or a LinkedIn search via Apify.
  2. Signal scan — company homepage + careers/jobs pages + public news are
     scanned for concrete "they need this" evidence (hiring outbound reps,
     running outbound manually, growth events, existing tooling gaps).
  3. Score — heuristic need/fit scores first (always, no LLM), then the
     Prospect Scout agent refines need_score and writes a plain-English read.
  4. Invite — shortlisted prospects get a letter drafted by the agent, then
     are promoted to real Leads + approved Pitches so the normal dispatch
     machinery (mailbox rotation, caps, suppression, unsubscribe, tracking)
     sends them — replies still hit the circuit breaker.
"""
from __future__ import annotations

import asyncio
import re
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import (
    Campaign, CampaignStatus, Channel, DiscoveredProspect, DiscoveryRun,
    DispatchStatus, Lead, OutreachPitch, ProspectStatus, Tenant,
)
from app.services import dedup, suppression
from app.services.credits import InsufficientCredits, debit
from app.services.proxy_guard import get_http
from app.services.providers import (
    ProviderLead, ProviderQuery, configured_providers, resolve_provider,
)
from app.services.scraper import DomainProfiler, NewsAgent

# ---------------------------------------------------------------- need signals
# Each pattern: terms scanned across site/careers text, weight on need_score.

SIGNAL_PATTERNS: list[dict] = [
    {
        "type": "hiring_outbound",
        "phrase": "is hiring outbound reps",
        "label": "Hiring outbound reps",
        "weight": 30,
        "terms": ["sdr", "bdr", "sales development representative",
                  "business development representative", "outbound sales",
                  "appointment setter", "cold caller", "lead generation specialist"],
        "scope": "careers",
    },
    {
        "type": "hiring_growth",
        "phrase": "is scaling the sales team",
        "phrase": "is scaling the sales team",
        "label": "Scaling the sales team",
        "weight": 20,
        "terms": ["account executive", "sales manager", "head of sales",
                  "vp of sales", "growth manager", "demand generation"],
        "scope": "careers",
    },
    {
        "type": "manual_outbound",
        "phrase": "sells through outbound",
        "phrase": "sells through outbound",
        "label": "Sells via outbound",
        "weight": 25,
        "terms": ["lead generation", "appointment setting", "cold outreach",
                  "outbound", "prospecting", "cold email", "demand generation",
                  "sales development"],
        "scope": "site",
    },
    {
        "type": "agency_model",
        "phrase": "runs a client-service business",
        "phrase": "runs a client-service business",
        "label": "Agency / service business",
        "weight": 15,
        "terms": ["our clients", "case stud", "we help ", "client results",
                  "agency", "consulting", "services"],
        "scope": "site",
    },
    {
        "type": "competitor_stack",
        "phrase": "already invests in outbound tooling",
        "phrase": "already invests in outbound tooling",
        "label": "Already buys outbound tooling",
        "weight": 25,
        "terms": ["instantly", "lemlist", "apollo.io", "outreach.io",
                  "salesloft", "reply.io", "smartlead", "woodpecker"],
        "scope": "site",
    },
    {
        "type": "has_crm",
        "phrase": "invests in its sales stack",
        "phrase": "invests in its sales stack",
        "label": "Invests in sales stack",
        "weight": 10,
        "tech": {"HubSpot", "Salesforce", "Segment"},
        "scope": "tech",
    },
]

DECISION_MAKER_TITLES = (
    "founder", "co-founder", "ceo", "owner", "president", "cro",
    "vp sales", "vp of sales", "head of sales", "head of growth",
    "director of sales", "sales director", "revops", "revenue",
    "chief revenue", "managing director", "partner",
)

NEWS_CATEGORIES = {"funding": ("Funding / growth event", 15, "just landed funding"),
                   "hiring": ("Expansion hiring", 12, "is expanding headcount"),
                   "product_launch": ("Product launch momentum", 10, "just launched something new")}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower())


def detect_signals(
    site_text: str,
    careers_text: str,
    tech_stack: list[str],
    news: list,
    title: str | None,
    extra_terms: list[str],
) -> list[dict]:
    """Pure heuristic scan — returns [{type,label,detail,evidence}]."""
    signals: list[dict] = []
    seen: set[str] = set()

    def add(sig_type: str, label: str, weight: int, detail: str, evidence: str,
            phrase: str = "") -> None:
        if sig_type in seen:
            return
        seen.add(sig_type)
        sig = {"type": sig_type, "label": label, "weight": weight,
               "detail": detail, "evidence": evidence[:280]}
        if phrase:
            sig["phrase"] = phrase
        signals.append(sig)

    site, careers = _norm(site_text), _norm(careers_text)
    for pat in SIGNAL_PATTERNS:
        scope_text = careers if pat["scope"] == "careers" else site
        if pat["scope"] == "tech":
            hits = sorted(set(tech_stack) & pat["tech"])
            if hits:
                add(pat["type"], pat["label"], pat["weight"],
                    f"Stack includes {', '.join(hits)}", ", ".join(hits),
                    pat.get("phrase", ""))
            continue
        for term in pat["terms"]:
            idx = scope_text.find(term)
            if idx != -1:
                evidence = (careers if pat["scope"] == "careers" else site)[
                    max(0, idx - 60): idx + len(term) + 60]
                add(pat["type"], pat["label"], pat["weight"],
                    f"Found '{term}' on their {'careers page' if pat['scope'] == 'careers' else 'website'}",
                    evidence, pat.get("phrase", ""))
                break

    for n in news or []:
        cat = getattr(n, "category", None) or n.get("category", "")
        if cat in NEWS_CATEGORIES:
            label, weight, phrase = NEWS_CATEGORIES[cat]
            headline = getattr(n, "headline", None) or n.get("headline", "")
            add(f"news_{cat}", label, weight, f"Recent news: {headline}", headline, phrase)

    for term in extra_terms:
        t = term.strip().lower()
        if not t:
            continue
        hay = site + " " + careers
        idx = hay.find(t)
        if idx != -1:
            add(f"custom_{t[:24]}", f"Mentions '{term.strip()}'", 12,
                "Custom need-term matched", hay[max(0, idx - 60): idx + len(t) + 60],
                f"talks about {term.strip()}")

    t = _norm(title or "")
    if any(k in t for k in DECISION_MAKER_TITLES):
        add("decision_maker", "Decision-maker title", 15,
            f"Title '{title}' can sign off a purchase", title or "",
            "owns the buying decision")
    return signals


def score_prospect(prospect: DiscoveredProspect, query: dict, signals: list[dict]) -> tuple[int, int]:
    """(need_score, fit_score) 0-100. Pure function — no LLM dependency."""
    need = min(100, sum(s.get("weight", 0) for s in signals))
    fit = 40  # baseline — they surfaced in a filtered provider search
    title = _norm(prospect.title or "")
    if any(k in title for k in DECISION_MAKER_TITLES):
        fit += 20
    roles = " ".join(str(r).lower() for r in query.get("roles") or [])
    if roles and any(w and w in roles for w in title.split()):
        fit += 15
    industries = [str(i).lower() for i in query.get("industries") or []]
    comp = _norm(f"{prospect.company_name or ''} {prospect.company_domain or ''}")
    if any(i in comp for i in industries if i):
        fit += 15
    if any(s["type"].startswith(("hiring", "news_", "custom_")) or s["type"] == "competitor_stack"
           for s in signals):
        fit += 10
    return need, min(100, fit)


# ---------------------------------------------------------------- sourcing


async def _candidates_via_provider(session: AsyncSession, tenant_id, query: dict) -> tuple[list[ProviderLead], str]:
    names = [query["provider"]] if query.get("provider") else sorted(await configured_providers(session, tenant_id))
    last_err: Exception | None = None
    for name in names:
        try:
            provider = await resolve_provider(session, tenant_id, name)
            leads = await provider.search(ProviderQuery(
                roles=query.get("roles") or [], seniority=query.get("seniority") or [],
                geographies=query.get("geographies") or [], industries=query.get("industries") or [],
                company_size_min=query.get("company_size_min"), company_size_max=query.get("company_size_max"),
                keywords=query.get("keywords") or [], max_results=query.get("max_results") or 25,
            ))
            return leads, name
        except Exception as exc:  # try the next configured provider
            last_err = exc
    if last_err is not None and names:
        raise last_err
    return [], ""


async def _candidates_via_linkedin(query: dict) -> list[ProviderLead]:
    """Fallback when no B2B provider is keyed: scrape a LinkedIn people
    search built from roles + keywords via Apify."""
    from apify_client import ApifyClientAsync

    terms = " ".join((query.get("roles") or [])[:4] + (query.get("keywords") or [])[:4]).strip()
    if not terms:
        terms = "founder"
    client = ApifyClientAsync(settings.apify_api_token)
    run = await client.actor("johnvc/linkedin-people-search-api").call(
        run_input={
            "keywords": terms,
            "maxResults": min(query.get("max_results") or 25, 100),
            # Name, headline and employer are enough here, so skip the per-profile read.
            "enrichProfiles": False,
        }
    )
    items = [i async for i in client.dataset(run["defaultDatasetId"]).iterate_items()]
    leads: list[ProviderLead] = []
    for i in items:
        if i.get("resultType") == "error" or not i.get("profileUrl"):
            continue
        first, _, last = (i.get("fullName") or "").partition(" ")
        leads.append(ProviderLead(
            first_name=first or None, last_name=last or None,
            corporate_email=None, linkedin_url=i["profileUrl"],
            title=i.get("currentTitle") or i.get("headline"), company_name=i.get("currentCompany"),
        ))
    return leads


SITE_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
JUNK_EMAIL_HINTS = ("example.", "@sentry", "wixpress", "@2x", "@3x", ".png",
                    ".jpg", ".jpeg", ".webp", ".svg", ".gif", "godaddy",
                    "@your-", "@domain.", "u003", "email@", "name@", "@wix.com")


def _deobfuscate(text: str) -> str:
    """Unmask common email obfuscation: 'name [at] site (dot) com' etc."""
    t = re.sub(r"\s*(?:\[|\()\s*at\s*(?:\]|\))\s*", "@", text, flags=re.I)
    t = re.sub(r"\s*(?:\[|\()\s*dot\s*(?:\]|\))\s*", ".", t, flags=re.I)
    return t


def _decode_cfemail(cf: str) -> str | None:
    """Cloudflare email protection: each byte XOR'd with the first byte."""
    try:
        raw = bytes.fromhex(cf)
        return "".join(chr(b ^ raw[0]) for b in raw[1:]) or None
    except Exception:
        return None


CONTACT_PATHS = ("", "/contact", "/contact-us", "/about", "/about-us",
                 "/team", "/our-team", "/leadership", "/company",
                 "/impressum", "/support")
CONTACT_LINK_RE = re.compile(r"contact|about|team|people|staff|leader|impressum", re.I)
# same-domain links that point at a single company's profile page on a
# directory / job board: /companies/acme-123, /directory/acme, /members/acme
COMPANY_PROFILE_RE = re.compile(
    r"/(compan(?:y|ies)|director(?:y|ies)|members?|employers?|vendors?|"
    r"agencies|listings?|organizations?)/[\w.\-]{2,}/?$", re.I)
# listing/index pages of a directory — /companies, /directory, /members
LISTING_LINK_RE = re.compile(
    r"/(compan(?:y|ies)|director(?:y|ies)|members?|employers?|vendors?|"
    r"agencies|listings?|organizations?)/?$", re.I)
# company websites shown as plain text on profile pages (🔗 acme.com)
BARE_DOMAIN_RE = re.compile(
    r"\b([a-z0-9][a-z0-9\-]{1,58}\.(?:com|net|org|io|ai|co|us|uk|ca|de|fr|es|"
    r"it|nl|au|consulting|agency|digital|group|partners|services|solutions|"
    r"ventures|capital|tech|app|dev|cloud|global|world|biz|llc|inc))\b", re.I)
# phone/mobile numbers — tel: links are exact; text matches need a digit
# run long enough to be a real number (dates/IDs get filtered below)
PHONE_RE = re.compile(
    r"(?<![\w.])(?:\+\d{1,3}[\s\-.]?)?(?:\(\d{1,4}\)[\s\-.]?)?"
    r"\d{2,4}[\s\-.]\d{3,4}(?:[\s\-.]\d{3,5})?(?![\w.])")


def _clean_phone(raw: str) -> str:
    """Normalize a phone candidate to a display form, or '' if it can't be
    a real number (dates, IDs, decimals — 7-15 digits per E.164)."""
    digits = re.sub(r"\D", "", raw)
    if not (7 <= len(digits) <= 15):
        return ""
    return raw.strip()[:40]


async def _hunt_email_via_search(domain: str) -> set[str]:
    """Ask search engines for published '@domain' addresses — surfaces
    contact pages, PDFs and press kits our path guesses missed."""
    from urllib.parse import quote_plus
    http = get_http()
    found: set[str] = set()
    for q in (f'"@{domain}"', f"{domain} email contact"):
        try:
            r = await asyncio.wait_for(
                http.get(
                    f"https://www.bing.com/search?q={quote_plus(q)}&count=30&mkt=en-US",
                    domain="www.bing.com"), timeout=20)
        except Exception:
            continue
        if r.status_code != 200 or not r.text:
            continue
        for e in SITE_EMAIL_RE.findall(_deobfuscate(r.text)):
            e = e.lower()
            local, _, host = e.partition("@")
            # regex artifacts like %22@domain (encoded quotes in result URLs)
            if not local or local.startswith("%") or "%" in local:
                continue
            if host == domain or host.endswith("." + domain):
                found.add(e)
        if found:
            break
    return {e for e in found if not any(b in e for b in JUNK_EMAIL_HINTS)}


async def _resolve_domain_via_search(company_name: str) -> str | None:
    """'Accenture Middle East' → 'accenture.com' — directory listings give
    us names even when the company site isn't linked. One bounded Bing
    query; first non-junk organic host wins."""
    import base64
    from urllib.parse import parse_qs, quote_plus, unquote, urlparse
    from bs4 import BeautifulSoup
    http = get_http()
    engines = (
        ("https://html.duckduckgo.com/html/?q=",
         "html.duckduckgo.com", "a.result__a[href]"),
        ("https://www.google.com/search?num=10&hl=en&q=",
         "www.google.com", "#rso a[href], #search a[href]"),
    )
    anchors = []
    soup = None
    for base, eng, sel in engines:
        try:
            r = await asyncio.wait_for(http.get(
                base + quote_plus(f"{company_name} company"),
                domain=eng), timeout=15)
        except Exception:
            continue
        if r.status_code != 200 or not r.text:
            continue
        soup = BeautifulSoup(r.text, "lxml")
        anchors = soup.select(sel) or soup.select("a[href]")
        if anchors:
            break
    if not anchors:
        return None
    flat_name = _clean_name(company_name)          # "rolandberger"
    toks = [_clean_name(t) for t in company_name.split()]
    toks = [t for t in toks if len(t) > 2]
    for a in anchors:
        href = (a.get("href") or "").strip()
        if "bing.com/ck/a" in href:
            u = parse_qs(urlparse(href).query).get("u", [""])[0]
            if not u.startswith("a1"):
                continue
            try:
                href = base64.urlsafe_b64decode(
                    u[2:] + "=" * (-len(u[2:]) % 4)).decode()
            except Exception:
                continue
        elif "uddg=" in href:
            href = unquote(parse_qs(urlparse(href).query).get("uddg", [""])[0])
        elif href.startswith("/url?q="):
            href = unquote(parse_qs(urlparse(href).query).get("q", [""])[0])
        if not href.startswith("http"):
            continue
        host = (urlparse(href).hostname or "").lower()
        host = host[4:] if host.startswith("www.") else host
        if not host or host in DIR_JUNK_HOSTS or host in SEARCH_JUNK_DOMAINS \
                or host.endswith(JUNK_TLDS) or \
                any(host.endswith("." + j)
                    for j in DIR_JUNK_HOSTS | SEARCH_JUNK_DOMAINS):
            continue
        root = _registrable_root(host)
        flat_host = re.sub(r"[^a-z]", "", host)
        title_flat = _clean_name(a.get_text(" "))
        # accept when the result title IS the company ('Roland Berger |
        # consulting firm' → rolandberger.com) — domain-only matching
        # confuses roland.com (music gear) with rolandberger.com
        if flat_name and flat_name in title_flat:
            return root
        # or every name token embedded in the host itself
        if toks and all(t in flat_host for t in toks):
            return root
    return None


async def _resolve_domain_by_guess(company_name: str) -> str | None:
    """Search engines rate-limit — deterministic fallback: guess candidate
    domains from the name and VERIFY by fetching. 'Roland Berger' →
    rolandberger.com (title check proves it's the right site)."""
    from urllib.parse import urlparse
    from bs4 import BeautifulSoup
    toks = [t for t in (_clean_name(w) for w in company_name.split()) if t]
    if not toks:
        return None
    flat_name = "".join(toks)
    cands = [f"{flat_name}.com"]
    if len(toks) >= 3:
        cands.append(f"{toks[0]}{toks[1]}.com")      # baker tilly advisory → bakertilly
        cands.append(f"{flat_name}.io")
    if len(toks) <= 2:
        cands.append(f"{toks[0]}.com")              # slalom, eversana, gep
    http = get_http()
    for cand in list(dict.fromkeys(cands))[:4]:
        try:
            r = await asyncio.wait_for(
                http.get(f"https://{cand}", domain=cand), timeout=15)
        except Exception:
            continue
        if r.status_code != 200 or not r.text:
            continue
        final = (urlparse(str(r.url)).hostname or cand).removeprefix("www.")
        if _registrable_root(final) != _registrable_root(cand):
            continue   # parked/for-sale redirect (→ hugedomains.com, a church…)
        soup = BeautifulSoup(r.text[:200_000], "lxml")
        head = _clean_name(" ".join(filter(None, [
            (soup.title.get_text(" ") if soup.title else ""),
            (soup.find("meta", attrs={"name": "description"}) or {})
                .get("content", ""),
            " ".join(h.get_text(" ", strip=True)
                     for h in soup.select("h1")[:3])])))
        body = _clean_name(soup.get_text(" ")[:4000])
        # the company's own site carries its name — full name in the head,
        # or brand in head + the full name appearing on-page
        if flat_name in head or (toks[0] in head and (
                len(toks) == 1 or flat_name in body
                or any(t in body for t in toks[1:]))):
            return _registrable_root(final)
    return None


# Infra/CDN/social hosts that appear as outbound links on every site —
# never directory-listed companies.
DIR_JUNK_HOSTS = {
    "fonts.googleapis.com", "fonts.gstatic.com", "ajax.googleapis.com",
    "cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com", "code.jquery.com",
    "maxcdn.bootstrapcdn.com", "stackpath.bootstrapcdn.com", "cloudflare.com",
    "google.com", "google-analytics.com", "googletagmanager.com",
    "googleapis.com", "gstatic.com", "googleadservices.com", "doubleclick.net",
    "facebook.com", "twitter.com", "x.com", "instagram.com", "linkedin.com",
    "youtube.com", "tiktok.com", "pinterest.com", "wa.me", "whatsapp.com",
    "t.me", "telegram.me", "maps.google.com", "w3.org", "schema.org",
    "w3c.github.io", "gravatar.com", "wordpress.org", "wordpress.com",
    "creativecommons.org", "github.com", "apple.com", "play.google.com",
    "apps.apple.com", "itunes.apple.com", "spotify.com", "vimeo.com",
    "discord.com", "slack.com", "zoom.us", "calendly.com", "hubspot.com",
    "mailchimp.com", "stripe.com", "paypal.com", "shopify.com",
}


# compound-TLD handling for registrable-root comparison (acme.co.uk etc.)
_CC_TLDS = frozenset("uk au nz za jp br in il mx ar cl co pe ve".split())
_COMPOUND_SLS = frozenset("co com org net ac gov edu".split())


def _registrable_root(host: str) -> str:
    parts = host.split(".")
    n = 3 if len(parts) >= 3 and parts[-1] in _CC_TLDS \
        and parts[-2] in _COMPOUND_SLS else 2
    return ".".join(parts[-n:])


def _harvestable_host(href: str, domain: str) -> str | None:
    """External business domain worth scanning, or None."""
    from urllib.parse import urlparse
    if not href.startswith("http"):
        return None
    host = (urlparse(href).hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    if not host:
        return None
    # same registrable root (foo.bar.com vs baz.bar.com) — sibling
    # subdomains of the scanned site are its own property, not leads
    root = _registrable_root(domain)
    if host == domain or host == root or \
            host.endswith("." + domain) or host.endswith("." + root):
        return None
    if host in DIR_JUNK_HOSTS or host in SEARCH_JUNK_DOMAINS or \
            host.endswith(JUNK_TLDS) or \
            any(host.endswith("." + j) for j in DIR_JUNK_HOSTS | SEARCH_JUNK_DOMAINS):
        return None
    return host


async def _scan_site_contacts(domain: str,
                              dir_out: set[str] | None = None,
                              phones_out: set[str] | None = None,
                              names_out: set[str] | None = None) -> list[ProviderLead]:
    """Scan one company's site for published contacts — mailto links,
    emails (incl. Cloudflare-obfuscated + [at]-masked), tel: links and
    phone numbers, LinkedIn profiles. Follows contact-ish nav links, mines
    sitemap.xml, then falls back to a search-engine email hunt. When the
    site turns out to be a directory/job board (>=4 distinct external
    company domains on one page), the listed domains land in `dir_out`
    for harvesting. ~75s max per domain."""
    from bs4 import BeautifulSoup
    http = get_http()
    emails: set[str] = set()
    profiles: set[str] = set()
    phones: set[str] = set()
    company = ""
    deadline = time.monotonic() + 75
    paths = list(CONTACT_PATHS)
    seen_paths: set[str] = set()
    fetched_once = False
    scheme = "https"
    # (path, is_company_profile) — profile pages' outbound link IS the
    # listed company, so a single external host there is already a lead
    queue: list[tuple[str, bool]] = [(p, False) for p in paths]
    while queue:
        path, is_profile = queue.pop(0)
        if path in seen_paths or time.monotonic() > deadline:
            continue
        seen_paths.add(path)
        try:
            r = await asyncio.wait_for(
                http.get(f"{scheme}://{domain}{path}", domain=domain), timeout=25)
        except Exception:
            if not fetched_once and scheme == "https":
                scheme = "http"          # some sites still redirect http→https badly
                queue.insert(0, (path, is_profile))
            continue
        fetched_once = True
        if r.status_code != 200 or not r.text:
            continue
        soup = BeautifulSoup(r.text, "lxml")
        page_hosts: set[str] = set()
        page_profiles: set[str] = set()   # same-domain company-profile links
        for a in soup.select("a[href]"):
            href = (a.get("href") or "").strip()
            low = href.lower()
            if low.startswith("mailto:"):
                m = SITE_EMAIL_RE.search(href)
                if m:
                    emails.add(m.group(0).lower())
                continue
            if low.startswith("tel:"):
                ph = _clean_phone(href[4:])
                if ph:
                    phones.add(ph)
                continue
            if "linkedin.com/in/" in href:
                profiles.add(href.split("?")[0])
                continue
            ext = _harvestable_host(href, domain)
            if ext:
                page_hosts.add(ext)
            # same-domain link → normalize to a path, then classify
            inner = ""
            if href.startswith("/"):
                inner = href.split("?")[0]
            elif low.startswith("http") and domain in low:
                inner = "/" + href.split(domain, 1)[-1].lstrip("/")
                inner = inner.split("?")[0]
            if inner:
                if COMPANY_PROFILE_RE.search(inner):
                    page_profiles.add(inner)
                    if names_out is not None:
                        # card/anchor text usually IS the company name
                        nm = a.get_text(" ", strip=True)
                        # card text often appends "6 jobs" — drop counters
                        nm = re.sub(r"\s*\d+\s+jobs?\b.*$", "", nm,
                                    flags=re.I).strip()
                        if not nm or len(nm) > 60:
                            nm = re.sub(r"-\d{2,}$", "", inner.rsplit("/", 1)[-1])
                            nm = re.sub(r"[-_]+", " ", nm).strip()
                        if nm and 2 < len(nm) <= 60:
                            names_out.add(nm)
                elif path == "" and (CONTACT_LINK_RE.search(inner)
                                     or LISTING_LINK_RE.search(inner)):
                    # contact-ish + listing nav links found on the homepage
                    if inner not in seen_paths and len(queue) < 18:
                        queue.append((inner, False))
        for el in soup.select("[data-cfemail]"):
            dec = _decode_cfemail(el.get("data-cfemail") or "")
            if dec:
                emails.add(dec.lower())
        text = _deobfuscate(soup.get_text(" "))
        emails.update(e.lower() for e in SITE_EMAIL_RE.findall(text))
        if len(phones) < 6:
            phones.update(p for p in
                          (_clean_phone(m) for m in PHONE_RE.findall(text)) if p)
        if dir_out is not None:
            if is_profile:
                # company profile pages show the firm's website as plain
                # text (🔗 acme.com) — harvest text domains + link hosts
                text_hosts = {
                    h for h in (m.lower() for m in
                                BARE_DOMAIN_RE.findall(soup.get_text(" ")))
                    if _harvestable_host("https://" + h, domain)}
                dir_out.update(sorted(page_hosts | text_hosts)[:4])
            elif len(page_hosts) >= 4:
                # directory signature — listing page of company cards
                dir_out.update(sorted(page_hosts)[:12])
            if len(page_profiles) >= 4:
                # listing page → follow up to 20 company profiles — most
                # don't publish their domain, so a wider net is needed
                for pp in sorted(page_profiles)[:20]:
                    if pp not in seen_paths:
                        queue.append((pp, True))
        if not company:
            t = soup.find("title")
            if t and t.get_text(strip=True):
                company = re.split(r"[|—–\-•·]", t.get_text(" ", strip=True))[0].strip()[:120]
        if len(emails) + len(profiles) >= 8:
            break
    # sitemap often lists contact/team pages the path guesses missed
    if not emails and not profiles and time.monotonic() < deadline - 20:
        try:
            r = await asyncio.wait_for(
                http.get(f"{scheme}://{domain}/sitemap.xml", domain=domain), timeout=15)
            if r.status_code == 200:
                for loc in re.findall(r"<loc>\s*([^<]+)\s*</loc>", r.text or ""):
                    if CONTACT_LINK_RE.search(loc) and domain in loc:
                        extra = "/" + loc.split(domain, 1)[-1].lstrip("/")
                        if extra not in seen_paths and len(queue) < 18:
                            queue.append((extra.split("?")[0], False))
        except Exception:
            pass
        # process the sitemap-derived paths through the same loop
        while queue and time.monotonic() < deadline:
            path, _is_prof = queue.pop(0)
            if path in seen_paths:
                continue
            seen_paths.add(path)
            try:
                r = await asyncio.wait_for(
                    http.get(f"{scheme}://{domain}{path}", domain=domain), timeout=20)
            except Exception:
                continue
            if r.status_code != 200 or not r.text:
                continue
            soup = BeautifulSoup(r.text, "lxml")
            for a in soup.select("a[href]"):
                href = (a.get("href") or "").strip()
                if href.lower().startswith("mailto:"):
                    m = SITE_EMAIL_RE.search(href)
                    if m:
                        emails.add(m.group(0).lower())
                elif "linkedin.com/in/" in href:
                    profiles.add(href.split("?")[0])
            for el in soup.select("[data-cfemail]"):
                dec = _decode_cfemail(el.get("data-cfemail") or "")
                if dec:
                    emails.add(dec.lower())
            emails.update(e.lower() for e in
                          SITE_EMAIL_RE.findall(_deobfuscate(soup.get_text(" "))))
            if emails or profiles:
                break
    # recruiting/job-board surfaces usually live on dedicated subdomains
    if not emails and not profiles and not (dir_out and len(dir_out)) \
            and time.monotonic() < deadline - 25:
        for sub in ("jobs", "careers", "hire", "apply", "companies"):
            if time.monotonic() > deadline - 15:
                break
            try:
                r = await asyncio.wait_for(
                    http.get(f"https://{sub}.{domain}", domain=f"{sub}.{domain}"),
                    timeout=20)
            except Exception:
                continue
            if r.status_code != 200 or not r.text:
                continue
            soup = BeautifulSoup(r.text, "lxml")
            sub_hosts: set[str] = set()
            for a in soup.select("a[href]"):
                href = (a.get("href") or "").strip()
                if href.lower().startswith("mailto:"):
                    m = SITE_EMAIL_RE.search(href)
                    if m:
                        emails.add(m.group(0).lower())
                elif "linkedin.com/in/" in href:
                    profiles.add(href.split("?")[0])
                else:
                    ext = _harvestable_host(href, f"{sub}.{domain}")
                    if ext:
                        sub_hosts.add(ext)
            emails.update(e.lower() for e in
                          SITE_EMAIL_RE.findall(_deobfuscate(soup.get_text(" "))))
            if dir_out is not None and len(sub_hosts) >= 2:
                dir_out.update(sorted(sub_hosts)[:12])
                break  # found the board — no need to probe more subdomains
    if not emails and time.monotonic() < deadline - 15:
        emails.update(await _hunt_email_via_search(domain))
    emails = {e for e in emails if not any(b in e for b in JUNK_EMAIL_HINTS)}
    company = company or domain
    if phones_out is not None:
        phones_out.update(phones)
    phone = sorted(phones)[0] if phones else None
    out: list[ProviderLead] = []
    for li in sorted(profiles):
        # slug → name guess: /in/michael-maximoff → Michael Maximoff.
        # Take the segment right after /in/ so trailing locale paths
        # (/in/name-123/en) don't parse "en" as a name.
        seg = li.split("/in/", 1)[-1].split("/")
        slug = seg[0] if seg else ""
        parts = [p for p in re.split(r"[-_]", slug)
                 if p.isalpha() and len(p) > 1 and not p.isupper()]
        first = parts[0].title() if parts else None
        last = parts[-1].title() if len(parts) > 1 else None
        out.append(ProviderLead(first_name=first, last_name=last,
                                linkedin_url=li, title="Team contact",
                                phone=phone,
                                company_name=company, company_domain=domain))
    for em in sorted(emails):
        out.append(ProviderLead(corporate_email=em, title="Company contact",
                                phone=phone,
                                company_name=company, company_domain=domain))
    if not emails and not profiles:
        out.append(ProviderLead(company_name=company, company_domain=domain,
                                phone=phone))
    return out


def _clean_name(s: str | None) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def _email_pattern_match(local: str, first: str, last: str) -> str | None:
    """Which corporate pattern does this published address encode?"""
    f, l = _clean_name(first), _clean_name(last)
    if not f:
        return None
    cands = {"first": f,
             "first.last": f"{f}.{l}" if l else None,
             "firstlast": f"{f}{l}" if l else None,
             "flast": f"{f[0]}{l}" if l else None,
             "f.last": f"{f[0]}.{l}" if l else None,
             "first_l": f"{f}{l[0]}" if l else None,
             "last": l or None,
             "first-last": f"{f}-{l}" if l else None}
    for k, v in cands.items():
        if v and local == v:
            return k
    return None


def _synth_email(first: str | None, last: str | None, domain: str,
                 pattern: str | None = None) -> str | None:
    f, l = _clean_name(first), _clean_name(last)
    if not f:
        return None
    forms = {"first": f,
             "first.last": f"{f}.{l}" if l else f,
             "firstlast": f"{f}{l}" if l else f,
             "flast": f"{f[0]}{l}" if l else f,
             "f.last": f"{f[0]}.{l}" if l else f,
             "first_l": f"{f}{l[0]}" if l else f,
             "last": l or f,
             "first-last": f"{f}-{l}" if l else f}
    local = forms.get(pattern or "first.last",
                      f"{f}.{l}" if l else f)
    return f"{local}@{domain}"


def _attach_guessed_emails(leads: list[ProviderLead], domain: str) -> list[ProviderLead]:
    """Named contacts with no published email get a pattern guess — derived
    from any same-domain email that decodes to a known person, else the most
    common corporate pattern (first.last). Flagged so users verify."""
    emails = {l.corporate_email for l in leads if l.corporate_email}
    pattern = None
    for l in leads:
        if l.corporate_email and l.first_name:
            pattern = _email_pattern_match(
                l.corporate_email.split("@")[0], l.first_name, l.last_name)
            if pattern:
                break
    for l in leads:
        if l.first_name and not l.corporate_email:
            guess = _synth_email(l.first_name, l.last_name, domain, pattern)
            if guess and guess not in emails:
                l.corporate_email = guess
                l.title = "Guessed email — verify before send"
                emails.add(guess)
    return leads


CONTACT_CACHE_TTL = timedelta(days=7)


async def scan_contacts_cached(session, tenant_id, domain: str,
                               dir_out: set[str] | None = None) -> list[ProviderLead]:
    """Domain contact hunt with persistence: a fresh cache row (< 7 days)
    returns stored contacts instantly — even the 'nothing published'
    outcome — otherwise the deep scan runs and its result is stored.
    `dir_out` collects directory-listed company domains when the scanned
    site turns out to be a job board / member directory."""
    from app.models import ContactCache

    now = datetime.now(timezone.utc)
    res = await session.execute(
        select(ContactCache).where(
            ContactCache.tenant_id == tenant_id, ContactCache.domain == domain))
    row = res.scalar_one_or_none()
    fresh = row and (now - (row.scanned_at.replace(tzinfo=timezone.utc)
                            if row.scanned_at.tzinfo is None else row.scanned_at)) \
        < CONTACT_CACHE_TTL
    if fresh:
        if dir_out is not None and row.directory:
            dir_out.update(row.directory)
        phone = (row.phones or [None])[0]
        leads = [
            ProviderLead(corporate_email=e, title="Company contact",
                         phone=phone,
                         company_name=row.company_name or domain,
                         company_domain=domain)
            for e in (row.emails or [])
        ]
        leads += [
            ProviderLead(linkedin_url=li, title="Team contact",
                         phone=phone,
                         company_name=row.company_name or domain,
                         company_domain=domain)
            for li in (row.linkedins or [])
        ]
        if not leads:
            leads = [ProviderLead(company_name=row.company_name or domain,
                                  phone=phone, company_domain=domain)]
        return _attach_guessed_emails(leads, domain)

    found_dirs: set[str] = set()
    found_phones: set[str] = set()
    found_names: set[str] = set()
    leads = await _scan_site_contacts(domain, dir_out=found_dirs,
                                      phones_out=found_phones,
                                      names_out=found_names)
    if found_names:
        # directory listing gave company names but not domains — resolve
        # each via search (bounded) so 'Roland Berger' → rolandberger.com
        root = _registrable_root(domain)
        for nm in sorted(found_names)[:14]:
            if len(found_dirs) >= 16:
                break
            try:
                d = await _resolve_domain_via_search(nm)
            except Exception:
                d = None
            if not d:
                try:
                    d = await _resolve_domain_by_guess(nm)
                except Exception:
                    d = None
            if d and _registrable_root(d) != root:
                found_dirs.add(d)
            await asyncio.sleep(1.5)   # don't trip engine rate limits
    if dir_out is not None:
        dir_out.update(found_dirs)
    emails = sorted({l.corporate_email for l in leads if l.corporate_email})
    linkedins = sorted({l.linkedin_url for l in leads if l.linkedin_url})
    company = next((l.company_name for l in leads if l.company_name), domain)
    if row:
        row.scanned_at = now
        row.emails = emails
        row.linkedins = linkedins
        row.phones = sorted(found_phones)
        row.company_name = company
        row.directory = sorted(found_dirs)
    else:
        session.add(ContactCache(tenant_id=tenant_id, domain=domain,
                                 scanned_at=now, emails=emails,
                                 linkedins=linkedins, phones=sorted(found_phones),
                                 company_name=company,
                                 directory=sorted(found_dirs)))
    await session.flush()
    return _attach_guessed_emails(leads, domain)


async def _harvest_directories(session, tenant_id,
                               harvested: set[str], seen: set[str],
                               out: list[ProviderLead], cap: int) -> None:
    """Depth-1 follow-up: a scanned site that turned out to be a directory
    (job board, member listing) yields the real companies it lists — each
    gets its own cached contact scan. Bounded so runaway boards can't
    explode the run."""
    seen_roots = {_registrable_root(d) for d in seen}
    # prefer apex domains over subdomains — acme.com/contact exists,
    # careers.acme.com/contact usually doesn't
    for d in sorted(harvested - seen,
                    key=lambda d: (d != _registrable_root(d), d)):
        if len(out) >= cap:
            break
        r = _registrable_root(d)
        if r in seen_roots:
            continue  # careers.acme.com when acme.com already queued
        seen.add(d)
        seen_roots.add(r)
        out.extend(await scan_contacts_cached(session, tenant_id, d))


async def _candidates_via_domains(query: dict, session=None,
                                  tenant_id=None) -> list[ProviderLead]:
    """User-pasted target websites — explicit seeds take priority."""
    out: list[ProviderLead] = []
    cap = query.get("max_results") or 25
    seeds = [str(d).strip() for d in (query.get("seed_domains") or []) if str(d).strip()]
    harvested: set[str] = set()
    seen: set[str] = set()
    for raw in seeds[: min(len(seeds), cap)]:
        domain = re.sub(r"^https?://(www\.)?", "", raw).split("/")[0].strip().lower()
        if domain and "." in domain and " " not in domain:
            seen.add(domain)
            if session is not None and tenant_id is not None:
                out.extend(await scan_contacts_cached(
                    session, tenant_id, domain, dir_out=harvested))
            else:
                out.extend(await _scan_site_contacts(domain))
    if session is not None and tenant_id is not None and harvested:
        await _harvest_directories(session, tenant_id, harvested, seen, out, cap * 2)
    return out


# Public web search — directories/social engines excluded; we want real
# company sites whose own pages then yield contacts + need signals.
SEARCH_JUNK_DOMAINS = {
    "linkedin.com", "facebook.com", "twitter.com", "x.com", "instagram.com",
    "youtube.com", "tiktok.com", "pinterest.com", "reddit.com", "medium.com",
    "wikipedia.org", "yelp.com", "glassdoor.com", "indeed.com", "crunchbase.com",
    "clutch.co", "g2.com", "capterra.com", "yellowpages.com", "bbb.org",
    "amazon.com", "google.com", "bing.com", "yahoo.com", "duckduckgo.com",
    "apple.com", "microsoft.com", "zoominfo.com", "apollo.io", "upwork.com",
    "fiverr.com", "trustpilot.com", "forbes.com", "hubspot.com", "quora.com",
    # publishers/knowledge sites that rank for service queries but aren't prospects
    "merriam-webster.com", "dictionary.com", "dictionary.cambridge.org",
    "vocabulary.com", "investopedia.com", "britannica.com", "nerdwallet.com",
    "neilpatel.com", "wordstream.com", "semrush.com", "salesforce.com",
    "shopify.com", "xero.com", "zapier.com", "coursera.org", "udemy.com",
    "steampowered.com", "epicgames.com", "cvs.com", "questdiagnostics.com",
    # B2B directories — listing pages, not prospect companies
    "goodfirms.co", "agencyspotter.com", "designrush.com", "themanifest.com",
    "sortlist.com", "upcity.com", "expertise.com", "clutch.co",
    "thefreedictionary.com", "grammarbrain.com", "chemistrylearner.com",
    "estatesales.net", "geeksforgeeks.org", "pipedrive.com", "tubitv.com",
    "ama.org", "cim.co.uk", "economictimes.indiatimes.com",
    # job boards / course platforms / reference sites seen in live runs
    "builtin.com", "simplilearn.com", "computerhope.com", "coursera.com",
    "careers360.com", "shiksha.com", "javatpoint.com", "tutorialspoint.com",
    "w3schools.com", "builtin.io", "mygreatlearning.com", "edureka.co",
    "careerfoundry.com", "springboard.com", "theforage.com",
}
JUNK_TLDS = (".gov", ".edu", ".mil", ".int")


async def _candidates_via_web_search(query: dict, session=None,
                                     tenant_id=None) -> list[ProviderLead]:
    """Autonomous free discovery — the agents hunt the public web themselves.
    ICP terms from the URL analysis become search queries; result domains are
    company sites, which are then scanned for contacts + need signals."""
    import base64
    from urllib.parse import parse_qs, quote_plus, unquote, urlparse
    from bs4 import BeautifulSoup

    # Empirically: plain "{industry} agencies/companies" noun phrases return
    # real company sites from Bing organic results; quoted phrases, geo terms
    # and site: operators degrade to definition pages or empty sets.
    queries: list[str] = []
    for ind in (query.get("industries") or [])[:3]:
        queries.append(f"{ind} agencies")
        queries.append(f"{ind} companies")
    for kw in (query.get("keywords") or [])[:2]:
        queries.append(f"{kw} companies")
    if not queries:
        queries = ["b2b services companies"]
    queries = list(dict.fromkeys(queries))[:6]
    role = (query.get("roles") or ["founder"])[0]

    http = get_http()
    engines = ("https://www.bing.com/search?q={}&count=30&mkt=en-US",
               "https://www.google.com/search?q={}&num=30&hl=en",
               "https://html.duckduckgo.com/html/?q={}")
    domains: list[str] = []
    direct: list[ProviderLead] = []
    cap = query.get("max_results") or 25
    for q in queries[:6]:
        for tmpl in engines:
            host_engine = urlparse(tmpl).hostname or "duckduckgo.com"
            try:
                r = await asyncio.wait_for(
                    http.get(tmpl.format(quote_plus(q)), domain=host_engine), timeout=20)
            except Exception:
                continue
            if r.status_code != 200 or not r.text:
                continue
            soup = BeautifulSoup(r.text, "lxml")
            anchors = soup.select("li.b_algo a[href]")        # bing organic
            anchors += soup.select("a[href^='/url?q=']")      # google redirect links
            anchors += soup.select("#rso a[href], #search a[href]")  # google direct
            for a in anchors:
                href = (a.get("href") or "").strip()
                if href.startswith("/url?q="):                # google wrapper
                    href = unquote(
                        parse_qs(urlparse(href).query).get("q", [""])[0])
                if "bing.com/ck/a" in href:  # bing redirect wrapper → u=a1+b64url(url)
                    u = parse_qs(urlparse(href).query).get("u", [""])[0]
                    if not u.startswith("a1"):
                        continue
                    try:
                        href = base64.urlsafe_b64decode(
                            u[2:] + "=" * (-len(u[2:]) % 4)).decode()
                    except Exception:
                        continue
                elif "uddg=" in href:  # duckduckgo redirect wrapper
                    href = unquote(parse_qs(urlparse(href).query).get("uddg", [""])[0])
                if not href.startswith("http"):
                    continue
                host = (urlparse(href).hostname or "").lower()
                host = host[4:] if host.startswith("www.") else host
                if not host:
                    continue
                if host.endswith("linkedin.com") and "/in/" in href:
                    direct.append(ProviderLead(linkedin_url=href.split("?")[0],
                                               title=role))
                    continue
                if host in SEARCH_JUNK_DOMAINS or host.endswith(JUNK_TLDS) or \
                        any(host.endswith("." + j) for j in SEARCH_JUNK_DOMAINS):
                    continue
                if host not in domains:
                    domains.append(host)
            if domains or direct:
                break  # one engine answered — don't hammer the rest
        if len(domains) >= cap:
            break

    out = direct[:cap]
    harvested: set[str] = set()
    seen: set[str] = set(domains)
    for d in domains[: max(cap - len(out), 0)]:
        if session is not None and tenant_id is not None:
            out.extend(await scan_contacts_cached(
                session, tenant_id, d, dir_out=harvested))
        else:
            out.extend(await _scan_site_contacts(d))
    if session is not None and tenant_id is not None and harvested:
        await _harvest_directories(session, tenant_id, harvested, seen, out, cap * 2)
    return out


async def _fetch_careers(domain: str) -> str:
    """Best-effort scan of common careers paths for hiring signals."""
    if not domain:
        return ""
    base = domain if domain.startswith("http") else f"https://{domain}"
    http = get_http()
    host = base.split("://", 1)[-1].split("/")[0]
    texts: list[str] = []
    deadline = time.monotonic() + 60
    for path in ("/careers", "/jobs", "/join-us", "/about/careers"):
        if time.monotonic() > deadline:
            break
        try:
            r = await asyncio.wait_for(http.get(base + path, domain=host), timeout=20)
        except Exception:
            continue
        if r.status_code == 200 and r.text:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(r.text, "lxml")
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
            texts.append(soup.get_text(" ", strip=True)[:15_000])
        if len(texts) >= 2:
            break
    return " ".join(texts)


async def _already_known(session: AsyncSession, tenant_id, email: str | None,
                         li: str | None, domain: str | None = None) -> bool:
    """Skip candidates already discovered OR already in any campaign. A
    domain-only candidate (seed-site scan found no contact) dedups on the
    company domain instead."""
    if not email and not li and not domain:
        return True
    if email or li:
        p_conds = [c for c in [
            (DiscoveredProspect.corporate_email == email.lower()) if email else None,
            (DiscoveredProspect.linkedin_url == li) if li else None,
        ] if c is not None]
        res = await session.execute(
            select(DiscoveredProspect.id).where(
                DiscoveredProspect.tenant_id == tenant_id, or_(*p_conds)).limit(1)
        )
        if res.scalar_one_or_none() is not None:
            return True
        l_conds = [c for c in [
            (Lead.corporate_email == email.lower()) if email else None,
            (Lead.linkedin_url == li) if li else None,
        ] if c is not None]
        res2 = await session.execute(
            select(Lead.id).where(Lead.tenant_id == tenant_id, or_(*l_conds)).limit(1)
        )
        return res2.scalar_one_or_none() is not None
    res = await session.execute(
        select(DiscoveredProspect.id).where(
            DiscoveredProspect.tenant_id == tenant_id,
            DiscoveredProspect.company_domain == domain).limit(1)
    )
    if res.scalar_one_or_none() is not None:
        return True
    res2 = await session.execute(
        select(Lead.id).where(Lead.tenant_id == tenant_id,
                              Lead.company_domain == domain).limit(1)
    )
    return res2.scalar_one_or_none() is not None


async def run_discovery(session: AsyncSession, run: DiscoveryRun, tenant: Tenant) -> None:
    """Execute one scout sweep end-to-end inside a worker session."""
    from app.agents.prospect_scout import ProspectScoutAgent
    from app.models import AgentName, AgentRunLog

    def log(msg: str, level: str = "info", meta: dict | None = None):
        session.add(AgentRunLog(tenant_id=run.tenant_id, agent=AgentName.PROSPECT_SCOUT,
                                level=level, message=msg, meta=meta or {}))

    query = run.query_json or {}
    run.status = "running"
    await session.commit()  # visible in the UI while the sweep runs

    candidates, provider_used = [], ""
    if [d for d in (query.get("seed_domains") or []) if str(d).strip()]:
        candidates = await _candidates_via_domains(query, session, run.tenant_id)
        provider_used = "seed_domains"
    elif query.get("provider") or await configured_providers(session, run.tenant_id):
        candidates, provider_used = await _candidates_via_provider(session, run.tenant_id, query)
    elif settings.apify_api_token:
        candidates = await _candidates_via_linkedin(query)
        provider_used = "linkedin_search"
    else:
        # autonomous free path — the agents hunt the public web themselves
        candidates = await _candidates_via_web_search(query, session, run.tenant_id)
        provider_used = "web_search"
    if not candidates:
        log(f"Discovery source {provider_used} returned no usable candidates",
            "warn")
    run.provider = provider_used or run.provider
    log(f"Discovery source: {provider_used} → {len(candidates)} candidates")

    scout = ProspectScoutAgent()
    profiler = DomainProfiler()
    news = NewsAgent()
    dedup_keyed = 0
    scan_cache: dict[str, tuple] = {}  # domain → (site_text, careers, tech, news)

    for cand in candidates[: query.get("max_results") or 25]:
        email = (cand.corporate_email or "").lower().strip() or None
        li = cand.linkedin_url
        if await _already_known(session, run.tenant_id, email, li,
                                cand.company_domain if not (email or li) else None):
            dedup_keyed += 1
            continue
        if email and await suppression.is_suppressed(session, run.tenant_id, email):
            continue

        prospect = DiscoveredProspect(
            tenant_id=run.tenant_id, run_id=run.id,
            first_name=cand.first_name, last_name=cand.last_name,
            corporate_email=email, linkedin_url=li, title=cand.title,
            phone=cand.phone,
            company_name=cand.company_name, company_domain=cand.company_domain,
            source=provider_used or "provider",
            # domain-scan sources already hunted contacts during discovery
            contact_hunted_at=datetime.now(timezone.utc)
            if provider_used in ("seed_domains", "web_search") else None,
        )
        session.add(prospect)
        await session.flush()
        run.found += 1

        # Graph mirror: Tenant -[:DISCOVERED]-> Person -[:WORKS_AT]-> Company
        from app.services import graph_service
        await graph_service.link_person(
            run.tenant_id, "DISCOVERED",
            person_id=email or li
                      or (f"{cand.first_name or ''} {cand.last_name or ''}".strip()
                          or None),
            name=" ".join(p for p in (cand.first_name, cand.last_name) if p),
            title=cand.title, domain=cand.company_domain,
            company=cand.company_name, source=prospect.source)

        # ---- signal scan: homepage + careers + news (cached per domain) ----
        dom = cand.company_domain or ""
        if dom not in scan_cache:
            try:
                profile = await asyncio.wait_for(profiler.profile(dom), timeout=60)
                careers = await _fetch_careers(dom)
                news_hits = await asyncio.wait_for(
                    news.scan(cand.company_name or "", dom), timeout=45)
                scan_cache[dom] = (profile.raw_text, careers,
                                   profile.tech_stack, news_hits)
            except Exception as exc:
                log(f"Signal scan skipped for {dom or 'unknown'}: {exc}", "warn")
                scan_cache[dom] = ("", "", [], [])
        site_text, careers, tech_stack, news_hits = scan_cache[dom]
        signals = detect_signals(
            site_text, careers, tech_stack, news_hits,
            cand.title, query.get("need_terms") or [],
        )
        prospect.need_signals = signals
        prospect.need_score, prospect.fit_score = score_prospect(prospect, query, signals)

        # ---- agent refinement (LLM optional — heuristic stands on its own) ----
        try:
            out = await scout.refine_score(session, tenant, prospect, query.get("offer_context") or "")
            prospect.need_score = out.need_score
            prospect.need_reasoning = out.reasoning
            if out.top_signal:
                prospect.need_signals = [
                    {**s, "top": s["label"] == out.top_signal} for s in signals
                ]
        except Exception as exc:
            log(f"LLM scoring skipped for {cand.company_name or 'candidate'}: {exc}", "warn")

        try:
            await debit(session, str(run.tenant_id), settings.credit_cost_provider_lookup,
                        "enrichment", str(prospect.id))
        except InsufficientCredits:
            log("Credit balance exhausted — scoring paused for this run", "warn")
            break
        run.scored += 1
        await session.flush()

    run.status = "done"
    run.completed_at = datetime.now(timezone.utc)
    log(f"Discovery complete: {run.found} found, {run.scored} scored, "
        f"{dedup_keyed} already known", "success")


# ---------------------------------------------------------------- invitation


SCOUT_CAMPAIGN_NAME = "Prospect Scout — Invitations"


async def scout_campaign(session: AsyncSession, tenant_id) -> Campaign:
    res = await session.execute(
        select(Campaign).where(Campaign.tenant_id == tenant_id,
                               Campaign.name == SCOUT_CAMPAIGN_NAME)
    )
    campaign = res.scalar_one_or_none()
    if campaign is None:
        campaign = Campaign(
            tenant_id=tenant_id, name=SCOUT_CAMPAIGN_NAME,
            status=CampaignStatus.ACTIVE,
            target_icp_json={"source": "prospect_scout"},
            sequence_json={"steps": [{"channel": "cold_email", "delay_days": 0}]},
        )
        session.add(campaign)
        await session.flush()
    return campaign


def templated_invite(tenant: Tenant, prospect: DiscoveredProspect, offer_context: str) -> tuple[str, str]:
    """Deterministic fallback letter when the LLM is unavailable — still
    personalized from the detected signals."""
    first = prospect.first_name or "there"
    company = prospect.company_name or "your team"
    top = next((s for s in prospect.need_signals if s.get("top")), None) or \
        (prospect.need_signals[0] if prospect.need_signals else None)
    phrase = (top.get("phrase") if top else "") or "fits the profile of teams we help"
    hook = f"I noticed {company} {phrase}"
    offer = offer_context.strip() or (
        f"At {tenant.company_name} we help teams automate personalized outreach "
        "so reps spend time on conversations, not prospecting busywork."
    )
    subject = f"{company} — a thought on outreach"
    body = (
        f"Hi {first},\n\n{hook}, and it suggests you're scaling pipeline the hard way.\n\n"
        f"{offer}\n\n"
        "If that's on your radar this quarter, I'd be happy to show you what it looks like "
        f"for {company} specifically — 15 minutes, no deck.\n\n"
        f"Best,\nThe {tenant.company_name} team"
    )
    return subject, body


async def promote_to_invite(
    session: AsyncSession,
    tenant: Tenant,
    prospect: DiscoveredProspect,
) -> Lead | None:
    """Convert an approved invitation into a real Lead + an APPROVED pitch so
    the standard dispatch machinery (rotation, caps, suppression, unsubscribe,
    tracking, circuit breaker on reply) handles the send."""
    if not prospect.invite_body:
        return None
    email = (prospect.corporate_email or "").lower() or None
    li = prospect.linkedin_url
    if not email and not li:
        return None  # company-only discovery — nothing to send to
    campaign = await scout_campaign(session, tenant.id)

    lead = None
    if email or li:
        conds = [c for c in [
            (Lead.corporate_email == email) if email else None,
            (Lead.linkedin_url == li) if li else None,
        ] if c is not None]
        lead = (await session.execute(
            select(Lead).where(Lead.tenant_id == tenant.id, or_(*conds)).limit(1)
        )).scalar_one_or_none()
    if lead is None:
        lead = Lead(
            tenant_id=tenant.id, campaign_id=campaign.id,
            linkedin_url=li, corporate_email=email,
            first_name=prospect.first_name, last_name=prospect.last_name,
            title=prospect.title, company_name=prospect.company_name,
            company_domain=prospect.company_domain, source="prospect_scout",
            priority_score=prospect.need_score,
        )
        session.add(lead)
        await session.flush()
        await dedup.register(session, str(tenant.id), dedup.identity_key(email, li))
    elif lead.campaign_id != campaign.id:
        pass  # existing lead keeps its campaign; pitch lands on it either way

    dup = await session.execute(
        select(OutreachPitch.id).where(
            OutreachPitch.lead_id == lead.id,
            OutreachPitch.llm_trace["kind"].astext == "prospect_invite",
        ).limit(1)
    )
    if dup.scalar_one_or_none() is not None:
        return lead

    pitch = OutreachPitch(
        tenant_id=tenant.id, lead_id=lead.id, campaign_id=lead.campaign_id,
        step=1, channel=Channel.COLD_EMAIL,
        subject=prospect.invite_subject or f"Quick question, {prospect.first_name or 'there'}",
        icebreaker_text="", gap_observation_text="", cta_text="",
        full_body_text=prospect.invite_body,
        dispatch_status=DispatchStatus.APPROVED,
        llm_trace={"kind": "prospect_invite", "prospect_id": str(prospect.id),
                   "need_score": prospect.need_score},
    )
    session.add(pitch)
    prospect.lead_id = lead.id
    prospect.status = ProspectStatus.INVITED
    prospect.invited_at = datetime.now(timezone.utc)
    await session.flush()
    return lead
