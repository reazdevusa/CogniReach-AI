"""CogniReach AI — FastAPI application entrypoint."""
from __future__ import annotations

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from app.config import settings
from app.mcp import router as mcp_router
from app.routers import (
    analytics, apikeys, auth, calendar, campaigns, growth, inbox, intent, leads,
    mailboxes, marketplace, meetings, onboarding, pitches, providers, prospects,
    public, public_api, settings as settings_router, team, universal, webhooks,
)

if settings.sentry_dsn:
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=settings.sentry_dsn, traces_sample_rate=0.1)
    except ImportError:
        pass

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.processors.JSONRenderer(),
    ]
)

app = FastAPI(
    title="CogniReach AI",
    version="1.0.0",
    docs_url="/api/docs" if settings.app_env != "production" else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url, "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def public_api_cors(request, call_next):
    """Permissive CORS on /api/public/* — the SDK surface is designed for
    third-party embeds. Auth is via X-CogniReach-API-Key header (no cookies),
    so a wildcard origin is safe here and only here."""
    if not request.url.path.startswith("/api/public/"):
        return await call_next(request)
    if request.method == "OPTIONS":
        from fastapi.responses import Response
        return Response(status_code=204, headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, POST, PATCH, OPTIONS",
            "Access-Control-Allow-Headers":
                "X-CogniReach-API-Key, X-API-Key, Content-Type",
            "Access-Control-Max-Age": "600",
        })
    resp = await call_next(request)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


Instrumentator().instrument(app).expose(app, endpoint="/metrics")

app.include_router(auth.router, prefix="/api/v1")
app.include_router(campaigns.router, prefix="/api/v1")
app.include_router(leads.router, prefix="/api/v1")
app.include_router(pitches.router, prefix="/api/v1")
app.include_router(analytics.router, prefix="/api/v1")
app.include_router(webhooks.router, prefix="/api/v1")
app.include_router(providers.router, prefix="/api/v1")
app.include_router(public.router, prefix="/api/v1")
app.include_router(settings_router.router, prefix="/api/v1")
app.include_router(team.router, prefix="/api/v1")
app.include_router(inbox.router, prefix="/api/v1")
app.include_router(mailboxes.router, prefix="/api/v1")
app.include_router(meetings.router, prefix="/api/v1")
app.include_router(onboarding.router, prefix="/api/v1")
app.include_router(prospects.router, prefix="/api/v1")
app.include_router(apikeys.router, prefix="/api/v1")
app.include_router(marketplace.router, prefix="/api/v1")
app.include_router(growth.router, prefix="/api/v1")
app.include_router(intent.router, prefix="/api/v1")
app.include_router(universal.router, prefix="/api/v1")
app.include_router(calendar.router, prefix="/api/v1")
app.include_router(public_api.router, prefix="/api/public")
app.include_router(mcp_router)


@app.get("/healthz")
async def healthz():
    from app.services import graph_service

    return {"status": "ok", "env": settings.app_env,
            "neo4j": (await graph_service.ping()) if settings.neo4j_uri else None}
