"""Deep scraper & intelligence ingestion.

Three collectors per spec:
  * ProfileScraper   — LinkedIn bio / work history / skills / recent posts
                       (Unipile -> Proxycurl -> Apify -> Playwright fallback)
  * DomainProfiler   — company homepage, services, tech-stack footprint
  * NewsAgent        — press releases, funding, product launches
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from app.config import settings
from app.services.proxy_guard import get_http

TECH_SIGNATURES: dict[str, list[str]] = {
    "React": ["react", "_next", "__NEXT_DATA__", "react-dom"],
    "Next.js": ["_next/static", "__NEXT_DATA__"],
    "Vue": ["vue.js", "__vue__", "nuxt"],
    "Angular": ["ng-app", "angular.io", "ng-version"],
    ".NET": ["asp.net", "__viewstate", "umbraco", "x-aspnet"],
    "AWS": ["amazonaws.com", "aws-sdk", "cloudfront.net", "elasticbeanstalk"],
    "GCP": ["googleapis.com", "appspot.com", "cloudfunctions.net", "gstatic.com/firebase"],
    "Azure": ["azurewebsites.net", "blob.core.windows.net", "azure.com"],
    "Python": ["django", "flask", "fastapi", "py-"],
    "FastAPI": ["fastapi"],
    "Django": ["csrfmiddlewaretoken", "django"],
    "WordPress": ["wp-content", "wp-includes"],
    "Shopify": ["cdn.shopify.com", "shopify"],
    "HubSpot": ["hubspot", "hs-scripts.com"],
    "Salesforce": ["salesforce.com", "force.com"],
    "Stripe": ["js.stripe.com", "stripe.com/v3"],
    "Kubernetes": ["kubernetes", "k8s"],
    "Snowflake": ["snowflakecomputing"],
    "Segment": ["segment.com", "segment.io"],
    "OpenAI": ["openai", "chatgpt"],
}

HEADERS_TECH = {
    "AWS": ["x-amz-", "amazons3", "awselb", "cloudfront"],
    ".NET": ["x-aspnet-version", "x-powered-by: asp.net"],
    "FastAPI": ["uvicorn"],
    "Django": ["csrftoken"],
    "Next.js": ["x-nextjs"],
    "Python": ["gunicorn", "wsgi"],
}


@dataclass
class ProfileData:
    linkedin_url: str
    full_name: str = ""
    headline: str = ""
    summary: str = ""
    work_history: list[dict] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    recent_posts: list[dict] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


@dataclass
class DomainProfile:
    domain: str
    homepage_html_bytes: int = 0
    title: str = ""
    description: str = ""
    services: list[str] = field(default_factory=list)
    tech_stack: list[str] = field(default_factory=list)
    raw_text: str = ""


@dataclass
class NewsSignal:
    headline: str
    url: str
    published_at: str | None
    category: str  # funding | press_release | product_launch | hiring | other
    snippet: str


class ProfileScraper:
    """Ordered provider chain; first configured provider wins."""

    async def scrape(self, linkedin_url: str) -> ProfileData:
        if settings.unipile_api_key:
            return await self._via_unipile(linkedin_url)
        if settings.proxycurl_api_key:
            return await self._via_proxycurl(linkedin_url)
        if settings.apify_api_token:
            return await self._via_apify(linkedin_url)
        return await self._via_playwright(linkedin_url)

    async def _via_unipile(self, url: str) -> ProfileData:
        async with httpx.AsyncClient(base_url=settings.unipile_base_url,
                                     headers={"X-API-KEY": settings.unipile_api_key or ""},
                                     timeout=45) as c:
            r = await c.get("/users/profile", params={"linkedin_url": url})
            r.raise_for_status()
            d = r.json()
        return ProfileData(
            linkedin_url=url,
            full_name=d.get("name", ""),
            headline=d.get("headline", ""),
            summary=d.get("summary", ""),
            work_history=d.get("work_experience", []),
            skills=d.get("skills", []),
            recent_posts=d.get("posts", []),
            raw=d,
        )

    async def _via_proxycurl(self, url: str) -> ProfileData:
        async with httpx.AsyncClient(timeout=45) as c:
            r = await c.get(
                "https://nubela.co/proxycurl/api/v2/linkedin",
                params={"url": url, "recent_posts": "true", "skills": "true"},
                headers={"Authorization": f"Bearer {settings.proxycurl_api_key}"},
            )
            r.raise_for_status()
            d = r.json()
        return ProfileData(
            linkedin_url=url,
            full_name=d.get("full_name", ""),
            headline=d.get("headline", ""),
            summary=d.get("summary", ""),
            work_history=d.get("experiences", []),
            skills=[s for s in d.get("skills", [])],
            recent_posts=d.get("recent_posts", []),
            raw=d,
        )

    async def _via_apify(self, url: str) -> ProfileData:
        from apify_client import ApifyClientAsync

        client = ApifyClientAsync(settings.apify_api_token)
        run = await client.actor("curious_coder/linkedin-profile-scraper").call(
            run_input={"profileUrls": [url]}
        )
        items = [i async for i in client.dataset(run["defaultDatasetId"]).iterate_items()]
        d = items[0] if items else {}
        return ProfileData(
            linkedin_url=url,
            full_name=d.get("fullName", ""),
            headline=d.get("headline", ""),
            summary=d.get("about", ""),
            work_history=d.get("experiences", []),
            skills=d.get("skills", []),
            recent_posts=d.get("posts", []),
            raw=d,
        )

    async def _via_playwright(self, url: str) -> ProfileData:
        """Last-resort headless scrape (public profile only, no login)."""
        from playwright.async_api import async_playwright

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            html = await page.content()
            await browser.close()
        soup = BeautifulSoup(html, "lxml")
        return ProfileData(
            linkedin_url=url,
            full_name=(soup.select_one("h1") or soup.new_tag("x")).get_text(strip=True),
            headline=(soup.select_one(".top-card-layout__headline") or soup.new_tag("x")).get_text(strip=True),
            summary=(soup.select_one(".core-section-container__content") or soup.new_tag("x")).get_text(strip=True),
            raw={"html_excerpt": html[:50_000]},
        )


class DomainProfiler:
    """Fetches homepage + services pages, fingerprints the tech stack."""

    async def profile(self, domain: str) -> DomainProfile:
        if not domain:
            return DomainProfile(domain="")
        base = domain if domain.startswith("http") else f"https://{domain}"
        host = urlparse(base).netloc
        http = get_http()
        try:
            resp = await http.get(base, domain=host)
        except Exception:
            return DomainProfile(domain=domain)

        html = resp.text
        soup = BeautifulSoup(html, "lxml")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))[:20_000]

        haystack = html.lower() + " " + " ".join(f"{k}:{v}" for k, v in resp.headers.items()).lower()
        tech = sorted({t for t, sigs in TECH_SIGNATURES.items() if any(s in haystack for s in sigs)})
        tech += [t for t, sigs in HEADERS_TECH.items()
                 if t not in tech and any(s in str(resp.headers).lower() for s in sigs)]

        services = [
            a.get_text(strip=True)
            for a in BeautifulSoup(html, "lxml").select("nav a, footer a")
            if any(k in a.get_text(strip=True).lower() for k in ("service", "solution", "product", "platform"))
        ][:12]

        return DomainProfile(
            domain=domain,
            homepage_html_bytes=len(html.encode()),
            title=(soup.title.string if soup.title else "") or "",
            description=(soup.find("meta", attrs={"name": "description"}) or {}).get("content", "")
            if soup.find("meta", attrs={"name": "description"}) else "",
            services=services,
            tech_stack=tech,
            raw_text=text,
        )


class NewsAgent:
    """Pulls public web news via a search API / RSS heuristics."""

    async def scan(self, company_name: str, domain: str) -> list[NewsSignal]:
        signals: list[NewsSignal] = []
        if not company_name:
            return signals
        # Bing News RSS — no key required; swap for a paid SERP API in prod.
        query = company_name.replace(" ", "+")
        url = f"https://www.bing.com/news/search?q={query}&format=rss"
        try:
            resp = await get_http().get(url, domain="www.bing.com")
        except Exception:
            return signals
        soup = BeautifulSoup(resp.text, "xml")
        for item in soup.find_all("item")[:10]:
            headline = item.title.get_text(strip=True) if item.title else ""
            snippet = item.description.get_text(strip=True) if item.description else ""
            lower = f"{headline} {snippet}".lower()
            cat = (
                "funding" if any(k in lower for k in ("funding", "raises", "series", "investment"))
                else "product_launch" if any(k in lower for k in ("launch", "unveil", "release", "announces"))
                else "hiring" if any(k in lower for k in ("hiring", "jobs", "recruit"))
                else "press_release"
            )
            signals.append(NewsSignal(
                headline=headline,
                url=item.link.get_text(strip=True) if item.link else "",
                published_at=item.pubDate.get_text(strip=True) if item.pubDate else None,
                category=cat,
                snippet=snippet[:400],
            ))
        return signals
