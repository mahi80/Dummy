"""Emailing the applicant their loan documents.

Uses SMTP, for example a Gmail account with an app password:

    AGRISIM_SMTP_USER=you@gmail.com
    AGRISIM_SMTP_PASSWORD=<16-character Google app password>
    AGRISIM_SMTP_HOST=smtp.gmail.com   (the default)
    AGRISIM_SMTP_PORT=587              (the default; STARTTLS)
    AGRISIM_MAIL_FROM=you@gmail.com    (defaults to the user)

Hosts that block SMTP (Render's free plan blocks ports 25, 465 and 587) can send
through Brevo's HTTPS API instead, from a sender address verified in Brevo:

    AGRISIM_BREVO_API_KEY=<key from Brevo, SMTP & API, API keys>
    AGRISIM_MAIL_FROM=you@gmail.com    (the verified sender)

With a Brevo key, Brevo is used. Without a key, or a user and password, nothing is
sent, and the case records that. A failure to send never stops a case: the documents
stay in the app either way.
"""

from __future__ import annotations

import asyncio
import base64
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

import httpx

from agrisim.config import Settings

BREVO_URL = "https://api.brevo.com/v3/smtp/email"


@dataclass(frozen=True)
class Sent:
    ok: bool
    detail: str


class Mailer:
    def __init__(self, settings: Settings) -> None:
        self.host = settings.smtp_host or "smtp.gmail.com"
        self.port = settings.smtp_port or 587
        self.user = settings.smtp_user
        self.password = settings.smtp_password
        self.sender = settings.mail_from or settings.smtp_user
        self.brevo_key = (settings.brevo_api_key or "").strip() or None

    @property
    def via(self) -> str | None:
        if self.brevo_key and self.sender:
            return "brevo"
        if self.user and self.password and self.sender:
            return "smtp"
        return None

    @property
    def ready(self) -> bool:
        return self.via is not None

    async def send(
        self, to: str, subject: str, body: str, attachments: list[tuple[str, bytes]]
    ) -> Sent:
        if not self.ready:
            return Sent(
                False,
                "no mail account is set up (AGRISIM_BREVO_API_KEY and AGRISIM_MAIL_FROM, "
                "or AGRISIM_SMTP_USER and AGRISIM_SMTP_PASSWORD)",
            )
        if self.via == "brevo":
            return await self._brevo(to, subject, body, attachments)
        message = EmailMessage()
        message["From"] = f"Agri & SME Lending (simulation) <{self.sender}>"
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        for name, data in attachments:
            message.add_attachment(data, maintype="application", subtype="pdf", filename=name)
        try:
            await asyncio.wait_for(asyncio.to_thread(self._deliver, message), timeout=30)
        except Exception as exc:  # the case goes on; the failure is on its record
            return Sent(False, f"{type(exc).__name__}: {str(exc)[:200]}")
        return Sent(True, f"sent to {to}")

    def _deliver(self, message: EmailMessage) -> None:
        context = ssl.create_default_context()
        if self.port == 465:
            with smtplib.SMTP_SSL(self.host, self.port, context=context, timeout=20) as smtp:
                smtp.login(self.user, self.password)
                smtp.send_message(message)
            return
        with smtplib.SMTP(self.host, self.port, timeout=20) as smtp:
            smtp.starttls(context=context)
            smtp.login(self.user, self.password)
            smtp.send_message(message)

    async def _brevo(
        self, to: str, subject: str, body: str, attachments: list[tuple[str, bytes]]
    ) -> Sent:
        payload = {
            "sender": {"name": "Agri & SME Lending (simulation)", "email": self.sender},
            "to": [{"email": to}],
            "subject": subject,
            "textContent": body,
        }
        if attachments:
            payload["attachment"] = [
                {"name": name, "content": base64.b64encode(data).decode()}
                for name, data in attachments
            ]
        key = self.brevo_key or ""
        if not key.isascii() or any(c.isspace() for c in key):
            return Sent(False, "AGRISIM_BREVO_API_KEY holds more than a key (spaces or other "
                        "characters): paste only the key, which starts xkeysib-")  # fmt: skip
        headers = {"api-key": key, "accept": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                reply = await client.post(BREVO_URL, json=payload, headers=headers)
        except Exception as exc:  # the case goes on; the failure is on its record
            return Sent(False, f"{type(exc).__name__}: {str(exc)[:200]}")
        if reply.status_code >= 300:
            return Sent(False, f"Brevo said {reply.status_code}: {reply.text[:200]}")
        return Sent(True, f"sent to {to} (Brevo)")
