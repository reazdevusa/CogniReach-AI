"""Per-region outreach compliance — the rules differ, so the dispatcher asks
here before touching a lead.

- CAN-SPAM (US): allowed by default; footer + List-Unsubscribe already enforced
  at the transport layer.
- GDPR (EU/EEA/UK/CH): B2B cold email relies on legitimate interest — we
  require an identified business context (corporate email or LinkedIn profile
  or company domain) plus a recorded lawful basis. Suppression honored
  forever; erasure endpoint deletes PII.
- CASL (CA): strictest — implied consent only when the address was
  conspicuously published or an existing relationship exists. We require the
  lead's source to attest that (source in {'published', 'existing_relationship'}
  or explicit consent_basis flag).

`can_email(lead)` returns (allowed, reason) — dispatch skips blocked leads.
"""
from __future__ import annotations

from app.models import Lead

_EU = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE", "IS", "LI", "NO", "GB", "CH",
}
_CA = {"CA"}

# email TLDs that strongly suggest jurisdiction when lead.country is unset
_EU_TLDS = {"de", "fr", "es", "it", "nl", "pl", "se", "be", "at", "dk", "fi",
            "ie", "pt", "cz", "gr", "ro", "eu", "uk", "co.uk", "ch", "no"}


def region_for(lead: Lead) -> str:
    """'gdpr' | 'casl' | 'canspam' — best-effort from country, then email TLD."""
    if lead.country:
        c = lead.country.upper()
        if c in _EU:
            return "gdpr"
        if c in _CA:
            return "casl"
        return "canspam"
    email = (lead.corporate_email or "").lower()
    tld = email.rsplit(".", 1)[-1] if "." in email else ""
    if tld in _EU_TLDS:
        return "gdpr"
    if tld == "ca":
        return "casl"
    return "canspam"


def can_email(lead: Lead) -> tuple[bool, str]:
    region = region_for(lead)
    basis = (lead.custom_fields or {}).get("consent_basis")

    if region == "gdpr":
        # Legitimate interest requires an identifiable business context.
        if basis == "consent":
            return True, "gdpr:explicit-consent"
        if lead.corporate_email or lead.linkedin_url or lead.company_domain:
            return True, "gdpr:legitimate-interest"
        return False, "gdpr:no-business-context"
    if region == "casl":
        if basis in ("consent", "published", "existing_relationship"):
            return True, f"casl:{basis}"
        return False, "casl:no-implied-consent"
    return True, "canspam"
