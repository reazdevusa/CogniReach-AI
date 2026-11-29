"""Cognism — licensed B2B contact search + enrichment (enterprise contract).

API: https://app.cognism.com/api — auth via `Authorization: Bearer <api-key>`.
API tokens are generated in the Cognism web app (Profile Settings) once your
contract includes API access; tokens have a 6-month TTL.

Flow: Search (free, returns previews + redeemId) → Redeem (consumes Cognism
credits, returns the full profile incl. email + LinkedIn URL).
"""
from __future__ import annotations

import httpx

from app.services.providers.base import (
    LeadProvider, ProviderError, ProviderLead, ProviderQuery, register,
)

_API = "https://app.cognism.com/api"
_REDEEM_BATCH = 20  # Cognism caps redeem at 20 ids per call

# Cognism seniority enum — map our ICP strings onto allowed values.
_SENIORITY = {"manager": "Manager", "director": "Director", "partner": "Partner",
              "cxo": "CXO", "c-level": "CXO", "owner": "Owner", "vp": "VP",
              "vice president": "VP"}


@register
class CognismProvider(LeadProvider):
    name = "cognism"
    display_name = "Cognism"
    homepage = "https://www.cognism.com"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    @staticmethod
    def _search_body(query: ProviderQuery) -> dict:
        body: dict = {"emailQuality": {"medium": True, "high": True, "highPlus": True}}
        if query.roles:
            body["jobTitles"] = query.roles
        seniority = [_SENIORITY[s.lower()] for s in query.seniority if s.lower() in _SENIORITY]
        if seniority:
            body["seniority"] = seniority
        if query.geographies:
            body["countries"] = query.geographies
        if query.keywords:
            body["skills"] = query.keywords
        account: dict = {}
        if query.industries:
            account["keywords"] = query.industries
        if query.company_size_min is not None or query.company_size_max is not None:
            account["headcount"] = {
                k: v for k, v in {
                    "from": query.company_size_min,
                    "to": query.company_size_max,
                }.items() if v is not None
            }
        if account:
            body["account"] = account
        return body

    async def _redeem(self, client: httpx.AsyncClient, redeem_ids: list[str]) -> list[dict]:
        """Full profiles for previews — consumes Cognism credits, 20 ids/call."""
        full: list[dict] = []
        for i in range(0, len(redeem_ids), _REDEEM_BATCH):
            r = await client.post(
                f"{_API}/search/contact/redeem",
                headers=self._headers(),
                json={"redeemIds": redeem_ids[i:i + _REDEEM_BATCH]},
            )
            if r.status_code in (401, 403):
                raise ProviderError("Cognism rejected the API key (401/403) — check the vaulted key.")
            if r.status_code == 429:
                raise ProviderError("Cognism redeem rate limit hit — retry in a minute.")
            r.raise_for_status()
            payload = r.json() or {}
            full.extend(payload.get("results") or payload.get("data") or [])
        return full

    async def search(self, query: ProviderQuery) -> list[ProviderLead]:
        want = min(query.max_results, 100)
        client, owns = self._http(60)
        try:
            r = await client.post(
                f"{_API}/search/contact/search",
                params={"indexSize": max(want, 20)},
                headers=self._headers(),
                json=self._search_body(query),
            )
            if r.status_code in (401, 403):
                raise ProviderError("Cognism rejected the API key (401/403) — check the vaulted key.")
            if r.status_code == 400:
                raise ProviderError(f"Cognism rejected the query: {r.text[:300]}")
            r.raise_for_status()
            previews = (r.json() or {}).get("results") or []

            redeem_ids = [p["redeemId"] for p in previews[:want] if p.get("redeemId")]
            full = {c.get("id"): c for c in await self._redeem(client, redeem_ids)} if redeem_ids else {}
        finally:
            if owns:
                await client.aclose()

        leads: list[ProviderLead] = []
        for p in previews[:want]:
            f = full.get(p.get("id")) or {}
            account = (f.get("account") or p.get("account")) or {}
            leads.append(ProviderLead(
                first_name=f.get("firstName") or p.get("firstName"),
                last_name=f.get("lastName") or p.get("lastName"),
                corporate_email=f.get("email"),
                linkedin_url=f.get("linkedinUrl"),
                title=f.get("jobTitle") or p.get("jobTitle"),
                company_name=account.get("name"),
                company_domain=account.get("domain") or account.get("website"),
            ))
        return leads

    async def enrich(self, lead: ProviderLead) -> ProviderLead:
        """Match one contact via Enrich → redeem the preview for full data."""
        match_input = {k: v for k, v in {
            "firstName": lead.first_name,
            "lastName": lead.last_name,
            "linkedinUrl": lead.linkedin_url,
            "email": lead.corporate_email,
        }.items() if v}
        if lead.company_name:
            match_input["account"] = {"names": [lead.company_name]}

        client, owns = self._http(45)
        try:
            r = await client.post(
                f"{_API}/search/contact/enrich",
                headers=self._headers(),
                json=match_input,
            )
            if r.status_code in (401, 403):
                raise ProviderError("Cognism rejected the API key (401/403) — check the vaulted key.")
            r.raise_for_status()
            preview = (r.json() or {}).get("result") or {}
            if preview.get("redeemId"):
                full = await self._redeem(client, [preview["redeemId"]])
                if full:
                    c = full[0]
                    lead.corporate_email = c.get("email") or lead.corporate_email
                    lead.linkedin_url = c.get("linkedinUrl") or lead.linkedin_url
        finally:
            if owns:
                await client.aclose()
        return lead
