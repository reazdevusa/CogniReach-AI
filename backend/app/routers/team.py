"""Team seats — member list, invites, role management (RBAC surface).

Roles: admin (everything), member (campaigns/leads/pitches), viewer (read-only).
Invites are signed random tokens, sha256-hashed at rest, 7-day expiry.
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import structlog
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import create_access_token, hash_password
from app.database import get_db
from app.deps import AuthContext, get_auth, get_tenant_db, require_role
from app.models import TeamInvite, Tenant, User
from app.schemas import (
    AcceptInviteRequest, InviteCreate, InviteOut, MemberOut, RoleUpdate,
    TokenResponse,
)
from app.services import audit

log = structlog.get_logger(__name__)
router = APIRouter(prefix="/team", tags=["team"])

_admin = require_role("admin")


@router.get("/members", response_model=list[MemberOut])
async def list_members(auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(User).where(User.tenant_id == auth.tenant_id).order_by(User.created_at)
    )
    return [MemberOut.model_validate(u) for u in res.scalars()]


@router.get("/invites", response_model=list[InviteOut])
async def list_invites(auth: AuthContext = Depends(_admin),
                       db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(TeamInvite).where(
            TeamInvite.tenant_id == auth.tenant_id, TeamInvite.accepted_at.is_(None)
        )
    )
    return [InviteOut.model_validate(i) for i in res.scalars()]


@router.post("/invite", response_model=InviteOut, status_code=201)
async def invite_member(body: InviteCreate, auth: AuthContext = Depends(_admin),
                        db: AsyncSession = Depends(get_tenant_db)):
    existing = (await db.execute(
        select(User).where(User.email == body.email)
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(409, "Email already belongs to a workspace")

    token = secrets.token_urlsafe(32)
    invite = TeamInvite(
        tenant_id=auth.tenant_id, email=body.email.lower(), role=body.role,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        invited_by=auth.user_id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.add(invite)
    await audit.record(db, auth.tenant_id, auth.user_id, "team.invite",
                       target_type="user", target_id=body.email, meta={"role": body.role})

    # email the invite — failure is non-fatal (token is still retrievable by admin)
    invite_url = f"{settings.frontend_url}/accept-invite?token={token}"
    try:
        from app.services.emailer import EmailSender
        tenant = (await db.execute(select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one()
        await EmailSender().send(
            to=body.email, subject=f"You're invited to {tenant.company_name} on CogniReach",
            body=f"Hi,\n\nYou've been invited as {body.role}.\n\nAccept: {invite_url}\n\nLink expires in 7 days.",
            from_name=tenant.company_name, from_addr=f"no-reply@{settings.email_from_domain}",
        )
    except Exception as exc:
        log.warning("invite_email_failed", error=str(exc))

    await db.commit()
    return InviteOut.model_validate(invite)


@router.post("/accept", response_model=TokenResponse)
async def accept_invite(body: AcceptInviteRequest, db: AsyncSession = Depends(get_db)):
    """Public — redeems an invite token into a seat on the tenant."""
    token_hash = hashlib.sha256(body.token.encode()).hexdigest()
    res = await db.execute(select(TeamInvite).where(TeamInvite.token_hash == token_hash))
    invite = res.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if invite is None or invite.accepted_at or invite.expires_at < now:
        raise HTTPException(400, "Invite link is invalid or expired")

    tenant = (await db.execute(select(Tenant).where(Tenant.id == invite.tenant_id))).scalar_one()
    user = User(
        tenant_id=invite.tenant_id, email=invite.email, full_name=body.full_name,
        password_hash=hash_password(body.password), role=invite.role,
    )
    db.add(user)
    invite.accepted_at = now
    await audit.record(db, invite.tenant_id, None, "team.accept_invite",
                       target_type="user", target_id=invite.email)
    await db.commit()
    return TokenResponse(
        access_token=create_access_token(user.id, tenant.id, user.role),
        tenant_id=tenant.id, plan_tier=tenant.plan_tier.value,
        credit_balance=tenant.credit_balance, hitl_mode=tenant.hitl_mode,
    )


@router.patch("/{user_id}/role", response_model=MemberOut)
async def update_role(user_id: uuid.UUID, body: RoleUpdate,
                      auth: AuthContext = Depends(_admin),
                      db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(User).where(User.id == user_id, User.tenant_id == auth.tenant_id)
    )
    user = res.scalar_one_or_none()
    if user is None:
        raise HTTPException(404, "Member not found")
    if user.id == auth.user_id and body.role != "admin":
        raise HTTPException(400, "You can't demote yourself")
    user.role = body.role
    await audit.record(db, auth.tenant_id, auth.user_id, "team.role_change",
                       target_type="user", target_id=str(user_id), meta={"role": body.role})
    await db.commit()
    return MemberOut.model_validate(user)


@router.delete("/{user_id}", status_code=204)
async def remove_member(user_id: uuid.UUID, auth: AuthContext = Depends(_admin),
                        db: AsyncSession = Depends(get_tenant_db)):
    if user_id == auth.user_id:
        raise HTTPException(400, "You can't remove yourself")
    res = await db.execute(
        select(User).where(User.id == user_id, User.tenant_id == auth.tenant_id)
    )
    user = res.scalar_one_or_none()
    if user is None:
        raise HTTPException(404, "Member not found")
    user.is_active = False
    await audit.record(db, auth.tenant_id, auth.user_id, "team.remove",
                       target_type="user", target_id=str(user_id))
    await db.commit()
