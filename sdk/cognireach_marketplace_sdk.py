"""CogniReach Marketplace & Growth Engine SDK — pluggable B2B integration.

Embeds the CogniReach marketplace and AI growth engine into any third-party
web platform or CRM. Authenticates with a tenant API key sent as
`X-CogniReach-API-Key` (create keys in CogniReach → Settings → API keys;
required scopes: marketplace:read/write, growth:read/write).

Usage:
    from cognireach_marketplace_sdk import CogniReachMarketplace

    mk = CogniReachMarketplace(api_key="crk_...", base_url="https://your-host")
    mk.create_listing(type="sell", title="...", description="...")
    mk.matches(listing_id)
    mk.inquire(listing_id, message="...")
    mk.analyze("We build embedded analytics for SaaS companies…")
    mk.recommendations()

Synchronous, dependency-free (stdlib only).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
import uuid


class MarketplaceError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


class CogniReachMarketplace:
    """Thin client over the CogniReach public marketplace/growth API."""

    def __init__(self, api_key: str,
                 base_url: str = "http://localhost:8000"):
        self.base = base_url.rstrip("/") + "/api/public/v1"
        self.headers = {
            "X-CogniReach-API-Key": api_key,
            "Content-Type": "application/json",
        }

    # ---------------------------------------------------------- http

    def _request(self, method: str, path: str, body: dict | None = None,
                 params: dict | None = None) -> dict:
        url = self.base + path
        if params:
            qs = "&".join(f"{k}={urllib.parse.quote(str(v))}"
                          for k, v in params.items() if v is not None)
            if qs:
                url += "?" + qs
        req = urllib.request.Request(
            url, method=method, headers=self.headers,
            data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:400]
            raise MarketplaceError(e.code, detail) from e
        except urllib.error.URLError as e:
            raise MarketplaceError(0, f"connection failed: {e.reason}") from e

    # ---------------------------------------------------------- listings

    def create_listing(self, *, type: str, title: str, description: str,
                       category: str | None = None,
                       pricing_model: str | None = None,
                       target_icp: str | None = None,
                       company_name: str | None = None,
                       company_domain: str | None = None) -> dict:
        """Create a buy/sell listing; the platform auto-generates its
        embedding for semantic matching."""
        return self._request("POST", "/marketplace/listings", body={
            "listing_type": type, "title": title, "description": description,
            "category": category, "pricing_model": pricing_model,
            "target_icp": target_icp, "company_name": company_name,
            "company_domain": company_domain,
        })

    def list_listings(self, *, type: str | None = None,
                      q: str | None = None,
                      page: int = 1, per_page: int = 20) -> dict:
        """Browse listings; `q` triggers semantic (embedding) search."""
        return self._request("GET", "/marketplace/listings",
                             params={"type": type, "q": q,
                                     "page": page, "per_page": per_page})

    def search(self, q: str, **kw) -> dict:
        return self.list_listings(q=q, **kw)

    def matches(self, listing_id: str | uuid.UUID) -> dict:
        """Vector-ranked counterparties for a listing."""
        return self._request("GET", f"/marketplace/matches/{listing_id}")

    def inquire(self, listing_id: str | uuid.UUID,
                message: str | None = None) -> dict:
        """Open an inquiry/negotiation on another company's listing."""
        return self._request("POST", "/marketplace/inquire",
                             body={"listing_id": str(listing_id),
                                   "message": message})

    # ---------------------------------------------------------- growth

    def analyze(self, business_description: str) -> dict:
        """Queue a growth-engine analysis of a business description.
        Returns {"status": "queued"} — poll `recommendations()` for results."""
        return self._request("POST", "/growth/analyze",
                             body={"business_description": business_description})

    def recommendations(self, *, page: int = 1, per_page: int = 20) -> dict:
        """Ranked AI business-development opportunities."""
        return self._request("GET", "/growth/recommendations",
                             params={"page": page, "per_page": per_page})

    def enrich_company(self, domain: str, force: bool = False) -> dict:
        """Queue public-web enrichment of a company domain into the shared
        intelligence moat."""
        return self._request("POST", "/growth/enrich",
                             body={"domain": domain, "force": force})
