"""Calendar integration — Google Calendar free/busy + event insert, with a
Calendly-link fallback when no Google token is connected.

Token storage: `tenant.settings_json["google_calendar"]` holds
{"access_token": ..., "refresh_token": ...} written by POST
/universal/execute's `calendar_token` param or by a future OAuth flow.
The service uses only the access token — refresh requires Google OAuth
client secrets which live in settings.json["google_client_secret"] +
env GOOGLE_CLIENT_ID when deployed.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BookedMeeting, TargetMatch, Tenant

log = logging.getLogger(__name__)

CAL_API = "https://www.googleapis.com/calendar/v3"
BUSY_START_HOUR = 9       # business-hours window for auto-slot selection
BUSY_END_HOUR = 17
SLOT_MINUTES = 30


def _calendar_token(tenant: Tenant) -> str | None:
    gc = (tenant.settings_json or {}).get("google_calendar") or {}
    return gc.get("access_token") or (tenant.settings_json or {}).get(
        "calendar_token")


async def fresh_token(session: AsyncSession, tenant: Tenant) -> str | None:
    """Access token, refreshed via stored refresh_token when expired.

    OAuth-connected tenants self-heal forever; manually pasted tokens just
    return as-is (they die after ~1h — that's inherent)."""
    from app.config import settings

    gc = dict((tenant.settings_json or {}).get("google_calendar") or {})
    tok = gc.get("access_token") or (tenant.settings_json or {}).get(
        "calendar_token")
    exp = gc.get("expires_at")
    fresh = False
    if exp:
        try:
            fresh = datetime.fromisoformat(exp) > (
                datetime.now(timezone.utc) + timedelta(seconds=90))
        except ValueError:
            pass
    if not tok or fresh:
        return tok
    rt = gc.get("refresh_token")
    if not rt or not (settings.google_client_id
                      and settings.google_client_secret):
        return tok  # stale but unrefreshable — best effort
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.post(
                "https://oauth2.googleapis.com/token", data={
                    "refresh_token": rt,
                    "client_id": settings.google_client_id,
                    "client_secret": settings.google_client_secret,
                    "grant_type": "refresh_token"})
        if r.status_code != 200:
            return tok
        data = r.json()
    except Exception:
        return tok
    sj = dict(tenant.settings_json or {})
    gc["access_token"] = data["access_token"]
    gc["expires_at"] = (datetime.now(timezone.utc)
                        + timedelta(seconds=data.get("expires_in", 3600))
                        ).isoformat()
    sj["google_calendar"] = gc
    tenant.settings_json = sj
    await session.flush()
    return data["access_token"]


async def save_calendar_token(
    session: AsyncSession, tenant: Tenant, token: str,
) -> None:
    sj = dict(tenant.settings_json or {})
    gc = dict(sj.get("google_calendar") or {})
    gc["access_token"] = token
    sj["google_calendar"] = gc
    tenant.settings_json = sj
    await session.flush()


def calendly_link(tenant: Tenant) -> str | None:
    """Tenant's Calendly booking link — used as the pitch CTA when no
    Google token is connected, and booked via the existing Calendly
    webhook (meetings machinery)."""
    return (tenant.settings_json or {}).get("calendly_url")


async def free_slots(token: str, days_ahead: int = 5) -> list[datetime]:
    """Next open 30-min slots in business hours via Google free/busy."""
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=days_ahead)
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.post(
                f"{CAL_API}/freeBusy",
                headers={"Authorization": f"Bearer {token}"},
                json={"timeMin": now.isoformat(), "timeMax": end.isoformat(),
                      "items": [{"id": "primary"}]})
            if r.status_code != 200:
                log.warning("freeBusy %s: %s", r.status_code, r.text[:200])
                return []
            busy = [(datetime.fromisoformat(b["start"].replace("Z", "+00:00")),
                     datetime.fromisoformat(b["end"].replace("Z", "+00:00")))
                    for b in r.json()["calendars"]["primary"].get("busy", [])]
    except Exception as e:
        log.warning("freeBusy failed: %s", e)
        return []

    slots: list[datetime] = []
    cursor = now + timedelta(hours=1)
    cursor = cursor.replace(minute=0, second=0, microsecond=0)
    while cursor < end and len(slots) < 10:
        slot_end = cursor + timedelta(minutes=SLOT_MINUTES)
        in_hours = BUSY_START_HOUR <= cursor.hour < BUSY_END_HOUR
        free = all(slot_end <= s or cursor >= e for s, e in busy)
        if in_hours and free and cursor.weekday() < 5:
            slots.append(cursor)
        cursor += timedelta(minutes=SLOT_MINUTES)
    return slots


async def create_event(
    token: str, *, attendee_email: str, summary: str,
    start: datetime, duration_min: int = SLOT_MINUTES,
    description: str = "",
) -> dict | None:
    """Insert a Google Calendar event with a Meet link + attendee invite.
    Returns {event_id, meeting_url} or None."""
    body = {
        "summary": summary,
        "description": description,
        "start": {"dateTime": start.isoformat(), "timeZone": "UTC"},
        "end": {"dateTime": (start + timedelta(minutes=duration_min))
                .isoformat(), "timeZone": "UTC"},
        "attendees": [{"email": attendee_email}],
        "conferenceData": {
            "createRequest": {"requestId": f"cr-{start.timestamp():.0f}",
                              "conferenceSolutionKey": {"type": "hangoutsMeet"}}},
    }
    try:
        async with httpx.AsyncClient(timeout=20) as http:
            r = await http.post(
                f"{CAL_API}/calendars/primary/events?conferenceDataVersion=1&sendUpdates=all",
                headers={"Authorization": f"Bearer {token}"},
                json=body)
            if r.status_code not in (200, 201):
                log.warning("calendar insert %s: %s", r.status_code, r.text[:300])
                return None
            ev = r.json()
            link = (ev.get("conferenceData", {}).get("entryPoints") or [{}])
            return {"event_id": ev.get("id"),
                    "meeting_url": link[0].get("uri") if link else None}
    except Exception as e:
        log.warning("calendar insert failed: %s", e)
        return None


async def auto_book(
    session: AsyncSession, *, tenant: Tenant, match: TargetMatch,
) -> BookedMeeting | None:
    """Pick the next open slot on the tenant's calendar and book the match
    into it. Returns None when no calendar token is connected — the caller
    should then surface the Calendly CTA instead."""
    token = await fresh_token(session, tenant)
    if not token or not match.entity_email:
        return None
    slots = await free_slots(token)
    if not slots:
        log.info("no free slots for tenant %s", tenant.id)
        return None
    ev = await create_event(
        token, attendee_email=match.entity_email,
        summary=f"CogniReach intro — {match.entity_name or match.entity_email}",
        start=slots[0],
        description=(match.pitch_text or "")[:2000])
    if not ev:
        return None
    bm = BookedMeeting(
        tenant_id=tenant.id, target_match_id=match.id,
        prospect_email=match.entity_email, meeting_time=slots[0],
        calendar_event_id=ev.get("event_id"),
        meeting_url=ev.get("meeting_url"),
        provider="google_calendar", meeting_status="confirmed")
    session.add(bm)
    match.outreach_status = "booked"
    await session.flush()

    from app.services import graph_service
    await graph_service.link_person(
        tenant.id, "BOOKED", person_id=match.entity_email,
        name=match.entity_name, domain=match.entity_domain,
        company=match.entity_name, when=slots[0].isoformat(),
        meeting_url=ev.get("meeting_url") or "")

    log.info("auto-booked %s at %s for tenant %s",
             match.entity_email, slots[0], tenant.id)
    return bm
