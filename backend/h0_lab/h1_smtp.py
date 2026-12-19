"""H1 SMTP OTP transport adapter (not configured for live use).

Transport performs verified TLS (STARTTLS or SMTPS). No external mail calls are
made by H1 tests; the fake transport verifies the protocol.
"""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from typing import Callable


class SmtpOtpSender:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        from_email: str,
        from_name: str = "ECCOMI HUB",
        smtp_factory: Callable = smtplib.SMTP,
        smtps_factory: Callable = smtplib.SMTP_SSL,
    ):
        if not host or port not in (465, 587):
            raise ValueError("SMTP must use TLS-capable 465 or 587")
        if not username or not password or not from_email or "\n" in from_email:
            raise ValueError("SMTP credentials and sender are required")
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.from_email = from_email
        self.from_name = from_name
        self.smtp_factory = smtp_factory
        self.smtps_factory = smtps_factory

    def send_code(self, email: str, code: str) -> None:
        # H1 is synthetic-only; real addresses cannot be sent by mistake.
        if not email.endswith(".invalid") or len(code) != 6 or not code.isdigit():
            raise ValueError("H1 mail transport accepts only synthetic OTPs")
        message = EmailMessage()
        message["Subject"] = "ECCOMI HUB — codice di accesso"
        message["From"] = formataddr((self.from_name, self.from_email))
        message["To"] = email
        message["Auto-Submitted"] = "auto-generated"
        message.set_content(
            "Il tuo codice ECCOMI HUB è: " + code + "\n"
            "Scade dopo 10 minuti. Se non hai richiesto l'accesso, ignora questo messaggio.\n"
        )
        context = ssl.create_default_context()
        if self.port == 465:
            with self.smtps_factory(
                self.host, self.port, timeout=8, context=context
            ) as smtp:
                smtp.login(self.username, self.password)
                smtp.send_message(message)
        else:
            with self.smtp_factory(self.host, self.port, timeout=8) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(self.username, self.password)
                smtp.send_message(message)
