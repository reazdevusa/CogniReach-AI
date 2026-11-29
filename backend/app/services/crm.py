"""Bidirectional CRM sync — HubSpot and Salesforce.

Two jobs:
  1. `lookup_existing` — is this email/domain already a CRM contact? Used at
     ingest so we never cold-email an existing customer or open deal.
  2. `push_lead` — upsert a contact when a lead replies positive / converts.

CRM credentials are vault entries: kind=api_key, label='hubspot' (private-app
token) or 'salesforce' (instance_url|access_token, '|' separated).
"""
from __future__ import annotations

import uuid

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import vault
from app.models import CredentialsVault, Lead

log = structlog.get_logger(__name__)


async def _vault_secret(session: AsyncSession, tenant_id: str | uuid.UUID, label: str) -> str | None:
    res = await session.execute(
        select(CredentialsVault).where(
            CredentialsVault.tenant_id == tenant_id,
            CredentialsVault.label == label,
        )
    )
    cred = res.scalars().first()
    if cred is None:
        return None
    try:
        return vault.decrypt(str(tenant_id), cred.ciphertext)
    except Exception:
        return None


# ------------------------------------------------------------------ HubSpot

async def _hubspot_lookup(token: str, email: str) -> bool:
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(
            "https://api.hubapi.com/crm/v3/objects/contacts/search",
            headers={"Authorization": f"Bearer {token}"},
            json={"filterGroups": [{"filters": [
                {"propertyName": "email", "operator": "EQ", "value": email}
            ]}], "properties": ["email"], "limit": 1},
        )
        return r.status_code == 200 and bool(r.json().get("results"))


async def _hubspot_push(token: str, lead: Lead) -> str | None:
    props = {
        "email": lead.corporate_email,
        "firstname": lead.first_name,
        "lastname": lead.last_name,
        "jobtitle": lead.title,
        "company": lead.company_name,
        "website": lead.company_domain,
        "hs_lead_status": "OPEN",
        "lifecyclestage": "lead",
    }
    props = {k: v for k, v in props.items() if v}
    async with httpx.AsyncClient(timeout=10) as c:
        if lead.corporate_email:
            r = await c.post(
                "https://api.hubapi.com/crm/v3/objects/contacts/search",
                headers={"Authorization": f"Bearer {token}"},
                json={"filterGroups": [{"filters": [
                    {"propertyName": "email", "operator": "EQ", "value": lead.corporate_email}
                ]}], "limit": 1},
            )
            if r.status_code == 200 and r.json().get("results"):
                cid = r.json()["results"][0]["id"]
                await c.patch(
                    f"https://api.hubapi.com/crm/v3/objects/contacts/{cid}",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"properties": props},
                )
                return cid
        r = await c.post(
            "https://api.hubapi.com/crm/v3/objects/contacts",
            headers={"Authorization": f"Bearer {token}"},
            json={"properties": props},
        )
        if r.status_code in (200, 201):
            return r.json().get("id")
        log.warning("hubspot_push_failed", status=r.status_code, body=r.text[:200])
        return None


# ---------------------------------------------------------------- Salesforce

async def _sf_lookup(secret: str, email: str) -> bool:
    instance, token = secret.split("|", 1)
    soql = f"SELECT Id FROM Contact WHERE Email = '{email}' LIMIT 1"
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(
            f"{instance.strip()}/services/data/v61.0/query",
            headers={"Authorization": f"Bearer {token.strip()}"},
            params={"q": soql},
        )
        return r.status_code == 200 and r.json().get("totalSize", 0) > 0


async def _sf_push(secret: str, lead: Lead) -> str | None:
    instance, token = secret.split("|", 1)
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(
            f"{instance.strip()}/services/data/v61.0/sobjects/Contact",
            headers={"Authorization": f"Bearer {token.strip()}"},
            json={
                "Email": lead.corporate_email, "FirstName": lead.first_name,
                "LastName": lead.last_name or "—", "Title": lead.title,
            },
        )
        if r.status_code in (200, 201):
            return r.json().get("id")
        log.warning("salesforce_push_failed", status=r.status_code, body=r.text[:200])
        return None


# ---------------------------------------------------------------- dispatch

async def lookup_existing(session: AsyncSession, tenant_id: str | uuid.UUID, email: str | None) -> bool:
    """True when the email already exists in ANY connected CRM."""
    if not email:
        return False
    for label, fn in (("hubspot", _hubspot_lookup), ("salesforce", _sf_lookup)):
        secret = await _vault_secret(session, tenant_id, label)
        if not secret:
            continue
        try:
            if await fn(secret, email.lower()):
                return True
        except Exception as exc:
            log.warning("crm_lookup_failed", crm=label, error=str(exc))
    return False


async def push_lead(session: AsyncSession, tenant_id: str | uuid.UUID, lead: Lead) -> dict:
    """Upsert the lead into every connected CRM. Returns {crm: id-or-None}."""
    out: dict[str, str | None] = {}
    for label, fn in (("hubspot", _hubspot_push), ("salesforce", _sf_push)):
        secret = await _vault_secret(session, tenant_id, label)
        if not secret:
            continue
        try:
            out[label] = await fn(secret, lead)
        except Exception as exc:
            log.warning("crm_push_failed", crm=label, error=str(exc))
            out[label] = None
    return out
