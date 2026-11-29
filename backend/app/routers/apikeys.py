"""Tenant API keys — create/list/revoke. Keys are sha256-hashed; the raw key
is returned exactly once at creation (`crk_…`)."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_tenant_db, require_role
from app.models import ApiKey
from app.schemas import ApiKeyCreate, ApiKeyCreated, ApiKeyOut
from app.services import audit

router = APIRouter(prefix="/settings/api-keys", tags=["api-keys"])

_admin = require_role("admin")


@router.get("", response_model=list[ApiKeyOut])
async def list_keys(auth: AuthContext = Depends(_admin),
                    db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(ApiKey).where(ApiKey.tenant_id == auth.tenant_id).order_by(ApiKey.created_at.desc())
    )
    return [ApiKeyOut.model_validate(k) for k in res.scalars()]


@router.post("", response_model=ApiKeyCreated, status_code=201)
async def create_key(body: ApiKeyCreate, auth: AuthContext = Depends(_admin),
                     db: AsyncSession = Depends(get_tenant_db)):
    raw = f"crk_{secrets.token_urlsafe(32)}"
    key = ApiKey(
        tenant_id=auth.tenant_id, name=body.name,
        prefix=raw[:12], key_hash=hashlib.sha256(raw.encode()).hexdigest(),
        scopes=body.scopes,
    )
    db.add(key)
    await audit.record(db, auth.tenant_id, auth.user_id, "apikey.create",
                       target_type="api_key", target_id=body.name)
    await db.commit()
    out = ApiKeyCreated.model_validate(key)
    out.key = raw
    return out


@router.delete("/{key_id}", status_code=204)
async def revoke_key(key_id: uuid.UUID, auth: AuthContext = Depends(_admin),
                     db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.tenant_id == auth.tenant_id)
    )
    key = res.scalar_one_or_none()
    if key is None:
        raise HTTPException(404, "API key not found")
    key.is_active = False
    key.revoked_at = datetime.now(timezone.utc)
    await audit.record(db, auth.tenant_id, auth.user_id, "apikey.revoke",
                       target_type="api_key", target_id=key.name)
    await db.commit()
