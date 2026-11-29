"""FastAPI dependencies: auth context + tenant-scoped DB session."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import AsyncIterator

import jwt
from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.database import get_db, tenant_db

# auto_error=False so SSE clients can authenticate via ?token= —
# EventSource cannot set Authorization headers.
bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    role: str


async def get_auth(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    token: str | None = Query(default=None),
) -> AuthContext:
    raw = creds.credentials if creds else token
    if not raw:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing credentials")
    try:
        payload = decode_access_token(raw)
        return AuthContext(
            user_id=uuid.UUID(payload["sub"]),
            tenant_id=uuid.UUID(payload["tid"]),
            role=payload.get("role", "viewer"),
        )
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from exc


async def get_tenant_db(
    auth: AuthContext = Depends(get_auth),
) -> AsyncIterator[AsyncSession]:
    """RLS-enforced session scoped to the caller's tenant."""
    async with tenant_db(str(auth.tenant_id)) as session:
        yield session


def require_role(*roles: str):
    async def checker(auth: AuthContext = Depends(get_auth)) -> AuthContext:
        if auth.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role")
        return auth

    return checker
