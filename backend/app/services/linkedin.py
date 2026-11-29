"""LinkedIn dispatch via Unipile (primary) — session creds come from the vault."""
from __future__ import annotations

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import vault
from app.models import CredentialKind, CredentialsVault


class LinkedInClient:
    def __init__(self, account_id: str, base_url: str, api_key: str) -> None:
        self.account_id = account_id
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"X-API-KEY": api_key, "Accept": "application/json"},
            timeout=45,
        )

    async def send_connection_request(self, provider_id: str, message: str) -> str:
        r = await self._client.post(
            "/users/invite",
            json={"account_id": self.account_id, "provider_id": provider_id, "message": message[:300]},
        )
        r.raise_for_status()
        return r.json().get("invitation_id", "")

    async def send_message(self, provider_id: str, text: str) -> str:
        r = await self._client.post(
            "/chats",
            json={"account_id": self.account_id, "attendees_ids": [provider_id], "text": text},
        )
        r.raise_for_status()
        return r.json().get("chat_id", "")

    async def send_inmail(self, provider_id: str, subject: str, body: str) -> str:
        r = await self._client.post(
            "/inmail",
            json={"account_id": self.account_id, "provider_id": provider_id,
                  "subject": subject, "body": body},
        )
        r.raise_for_status()
        return r.json().get("inmail_id", "")

    async def aclose(self) -> None:
        await self._client.aclose()


async def linkedin_client_for_tenant(session: AsyncSession, tenant_id: str) -> LinkedInClient:
    """Load tenant's encrypted LinkedIn session (li_at cookie / Unipile account id)."""
    res = await session.execute(
        select(CredentialsVault).where(
            CredentialsVault.tenant_id == tenant_id,
            CredentialsVault.kind == CredentialKind.LINKEDIN_SESSION,
            CredentialsVault.label == "unipile_account",
        )
    )
    row = res.scalar_one_or_none()
    if row is None:
        raise RuntimeError("No LinkedIn account configured for tenant")
    account_id = vault.decrypt(str(tenant_id), row.ciphertext)
    return LinkedInClient(account_id, settings.unipile_base_url, settings.unipile_api_key or "")
