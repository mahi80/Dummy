"""Emailing the applicant their loan documents.

Uses SMTP, for example a Gmail account with an app password:

    AGRISIM_SMTP_USER=you@gmail.com
    AGRISIM_SMTP_PASSWORD=<16-character Google app password>
    AGRISIM_SMTP_HOST=smtp.gmail.com   (the default)
    AGRISIM_SMTP_PORT=587              (the default; STARTTLS)
    AGRISIM_MAIL_FROM=you@gmail.com    (defaults to the user)

Without a user and password nothing is sent, and the case records that. A failure
to send never stops a case: the documents stay in the app either way.
"""

from __future__ import annotations

import asyncio
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

from agrisim.config import Settings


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

    @property
    def ready(self) -> bool:
        return bool(self.user and self.password and self.sender)

    async def send(
        self, to: str, subject: str, body: str, attachments: list[tuple[str, bytes]]
    ) -> Sent:
        if not self.ready:
            return Sent(
                False, "no mail account is set up (AGRISIM_SMTP_USER and AGRISIM_SMTP_PASSWORD)"
            )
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
