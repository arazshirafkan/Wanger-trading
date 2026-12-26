"""Outgoing email over SMTP. Works with any provider; nothing is sent until a host is configured."""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

from backend.core.config import get_settings


def send(to: str, subject: str, body: str) -> None:
    """Send one plain-text message. Errors propagate, so the calling job is retried and reported."""
    s = get_settings()
    if not s.email_enabled or not s.smtp_host or not s.smtp_from:
        raise RuntimeError("email is not configured")
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = s.smtp_from, to, subject
    message.set_content(body)
    context = ssl.create_default_context()
    connection = (
        smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20, context=context)
        if s.smtp_security == "tls"
        else smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)
    )
    with connection as smtp:
        if s.smtp_security == "starttls":
            smtp.starttls(context=context)
        if s.smtp_username and s.smtp_password:
            smtp.login(s.smtp_username, s.smtp_password.get_secret_value())
        smtp.send_message(message)
