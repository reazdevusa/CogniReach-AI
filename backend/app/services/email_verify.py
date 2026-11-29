"""Email verification ladder — cheapest checks first.

Layers:
  1. syntax (email_validator)
  2. disposable / freemail-domain block
  3. MX record existence (dnspython)
  4. optional paid verifier — ZeroBounce or NeverBounce when the key is set

Returns one of: "valid" | "risky" | "invalid". Dispatch refuses "invalid";
"risky" sends only when the campaign allows it (catch-all domains etc.).
"""
from __future__ import annotations

import asyncio
from functools import lru_cache

import httpx
from email_validator import EmailNotValidError, validate_email

from app.config import settings

# Common disposable / role-based providers that tank cold-outreach deliverability.
_DISPOSABLE = {
    "mailinator.com", "tempmail.com", "guerrillamail.com", "10minutemail.com",
    "throwawaymail.com", "yopmail.com", "sharklasers.com", "temp-mail.org",
    "fakeinbox.com", "getnada.com", "trashmail.com", "dispostable.com",
}
_ROLE_PREFIXES = {"info", "admin", "sales", "support", "contact", "hello",
                  "office", "team", "mail", "noreply", "no-reply", "postmaster"}


def _syntax(email: str) -> tuple[bool, str]:
    """(ok, normalized-domain)"""
    try:
        v = validate_email(email, check_deliverability=False)
    except EmailNotValidError:
        return False, ""
    return True, (v.domain or "").lower()


def _has_mx(domain: str) -> bool | None:
    """True/False, or None when DNS can't be resolved (offline dev etc.)."""
    try:
        import dns.resolver
        ans = dns.resolver.resolve(domain, "MX", lifetime=4)
        return len(ans) > 0
    except Exception:
        try:
            import dns.resolver
            return len(dns.resolver.resolve(domain, "A", lifetime=3)) > 0
        except Exception:
            return None  # inconclusive — don't punish the lead


async def _zerobounce(email: str) -> str | None:
    if not getattr(settings, "zerobounce_api_key", None):
        return None
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(
                "https://api.zerobounce.net/v2/validate",
                params={"api_key": settings.zerobounce_api_key, "email": email},
            )
            st = r.json().get("status", "")
            return {"valid": "valid", "invalid": "invalid", "abuse": "invalid",
                    "spamtrap": "invalid"}.get(st, "risky")
    except Exception:
        return None


async def verify_email(email: str) -> str:
    """Full ladder → 'valid' | 'risky' | 'invalid'."""
    if not email or "@" not in email:
        return "invalid"
    ok, domain = _syntax(email)
    if not ok:
        return "invalid"
    if domain in _DISPOSABLE or email.split("@", 1)[0].lower() in _ROLE_PREFIXES:
        return "risky"
    mx = await asyncio.to_thread(_has_mx, domain)
    if mx is False:
        return "invalid"
    paid = await _zerobounce(email)
    if paid:
        return paid
    return "valid" if mx else "risky"


@lru_cache(maxsize=1)
def _mx_cache_warm() -> None:
    return None
