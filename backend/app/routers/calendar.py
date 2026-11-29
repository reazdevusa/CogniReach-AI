"""Google Calendar OAuth — one-click connect flow.

Three booking paths now coexist:
  1. Calendly link        — tenant.settings_json["calendly_url"]
  2. Manual access token  — settings_json["google_calendar"]["access_token"]
  3. OAuth connect        — this router; stores access+refresh tokens so
                            calendar_service refreshes itself forever.

GET  /calendar/google/connect   → {"url": consent-url}   (authed)
GET  /calendar/google/callback  → code exchange → store → redirect to settings
GET  /calendar/status           → connection status
POST /calendar/disconnect       → drop tokens
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import Tenant

router = APIRouter(prefix="/calendar", tags=["calendar"])

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/calendar.events"


def _redirect_uri() -> str:
    return (settings.google_oauth_redirect
            or f"{settings.api_base_url}/api/v1/calendar/google/callback")


def _state(tenant_id) -> str:
    tid = str(tenant_id)
    sig = hmac.new(settings.secret_key.encode(), tid.encode(),
                   hashlib.sha256).hexdigest()[:24]
    return f"{tid}.{sig}"


def _unsign_state(state: str) -> str:
    try:
        tenant_id, sig = state.rsplit(".", 1)
    except ValueError:
        raise HTTPException(400, "Invalid OAuth state")
    expected = hmac.new(settings.secret_key.encode(), tenant_id.encode(),
                        hashlib.sha256).hexdigest()[:24]
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(400, "Invalid OAuth state")
    return tenant_id


@router.get("/google/connect")
async def google_connect(auth: AuthContext = Depends(get_auth)):
    if not (settings.google_client_id and settings.google_client_secret):
        raise HTTPException(
            501, "Google OAuth not configured — set GOOGLE_CLIENT_ID and "
                 "GOOGLE_CLIENT_SECRET in backend/.env, then use the manual "
                 "token field or Calendly link meanwhile.")
    url = (f"{AUTH_URL}?" + urlencode({
        "client_id": settings.google_client_id,
        "redirect_uri": _redirect_uri(),
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",      # we need the refresh_token
        "prompt": "consent",           # force refresh_token on re-connects
        "state": _state(str(auth.tenant_id)),
    }))
    return {"url": url}


@router.get("/google/callback")
async def google_callback(code: str | None = Query(None),
                          state: str | None = Query(None),
                          error: str | None = Query(None),
                          db: AsyncSession = Depends(get_db)):
    fail = f"{settings.frontend_url}/dashboard/integrations?calendar=error"
    if error or not code or not state:
        return RedirectResponse(fail)
    tenant_id = _unsign_state(state)

    async with httpx.AsyncClient(timeout=15) as http:
        r = await http.post(TOKEN_URL, data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": _redirect_uri(),
            "grant_type": "authorization_code",
        })
    if r.status_code != 200:
        return RedirectResponse(fail)
    tok = r.json()

    tenant = (await db.execute(
        select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
    if not tenant:
        return RedirectResponse(fail)
    sj = dict(tenant.settings_json or {})
    sj["google_calendar"] = {
        "access_token": tok.get("access_token"),
        "refresh_token": tok.get("refresh_token"),
        "expires_at": (datetime.now(timezone.utc)
                       + timedelta(seconds=tok.get("expires_in", 3600))
                       ).isoformat(),
        "scope": tok.get("scope", SCOPE),
        "connected_via": "oauth",
    }
    tenant.settings_json = sj
    await db.commit()
    return RedirectResponse(
        f"{settings.frontend_url}/dashboard/integrations?calendar=connected")


@router.get("/status")
async def calendar_status(auth: AuthContext = Depends(get_auth),
                          db: AsyncSession = Depends(get_tenant_db)):
    tenant = (await db.execute(
        select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    sj = tenant.settings_json or {}
    gc = sj.get("google_calendar") or {}
    return {
        "google_connected": bool(gc.get("access_token")),
        "google_auto_refresh": bool(gc.get("refresh_token")),
        "google_expires_at": gc.get("expires_at"),
        "calendly_url": sj.get("calendly_url"),
    }


@router.post("/disconnect")
async def calendar_disconnect(auth: AuthContext = Depends(get_auth),
                              db: AsyncSession = Depends(get_tenant_db)):
    tenant = (await db.execute(
        select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
    sj = dict(tenant.settings_json or {})
    sj.pop("google_calendar", None)
    tenant.settings_json = sj
    await db.commit()
    return {"ok": True}
