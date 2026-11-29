"""People Data Labs — licensed person search + enrichment.

API: https://api.peopledatalabs.com/v5 — auth via `X-Api-Key` header.
Search uses Elasticsearch-style query DSL; enrich takes email/linkedin/name+company.
"""
from __future__ import annotations

import httpx

from app.services.providers.base import (
    LeadProvider, ProviderError, ProviderLead, ProviderQuery, register,
)

_API = "https://api.peopledatalabs.com/v5"

# PDL job_company_size bands.
_SIZE_BANDS = ["1-10", "11-50", "51-200", "201-500", "501-1000",
               "1001-5000", "5001-10000", "10001+"]
_SIZE_RANGES = [(1, 10), (11, 50), (51, 200), (201, 500), (501, 1000),
                (1001, 5000), (5001, 10000), (10001, 10**9)]


def _size_terms(q: ProviderQuery) -> list[str]:
    if q.company_size_min is None and q.company_size_max is None:
        return []
    lo, hi = q.company_size_min or 1, q.company_size_max or 10**9
    return [band for band, (a, b) in zip(_SIZE_BANDS, _SIZE_RANGES) if a <= hi and b >= lo]


@register
class PdlProvider(LeadProvider):
    name = "pdl"
    display_name = "People Data Labs"
    homepage = "https://www.peopledatalabs.com"

    async def search(self, query: ProviderQuery) -> list[ProviderLead]:
        must: list[dict] = []
        # roles are OR'd — any matching title qualifies
        role_filters = [{"match": {"job_title": r}} for r in query.roles]
        if len(role_filters) > 1:
            must.append({"bool": {"should": role_filters, "minimum_should_match": 1}})
        elif role_filters:
            must.append(role_filters[0])
        if query.seniority:
            must.append({"terms": {"job_title_levels": [s.lower() for s in query.seniority]}})
        if query.geographies:
            must.append({"terms": {"location_country": [g.lower() for g in query.geographies]}})
        if query.industries:
            must.append({"terms": {"job_company_industry": [i.lower() for i in query.industries]}})
        sizes = _size_terms(query)
        if sizes:
            must.append({"terms": {"job_company_size": sizes}})
        for kw in query.keywords:
            must.append({"match": {"job_summary": kw}})

        es_query = {"bool": {"must": must}} if must else {"match_all": {}}

        client, owns = self._http(60)
        try:
            r = await client.post(
                f"{_API}/person/search",
                headers={"X-Api-Key": self.api_key},
                params={"size": min(query.max_results, 100)},
                json={"query": es_query},
            )
            if r.status_code in (401, 403):
                raise ProviderError("PDL rejected the API key (401/403) — check the vaulted key.")
            if r.status_code == 402:
                raise ProviderError("PDL credits exhausted on this API key.")
            r.raise_for_status()
            data = r.json()
        finally:
            if owns:
                await client.aclose()

        leads: list[ProviderLead] = []
        for p in (data.get("data") or [])[: query.max_results]:
            domain = p.get("job_company_website") or ""
            leads.append(ProviderLead(
                first_name=p.get("first_name"),
                last_name=p.get("last_name"),
                corporate_email=p.get("work_email"),
                linkedin_url=p.get("linkedin_url"),
                title=p.get("job_title"),
                company_name=p.get("job_company_name"),
                company_domain=domain or None,
            ))
        return leads

    async def enrich(self, lead: ProviderLead) -> ProviderLead:
        params = {
            "email": lead.corporate_email,
            "profile": lead.linkedin_url,
            "first_name": lead.first_name,
            "last_name": lead.last_name,
            "company": lead.company_name,
        }
        client, owns = self._http(45)
        try:
            r = await client.get(
                f"{_API}/person/enrich",
                headers={"X-Api-Key": self.api_key},
                params={k: v for k, v in params.items() if v},
            )
            if r.status_code == 404:
                return lead
            r.raise_for_status()
            person = r.json() or {}
        finally:
            if owns:
                await client.aclose()
        lead.corporate_email = lead.corporate_email or person.get("work_email")
        lead.linkedin_url = lead.linkedin_url or person.get("linkedin_url")
        return lead
