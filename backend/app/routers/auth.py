"""Tenant registration, login, session, and password reset."""
import re
import uuid

import jwt
import structlog
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.ratelimit import rate_limit
from app.core.security import (
    create_access_token, create_reset_token, create_verify_token,
    decode_access_token, decode_reset_token, decode_verify_token,
    hash_password, verify_password,
)
from app.database import get_db
from app.deps import AuthContext, get_auth
from app.models import Tenant, User
from app.schemas import (
    ForgotPasswordRequest, LoginRequest, MeResponse, RegisterRequest,
    ResetPasswordRequest, TokenResponse,
)

log = structlog.get_logger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

_auth_limit = rate_limit("auth", settings.auth_rate_limit_attempts, settings.auth_rate_limit_window_s)


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "tenant"


def _token_response(user: User, tenant: Tenant) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user.id, tenant.id, user.role),
        tenant_id=tenant.id, plan_tier=tenant.plan_tier.value,
        credit_balance=tenant.credit_balance, hitl_mode=tenant.hitl_mode,
    )


@router.post("/register", response_model=TokenResponse, dependencies=[Depends(_auth_limit)])
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    exists = await db.execute(select(User).where(User.email == body.email))
    if exists.scalar_one_or_none():
        raise HTTPException(409, "Email already registered")

    slug = _slugify(body.company_name)
    i = 0
    while (await db.execute(select(Tenant).where(Tenant.slug == slug))).scalar_one_or_none():
        i += 1
        slug = f"{_slugify(body.company_name)}-{i}"

    tenant = Tenant(company_name=body.company_name, slug=slug, credit_balance=0)
    db.add(tenant)
    await db.flush()
    user = User(
        tenant_id=tenant.id, email=body.email, full_name=body.full_name,
        password_hash=hash_password(body.password), role="admin",
    )
    db.add(user)
    await db.commit()
    await _send_verification(user)
    return _token_response(user, tenant)


# ---------------------------------------------------------------- email verification

TRIAL_CREDITS = 250


async def _send_verification(user: User) -> None:
    token = create_verify_token(user.id)
    verify_url = f"{settings.frontend_url}/verify-email?token={token}"
    try:
        from app.services.emailer import EmailSender
        await EmailSender().send(
            to=user.email, subject="Verify your CogniReach email",
            body=(f"Hi {user.full_name},\n\nConfirm your email to activate your "
                  f"workspace and claim {TRIAL_CREDITS} trial credits:\n{verify_url}\n\n"
                  f"Link expires in 48 hours."),
            from_name="CogniReach",
            from_addr=f"no-reply@{settings.email_from_domain}",
        )
    except Exception as exc:
        log.warning("verify_email_failed", error=str(exc))
    if settings.app_env != "production":
        log.info("verify_email_link", url=verify_url)


@router.post("/verify-email", dependencies=[Depends(_auth_limit)])
async def verify_email(body: dict, db: AsyncSession = Depends(get_db)):
    try:
        user_id = decode_verify_token(body.get("token", ""))
    except jwt.PyJWTError:
        raise HTTPException(400, "Invalid or expired verification link")
    user = (await db.execute(
        select(User).where(User.id == user_id, User.is_active.is_(True)))).scalar_one_or_none()
    if user is None:
        raise HTTPException(400, "Invalid or expired verification link")
    granted = 0
    if not user.email_verified:
        user.email_verified = True
        from app.services.credits import credit
        granted = TRIAL_CREDITS
        await credit(db, str(user.tenant_id), TRIAL_CREDITS, "trial_welcome",
                     ref_id=f"verify:{user.id}")
        await db.commit()
    return {"verified": True, "trial_credits": granted}


@router.post("/resend-verification", dependencies=[Depends(_auth_limit)])
async def resend_verification(auth: AuthContext = Depends(get_auth),
                              db: AsyncSession = Depends(get_db)):
    user = (await db.execute(
        select(User).where(User.id == auth.user_id, User.is_active.is_(True)))).scalar_one_or_none()
    if user is None:
        raise HTTPException(404, "User not found")
    if user.email_verified:
        return {"ok": True, "already_verified": True}
    await _send_verification(user)
    return {"ok": True}


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(_auth_limit)])
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(User).where(User.email == body.email, User.is_active.is_(True)))
    user = res.scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")
    tenant = (await db.execute(select(Tenant).where(Tenant.id == user.tenant_id))).scalar_one()
    return _token_response(user, tenant)


@router.get("/me", response_model=MeResponse)
async def me(auth: AuthContext = Depends(get_auth), db: AsyncSession = Depends(get_db)):
    """Session introspection — drives the frontend auth guard + user display."""
    user = (await db.execute(select(User).where(User.id == auth.user_id))).scalar_one_or_none()
    tenant = (await db.execute(select(Tenant).where(Tenant.id == auth.tenant_id))).scalar_one_or_none()
    if user is None or tenant is None:
        raise HTTPException(401, "Account no longer exists")
    return MeResponse(
        user_id=user.id, email=user.email, full_name=user.full_name, role=user.role,
        tenant_id=tenant.id, company_name=tenant.company_name,
        plan_tier=tenant.plan_tier.value, credit_balance=tenant.credit_balance,
        hitl_mode=tenant.hitl_mode, email_verified=user.email_verified,
    )


# ---------------------------------------------------------------- password reset

@router.post("/forgot-password", dependencies=[Depends(_auth_limit)])
async def forgot_password(body: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)):
    """Always 200 — never leaks whether an email is registered."""
    res = await db.execute(select(User).where(User.email == body.email, User.is_active.is_(True)))
    user = res.scalar_one_or_none()
    if user is None:
        return {"ok": True}

    token = create_reset_token(user.id)
    reset_url = f"{settings.frontend_url}/reset-password?token={token}"
    try:
        from app.services.emailer import EmailSender
        tenant = (await db.execute(select(Tenant).where(Tenant.id == user.tenant_id))).scalar_one()
        await EmailSender().send(
            to=user.email, subject="Reset your CogniReach password",
            body=f"Hi {user.full_name},\n\nReset your password (valid 15 min):\n{reset_url}\n\nIf you didn't request this, ignore this email.",
            from_name=tenant.company_name if tenant else "CogniReach",
            from_addr=f"no-reply@{settings.email_from_domain}",
        )
    except Exception as exc:
        log.warning("password_reset_email_failed", error=str(exc))
    if settings.app_env != "production":
        log.info("password_reset_link", url=reset_url)  # dev convenience when no SMTP configured
    return {"ok": True}


@router.post("/reset-password", dependencies=[Depends(_auth_limit)])
async def reset_password(body: ResetPasswordRequest, db: AsyncSession = Depends(get_db)):
    try:
        user_id = decode_reset_token(body.token)
    except jwt.PyJWTError:
        raise HTTPException(400, "Invalid or expired reset link")
    res = await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))
    user = res.scalar_one_or_none()
    if user is None:
        raise HTTPException(400, "Invalid or expired reset link")
    user.password_hash = hash_password(body.password)
    await db.commit()
    return {"ok": True}
