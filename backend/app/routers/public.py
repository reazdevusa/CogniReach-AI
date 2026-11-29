"""Public unauthenticated routes — unsubscribe handling for CAN-SPAM compliance."""
import base64
import uuid
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import verify_unsub_signature
from app.database import get_db
from app.models import DispatchStatus, EngagementLog, EventType, Lead, LeadStatus, OutreachPitch

router = APIRouter(prefix="/public", tags=["public"])

_PAGE = """<!doctype html><html><body style="font-family:sans-serif;background:#0a0a0f;color:#e4e4e7;
display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0">
<div style="text-align:center"><h1 style="font-weight:600">{title}</h1>
<p style="color:#a1a1aa">{msg}</p></div></body></html>"""


@router.get("/unsubscribe", response_class=HTMLResponse)
async def unsubscribe(lead: uuid.UUID = Query(...), sig: str = Query(...),
                      db: AsyncSession = Depends(get_db)):
    if not verify_unsub_signature(lead, sig):
        raise HTTPException(403, "Invalid unsubscribe link")

    row = (await db.execute(select(Lead).where(Lead.id == lead))).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Unknown lead")

    row.status = LeadStatus.UNSUBSCRIBED
    # suppression list — the address can never be re-contacted, even by a
    # different campaign or a fresh CSV import
    if row.corporate_email:
        from app.services import suppression
        await suppression.add_suppression(
            db, row.tenant_id, row.corporate_email,
            reason="unsubscribed", source="list-unsubscribe",
        )
    # cancel every not-yet-sent pitch for this lead
    await db.execute(
        update(OutreachPitch)
        .where(
            OutreachPitch.lead_id == lead,
            OutreachPitch.dispatch_status.in_([
                DispatchStatus.DRAFT, DispatchStatus.PENDING_APPROVAL,
                DispatchStatus.APPROVED, DispatchStatus.SCHEDULED,
            ]),
        )
        .values(dispatch_status=DispatchStatus.CANCELLED)
    )
    db.add(EngagementLog(
        tenant_id=row.tenant_id, lead_id=lead, event_type=EventType.SEQUENCE_PAUSED,
        meta={"reason": "unsubscribed", "via": "list-unsubscribe"},
    ))
    await db.commit()
    return HTMLResponse(_PAGE.format(
        title="You're unsubscribed",
        msg="No further messages will be sent. This takes effect immediately.",
    ))


# --------------------------------------------------------------------------
# Tracking proxy — when the tenant configures `tracking_domain`, outbound
# links are rewritten through these endpoints so opens/clicks are measured
# on THEIR domain (not the provider's shared tracker → better reputation).

_PIXEL = base64.b64decode(
    "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"  # 1x1 transparent GIF
)


@router.get("/t/o/{pitch_id}.png")
async def track_open(pitch_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Open pixel — embeds in the HTML alternative part of outbound email."""
    pitch = (await db.execute(
        select(OutreachPitch).where(OutreachPitch.id == pitch_id)
    )).scalar_one_or_none()
    if pitch is not None:
        already = (await db.execute(
            select(EngagementLog.id).where(
                EngagementLog.pitch_id == pitch_id,
                EngagementLog.event_type == EventType.OPENED,
            ).limit(1)
        )).scalar_one_or_none()
        if already is None:
            db.add(EngagementLog(
                tenant_id=pitch.tenant_id, pitch_id=pitch.id, lead_id=pitch.lead_id,
                event_type=EventType.OPENED, meta={"via": "tracking_pixel"},
            ))
            await db.commit()
    return Response(content=_PIXEL, media_type="image/gif",
                    headers={"Cache-Control": "no-store"})


@router.get("/t/c/{pitch_id}")
async def track_click(pitch_id: uuid.UUID, u: str = Query(...),
                      db: AsyncSession = Depends(get_db)):
    """Click redirect — records CLICKED, then 302s to the real destination."""
    # `u` arrives already URL-decoded by FastAPI — do NOT unquote again or
    # destinations containing literal %XX sequences would be corrupted.
    dest = u
    parsed = urlparse(dest)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(400, "Invalid destination")
    pitch = (await db.execute(
        select(OutreachPitch).where(OutreachPitch.id == pitch_id)
    )).scalar_one_or_none()
    if pitch is not None:
        db.add(EngagementLog(
            tenant_id=pitch.tenant_id, pitch_id=pitch.id, lead_id=pitch.lead_id,
            event_type=EventType.CLICKED, meta={"dest": dest[:500]},
        ))
        await db.commit()
    return RedirectResponse(dest, status_code=302)


def tracked_url(tracking_domain: str, pitch_id: uuid.UUID, dest: str) -> str:
    return (
        f"https://{tracking_domain}/api/v1/public/t/c/{pitch_id}"
        f"?u={quote(dest, safe='')}"
    )


def tracked_pixel(tracking_domain: str, pitch_id: uuid.UUID) -> str:
    return f"https://{tracking_domain}/api/v1/public/t/o/{pitch_id}.png"
