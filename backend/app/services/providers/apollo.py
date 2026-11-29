"""Apollo.io — licensed B2B people search + enrichment.

API: https://api.apollo.io/api/v1 — auth via `X-Api-Key` header.
Search endpoint returns partial records; work emails require a paid plan and
are revealed via /people/match (enrich()).
"""
from __future__ import annotations

import httpx

from app.services.providers.base import (
    LeadProvider, ProviderError, ProviderLead, ProviderQuery, register,
)

_API = "https://api.apollo.io/api/v1"

# Apollo headcount bands — map ICP min/max onto overlapping standard ranges.
_SIZE_BANDS = [(1, 10), (11, 20), (21, 50), (51, 100), (101, 200),
               (201, 500), (501, 1000), (1001, 2000), (2001, 5000),
               (5001, 10000), (10001, 10**9)]


def _size_ranges(q: ProviderQuery) -> list[str]:
    if q.company_size_min is None and q.company_size_max is None:
        return []
    lo, hi = q.company_size_min or 1, q.company_size_max or 10**9
    return [f"{a},{b}" for a, b in _SIZE_BANDS if a <= hi and b >= lo]


@register
class ApolloProvider(LeadProvider):
    name = "apollo"
    display_name = "Apollo.io"
    homepage = "https://app.apollo.io"

    async def search(self, query: ProviderQuery) -> list[ProviderLead]:
        body: dict = {
            "page": 1,
            "per_page": min(query.max_results, 100),
        }
        if query.roles:
            body["person_titles"] = query.roles
        if query.seniority:
            body["person_seniorities"] = [s.lower() for s in query.seniority]
        if query.geographies:
            body["person_locations"] = query.geographies
        if query.industries:
            body["q_organization_keyword_tags"] = query.industries
        if query.keywords:
            body["q_keywords"] = " ".join(query.keywords)
        sizes = _size_ranges(query)
        if sizes:
            body["organization_num_employees_ranges"] = sizes

        client, owns = self._http(60)
        try:
            r = await client.post(
                f"{_API}/mixed_people/search",
                headers={"X-Api-Key": self.api_key, "Content-Type": "application/json"},
                json=body,
            )
            if r.status_code in (401, 403):
                raise ProviderError("Apollo rejected the API key (401/403) — check the vaulted key.")
            if r.status_code == 422:
                raise ProviderError(f"Apollo rejected the query: {r.text[:300]}")
            r.raise_for_status()
            data = r.json()
        finally:
            if owns:
                await client.aclose()

        leads: list[ProviderLead] = []
        for p in data.get("people", [])[: query.max_results]:
            org = p.get("organization") or {}
            leads.append(ProviderLead(
                first_name=p.get("first_name"),
                last_name=p.get("last_name"),
                corporate_email=p.get("email"),  # null unless plan includes reveal
                linkedin_url=p.get("linkedin_url"),
                title=p.get("title"),
                company_name=org.get("name"),
                company_domain=org.get("primary_domain") or org.get("website_url"),
            ))
        return leads

    async def enrich(self, lead: ProviderLead) -> ProviderLead:
        """Reveal work email for a person via /people/match."""
        body = {
            "first_name": lead.first_name,
            "last_name": lead.last_name,
            "organization_name": lead.company_name,
            "domain": lead.company_domain,
            "linkedin_url": lead.linkedin_url,
            "reveal_personal_emails": False,
        }
        client, owns = self._http(45)
        try:
            r = await client.post(
                f"{_API}/people/match",
                headers={"X-Api-Key": self.api_key, "Content-Type": "application/json"},
                json={k: v for k, v in body.items() if v},
            )
            r.raise_for_status()
            person = (r.json() or {}).get("person") or {}
        finally:
            if owns:
                await client.aclose()
        if person.get("email"):
            lead.corporate_email = person["email"]
        lead.linkedin_url = lead.linkedin_url or person.get("linkedin_url")
        return lead
