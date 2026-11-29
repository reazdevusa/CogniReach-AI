"""ZoomInfo — licensed B2B contact search + enrichment (enterprise contract).

API: https://api.zoominfo.com — auth via POST /authenticate with
username+password → short-lived JWT (or a long-lived token/API key issued
with your contract).

Vault secret format: `username:password` — split on the first colon.
If the secret has no colon it is used directly as a Bearer token.

Implemented against the public ZoomInfo Search/Enrich API spec. Filter field
names can vary slightly by license tier — if a search errors with an
"unknown field" style 400 after your contract activates, the field map in
`_search_body` is the place to adjust.
"""
from __future__ import annotations

import httpx

from app.services.providers.base import (
    LeadProvider, ProviderError, ProviderLead, ProviderQuery, register,
)

_API = "https://api.zoominfo.com"


@register
class ZoomInfoProvider(LeadProvider):
    name = "zoominfo"
    display_name = "ZoomInfo"
    homepage = "https://www.zoominfo.com"

    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None) -> None:
        super().__init__(api_key, client)
        self._jwt: str | None = None

    async def _token(self, client: httpx.AsyncClient) -> str:
        """Vault stores `username:password` → exchange for a JWT.
        A colon-free secret is treated as a contract-issued bearer token."""
        if self._jwt:
            return self._jwt
        if ":" not in self.api_key:
            self._jwt = self.api_key
            return self._jwt
        username, password = self.api_key.split(":", 1)
        r = await client.post(
            f"{_API}/authenticate",
            json={"username": username, "password": password},
        )
        if r.status_code in (400, 401, 403):
            raise ProviderError(
                "ZoomInfo authentication failed — check the vaulted "
                "'username:password' under Settings → Data providers."
            )
        r.raise_for_status()
        token = r.json().get("jwt")
        if not token:
            raise ProviderError("ZoomInfo authenticate returned no JWT.")
        self._jwt = token
        return token

    @staticmethod
    def _search_body(query: ProviderQuery) -> dict:
        body: dict = {"rpp": min(query.max_results, 100), "page": 1}
        if query.roles:
            body["jobTitle"] = ", ".join(query.roles)
        if query.seniority:
            body["managementLevels"] = query.seniority
        if query.geographies:
            body["location"] = [{"country": g} for g in query.geographies]
        if query.industries:
            body["industryKeywords"] = query.industries
        if query.company_size_min is not None or query.company_size_max is not None:
            body["employeeCount"] = {
                k: v for k, v in {
                    "min": query.company_size_min,
                    "max": query.company_size_max,
                }.items() if v is not None
            }
        if query.keywords:
            body["keywords"] = " ".join(query.keywords)
        return body

    async def search(self, query: ProviderQuery) -> list[ProviderLead]:
        client, owns = self._http(60)
        try:
            token = await self._token(client)
            r = await client.post(
                f"{_API}/search/contact",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json=self._search_body(query),
            )
            if r.status_code in (401, 403):
                raise ProviderError("ZoomInfo rejected the credentials (401/403) — check the vaulted secret.")
            if r.status_code == 400:
                raise ProviderError(f"ZoomInfo rejected the query: {r.text[:300]}")
            r.raise_for_status()
            data = r.json()
        finally:
            if owns:
                await client.aclose()

        leads: list[ProviderLead] = []
        for p in (data.get("data") or [])[: query.max_results]:
            company = p.get("company") or {}
            leads.append(ProviderLead(
                first_name=p.get("firstName"),
                last_name=p.get("lastName"),
                corporate_email=p.get("email"),
                linkedin_url=p.get("linkedInUrl") or p.get("linkedinUrl"),
                title=p.get("jobTitle"),
                company_name=company.get("name") or p.get("companyName"),
                company_domain=company.get("website") or company.get("domain"),
            ))
        return leads

    async def enrich(self, lead: ProviderLead) -> ProviderLead:
        """Match + enrich one person via /enrich/contact."""
        client, owns = self._http(45)
        try:
            token = await self._token(client)
            r = await client.post(
                f"{_API}/enrich/contact",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"matchPersonInput": {k: v for k, v in {
                    "firstName": lead.first_name,
                    "lastName": lead.last_name,
                    "companyName": lead.company_name,
                    "emailAddress": lead.corporate_email,
                    "externalURL": lead.linkedin_url,
                }.items() if v}},
            )
            r.raise_for_status()
            match = ((r.json() or {}).get("data") or [{}])[0]
            out = match.get("outputFields") or match
        finally:
            if owns:
                await client.aclose()
        if out.get("email"):
            lead.corporate_email = out["email"]
        lead.linkedin_url = lead.linkedin_url or out.get("linkedInUrl") or out.get("linkedinUrl")
        return lead
