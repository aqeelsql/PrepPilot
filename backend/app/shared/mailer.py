"""Outgoing transactional email over Gmail SMTP (an App Password, not the
account password — see config.py). Stdlib only, no new dependency."""

import smtplib
from email.message import EmailMessage

from ..config import settings
from .errors import ServiceUnavailableError

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587


def send_email(to: str, subject: str, html: str) -> None:
    if not settings.SMTP_EMAIL or not settings.SMTP_APP_PASSWORD:
        raise ServiceUnavailableError("Email sending is not configured.")

    message = EmailMessage()
    message["From"] = settings.SMTP_EMAIL
    message["To"] = to
    message["Subject"] = subject
    message.set_content("This email requires an HTML-capable client.")
    message.add_alternative(html, subtype="html")

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
        server.starttls()
        server.login(settings.SMTP_EMAIL, settings.SMTP_APP_PASSWORD)
        server.send_message(message)
