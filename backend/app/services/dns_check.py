"""Sender-domain health check — MX / SPF / DKIM / DMARC via DNS.

The Settings UI calls this to give tenants a pass/fail checklist before they
start burning their domain reputation.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field


@dataclass
class DnsCheck:
    domain: str
    mx: bool = False
    spf: bool = False
    dkim: bool = False
    dmarc: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def healthy(self) -> bool:
        return self.mx and self.spf and self.dkim and self.dmarc


def _resolve(name: str, rtype: str) -> list[str]:
    try:
        import dns.resolver
        return [r.to_text() for r in dns.resolver.resolve(name, rtype, lifetime=5)]
    except Exception:
        return []


def _check(domain: str, dkim_selector: str) -> DnsCheck:
    out = DnsCheck(domain=domain)

    out.mx = bool(_resolve(domain, "MX"))
    if not out.mx:
        out.notes.append("No MX records — domain cannot receive mail.")

    txts = _resolve(domain, "TXT")
    out.spf = any("v=spf1" in t for t in txts)
    if not out.spf:
        out.notes.append("Missing SPF TXT record (v=spf1 …).")

    dkim_name = f"{dkim_selector}._domainkey.{domain}"
    dkim_txts = _resolve(dkim_name, "TXT")
    out.dkim = any("v=DKIM1" in t or "k=" in t for t in dkim_txts)
    if not out.dkim:
        out.notes.append(
            f"DKIM not found at {dkim_name} — check your provider's selector "
            "(resend, google, s1, default…)."
        )

    dmarc_txts = _resolve(f"_dmarc.{domain}", "TXT")
    out.dmarc = any("v=DMARC1" in t for t in dmarc_txts)
    if not out.dmarc:
        out.notes.append("Missing DMARC record at _dmarc." + domain + ".")

    return out


async def check_domain(domain: str, dkim_selector: str = "resend") -> DnsCheck:
    return await asyncio.to_thread(_check, domain, dkim_selector)
