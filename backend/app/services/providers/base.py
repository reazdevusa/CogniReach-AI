"""Licensed B2B data providers — pluggable lead-source layer.

Every provider implements `search()`/`enrich()` and normalizes results into
`ProviderLead`, so ingestion, dedup and the agent pipeline are provider-agnostic.

BYOK model: tenants store their own provider API key in the credentials vault
(kind=api_key, label=<provider name>) — the license stays with the customer and
CogniReach never redistributes provider data across tenants.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import vault
from app.models import CredentialKind, CredentialsVault


@dataclass
class ProviderQuery:
    """Normalized search across providers — fields map onto the campaign ICP."""
    roles: list[str] = field(default_factory=list)
    seniority: list[str] = field(default_factory=list)
    geographies: list[str] = field(default_factory=list)
    industries: list[str] = field(default_factory=list)
    company_size_min: int | None = None
    company_size_max: int | None = None
    keywords: list[str] = field(default_factory=list)
    max_results: int = 25


@dataclass
class ProviderLead:
    first_name: str | None = None
    last_name: str | None = None
    corporate_email: str | None = None
    linkedin_url: str | None = None
    title: str | None = None
    phone: str | None = None
    company_name: str | None = None
    company_domain: str | None = None

    def to_ingest_item(self) -> dict:
        return {k: v for k, v in {
            "first_name": self.first_name, "last_name": self.last_name,
            "corporate_email": self.corporate_email, "linkedin_url": self.linkedin_url,
            "title": self.title, "phone": self.phone, "company_name": self.company_name,
            "company_domain": self.company_domain,
        }.items() if v}


class ProviderError(Exception):
    pass


class ProviderNotConfigured(ProviderError):
    """Tenant has no API key vaulted for this provider."""


class LeadProvider:
    """Base class — subclasses set `name`/`display_name` and implement search()."""

    name: str = ""
    display_name: str = ""
    homepage: str = ""
    implemented: bool = True

    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None) -> None:
        self.api_key = api_key
        self._client = client  # injectable for tests

    def _http(self, timeout: float = 60) -> tuple[httpx.AsyncClient, bool]:
        """(client, owns_it) — owns_it means caller must close."""
        if self._client is not None:
            return self._client, False
        return httpx.AsyncClient(timeout=timeout), True

    async def search(self, query: ProviderQuery) -> list[ProviderLead]:
        raise NotImplementedError

    async def enrich(self, lead: ProviderLead) -> ProviderLead:
        """Fill missing email/fields for a lead already ingested."""
        return lead


class UnimplementedProvider(LeadProvider):
    implemented = False

    async def search(self, query: ProviderQuery) -> list[ProviderLead]:
        raise ProviderError(
            f"{self.display_name} requires an enterprise contract — "
            "vault your API key and contact us to enable this connector."
        )


# ---------------------------------------------------------------------------
# Registry — populated after subclass definitions in __init__ to avoid cycles.

_REGISTRY: dict[str, type[LeadProvider]] = {}


def register(cls: type[LeadProvider]) -> type[LeadProvider]:
    _REGISTRY[cls.name] = cls
    return cls


def provider_names() -> list[str]:
    return list(_REGISTRY)


def get_provider_class(name: str) -> type[LeadProvider]:
    cls = _REGISTRY.get(name)
    if cls is None:
        raise ProviderError(f"Unknown provider '{name}' — available: {', '.join(_REGISTRY)}")
    return cls


async def resolve_provider(session: AsyncSession, tenant_id, name: str) -> LeadProvider:
    """Instantiate a provider with the tenant's vaulted BYOK key."""
    cls = get_provider_class(name)
    res = await session.execute(
        select(CredentialsVault).where(
            CredentialsVault.tenant_id == tenant_id,
            CredentialsVault.kind == CredentialKind.API_KEY,
            CredentialsVault.label == name,
        )
    )
    row = res.scalar_one_or_none()
    if row is None:
        raise ProviderNotConfigured(
            f"No {cls.display_name} API key in vault — add one under "
            f"Settings → Data providers (label: '{name}')."
        )
    api_key = vault.decrypt(str(tenant_id), row.ciphertext)
    return cls(api_key)


async def configured_providers(session: AsyncSession, tenant_id) -> set[str]:
    res = await session.execute(
        select(CredentialsVault.label).where(
            CredentialsVault.tenant_id == tenant_id,
            CredentialsVault.kind == CredentialKind.API_KEY,
            CredentialsVault.label.in_(_REGISTRY.keys()),
        )
    )
    return set(res.scalars().all())
