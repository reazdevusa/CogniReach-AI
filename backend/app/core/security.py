"""JWT auth + password hashing + signed unsubscribe/reset tokens."""
from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import settings

_BCRYPT_MAX = 72  # bcrypt truncates at 72 bytes


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:_BCRYPT_MAX], bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:_BCRYPT_MAX], password_hash.encode())
    except ValueError:
        return False


def create_access_token(user_id: uuid.UUID, tenant_id: uuid.UUID, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "tid": str(tenant_id),
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_ttl_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])


# ---------------------------------------------------------------- password reset

def create_reset_token(user_id: uuid.UUID, ttl_minutes: int = 15) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(user_id), "typ": "password_reset", "iat": now,
         "exp": now + timedelta(minutes=ttl_minutes)},
        settings.secret_key, algorithm=settings.jwt_algorithm,
    )


def decode_reset_token(token: str) -> uuid.UUID:
    payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    if payload.get("typ") != "password_reset":
        raise jwt.InvalidTokenError("not a reset token")
    return uuid.UUID(payload["sub"])


# ---------------------------------------------------------------- email verification

def create_verify_token(user_id: uuid.UUID, ttl_hours: int = 48) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(user_id), "typ": "email_verify", "iat": now,
         "exp": now + timedelta(hours=ttl_hours)},
        settings.secret_key, algorithm=settings.jwt_algorithm,
    )


def decode_verify_token(token: str) -> uuid.UUID:
    payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    if payload.get("typ") != "email_verify":
        raise jwt.InvalidTokenError("not a verification token")
    return uuid.UUID(payload["sub"])


# ---------------------------------------------------------------- unsubscribe links

def unsub_signature(lead_id: uuid.UUID) -> str:
    """HMAC-signed opt-out token — stateless, no DB row needed."""
    return hmac.new(
        settings.secret_key.encode(), f"unsub:{lead_id}".encode(), hashlib.sha256
    ).hexdigest()[:32]


def verify_unsub_signature(lead_id: uuid.UUID, sig: str) -> bool:
    return hmac.compare_digest(unsub_signature(lead_id), sig)
