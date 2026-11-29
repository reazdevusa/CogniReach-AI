"""Outbound real-time webhook engine — Slack, HubSpot, Zapier, Calendly, custom.

Every payload is HMAC-SHA256 signed (X-CogniReach-Signature) and delivered with
exponential-backoff retries from the Celery 'monitor' queue.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import WebhookEndpoint


def sign_payload(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def render_slack(event: str, data: dict) -> dict:
    lead = data.get("lead_name") or data.get("lead") or "a lead"
    text = {
        "positive_reply": f":tada: *Positive reply* from {lead} — {data.get('snippet', '')}",
        "booked_call": f":calendar: *Call booked* with {lead}",
        "sequence_paused": f":pause_button: Sequence paused for {lead} ({data.get('reason', '')})",
        "cap_reached": f":warning: Daily cap reached for campaign {data.get('campaign', '')}",
    }.get(event, f"CogniReach event `{event}` for {lead}")
    return {"text": text}


async def dispatch_event(session: AsyncSession, tenant_id: str, event: str, data: dict) -> int:
    """Enqueue delivery to every active endpoint subscribed to `event`."""
    res = await session.execute(
        select(WebhookEndpoint).where(
            WebhookEndpoint.tenant_id == tenant_id,
            WebhookEndpoint.is_active.is_(True),
        )
    )
    endpoints = [e for e in res.scalars() if not e.subscribed_events or event in e.subscribed_events]
    for ep in endpoints:
        from app.workers.tasks import deliver_webhook  # deferred import (celery)

        body = {
            "event": event,
            "tenant_id": tenant_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        if ep.provider == "slack":
            body["slack"] = render_slack(event, data)
        deliver_webhook.apply_async(
            args=[ep.id and str(ep.id), ep.url, ep.provider, ep.secret, body],
            queue="monitor",
        )
    return len(endpoints)


async def deliver(url: str, provider: str, secret: str, body: dict) -> bool:
    payload = dict(body)
    if provider == "slack":
        payload = body.get("slack", body)
    raw = json.dumps(payload).encode()
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(
            url,
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-CogniReach-Signature": sign_payload(secret, raw),
            },
        )
        return r.status_code < 400
