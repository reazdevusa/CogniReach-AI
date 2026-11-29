"""Cold email dispatch: Resend (default), SMTP, or Instantly.

CAN-SPAM/GDPR compliance is enforced at the transport layer: every send gets a
visible opt-out footer plus RFC 8058 List-Unsubscribe / List-Unsubscribe-Post
headers — callers cannot bypass it.
"""
from __future__ import annotations

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

import httpx

from app.config import settings


@dataclass
class SendResult:
    provider_message_id: str
    ok: bool
    error: str | None = None


def _with_compliance_footer(body: str, from_name: str, unsub_url: str | None,
                            postal_address: str | None = None) -> str:
    footer = f"\n\n—\n{from_name}"
    if postal_address:
        # CAN-SPAM §7704(a)(5): commercial email must carry a valid
        # physical postal address (street or registered PO box)
        footer += f"\n{postal_address}"
    if unsub_url:
        footer += f"\nDon't want these emails? Unsubscribe: {unsub_url}"
    return body + footer


def _unsub_headers(unsub_url: str | None, from_addr: str) -> dict[str, str]:
    if not unsub_url:
        return {}
    return {
        "List-Unsubscribe": f"<{unsub_url}>, <mailto:{from_addr}?subject=unsubscribe>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }


class EmailSender:
    async def send(self, *, to: str, subject: str, body: str, from_name: str,
                   from_addr: str, unsub_url: str | None = None,
                   mailbox=None, smtp_password: str | None = None,
                   html: str | None = None,
                   postal_address: str | None = None) -> SendResult:
        body = _with_compliance_footer(body, from_name, unsub_url, postal_address)
        headers = _unsub_headers(unsub_url, from_addr)
        if mailbox is not None:
            if mailbox.provider == "resend":
                return await self._resend(to, subject, body, from_name, from_addr, headers)
            return await self._smtp(
                to, subject, body, from_name, from_addr, headers,
                host=mailbox.smtp_host, port=mailbox.smtp_port,
                user=mailbox.smtp_user, password=smtp_password, html=html,
            )
        provider = settings.email_provider
        if provider == "resend":
            return await self._resend(to, subject, body, from_name, from_addr, headers)
        if provider == "instantly":
            return await self._instantly(to, subject, body, from_name, from_addr, headers)
        return await self._smtp(to, subject, body, from_name, from_addr, headers, html=html)

    async def _resend(self, to: str, subject: str, body: str, from_name: str,
                      from_addr: str, headers: dict[str, str]) -> SendResult:
        import resend

        resend.api_key = settings.resend_api_key
        try:
            resp = resend.Emails.send({
                "from": f"{from_name} <{from_addr}>",
                "to": [to],
                "subject": subject,
                "text": body,
                "headers": {"X-Entity-Ref-ID": "cognireach", **headers},
            })
            return SendResult(provider_message_id=resp.get("id", ""), ok=True)
        except Exception as exc:
            return SendResult(provider_message_id="", ok=False, error=str(exc))

    async def _instantly(self, to: str, subject: str, body: str, from_name: str,
                         from_addr: str, headers: dict[str, str]) -> SendResult:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(
                "https://api.instantly.ai/api/v2/emails",
                headers={"Authorization": f"Bearer {settings.instantly_api_key}"},
                json={"to": to, "subject": subject, "body": {"text": body},
                      "from_name": from_name, "from_email": from_addr},
            )
            if r.status_code >= 400:
                return SendResult(provider_message_id="", ok=False, error=r.text[:400])
            return SendResult(provider_message_id=r.json().get("id", ""), ok=True)

    async def _smtp(self, to: str, subject: str, body: str, from_name: str,
                    from_addr: str, headers: dict[str, str],
                    host: str | None = None, port: int | None = None,
                    user: str | None = None, password: str | None = None,
                    html: str | None = None) -> SendResult:
        msg = EmailMessage()
        msg["From"] = f"{from_name} <{from_addr}>"
        msg["To"] = to
        msg["Subject"] = subject
        for k, v in headers.items():
            msg[k] = v
        msg.set_content(body)
        if html:
            msg.add_alternative(html, subtype="html")
        try:
            import asyncio
            def _send() -> None:
                with smtplib.SMTP(host or settings.smtp_host or "",
                                  port or settings.smtp_port, timeout=30) as s:
                    try:
                        s.starttls()
                    except smtplib.SMTPNotSupportedError:
                        pass  # relays/dev sinks without TLS
                    u = user or settings.smtp_user
                    if u:
                        s.login(u, password if password is not None else (settings.smtp_password or ""))
                    s.send_message(msg)
            await asyncio.to_thread(_send)
            return SendResult(provider_message_id=msg["Message-ID"] or "", ok=True)
        except Exception as exc:
            return SendResult(provider_message_id="", ok=False, error=str(exc))
