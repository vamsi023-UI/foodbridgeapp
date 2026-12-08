"""Transactional email delivery with a safe local development outbox."""

from __future__ import annotations

import secrets
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

from flask import current_app

from .models.base import utcnow


class MailDeliveryError(RuntimeError):
    """Raised when an email could not be handed to the delivery service."""


def _outbox_directory() -> Path:
    configured = current_app.config.get("MAIL_OUTBOX_DIR")
    base = Path(configured) if configured else Path(current_app.instance_path) / "outbox"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _store_outbox_message(message: EmailMessage) -> None:
    """Write a suppressed message to disk without putting tokens in logs."""

    if current_app.config.get("TESTING"):
        plain_part = message.get_body(preferencelist=("plain",))
        html_part = message.get_body(preferencelist=("html",))
        current_app.extensions.setdefault("foodbridge_mail_outbox", []).append(
            {
                "to": message["To"],
                "subject": message["Subject"],
                "text": plain_part.get_content() if plain_part else "",
                "html": html_part.get_content() if html_part else "",
            }
        )
        return

    timestamp = utcnow().strftime("%Y%m%d-%H%M%S")
    path = _outbox_directory() / f"{timestamp}-{secrets.token_hex(6)}.eml"
    path.write_bytes(message.as_bytes())


def _smtp_send(message: EmailMessage) -> None:
    host = str(current_app.config.get("SMTP_HOST") or "").strip()
    if not host:
        raise MailDeliveryError("SMTP_HOST is not configured.")

    port = int(current_app.config.get("SMTP_PORT") or 587)
    username = current_app.config.get("SMTP_USERNAME")
    password = current_app.config.get("SMTP_PASSWORD")
    use_ssl = bool(current_app.config.get("SMTP_USE_SSL"))
    use_tls = bool(current_app.config.get("SMTP_USE_TLS")) and not use_ssl
    context = ssl.create_default_context()

    try:
        if use_ssl:
            client = smtplib.SMTP_SSL(
                host, port, timeout=15, context=context
            )
        else:
            client = smtplib.SMTP(host, port, timeout=15)
        with client:
            client.ehlo()
            if use_tls:
                client.starttls(context=context)
                client.ehlo()
            if username:
                client.login(str(username), str(password or ""))
            client.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        raise MailDeliveryError("SMTP delivery failed.") from error


def send_email(
    to: str,
    subject: str,
    text: str,
    html: str | None = None,
) -> None:
    """Send one transactional message or write it to the dev outbox."""

    from_email = str(
        current_app.config.get("MAIL_FROM") or "no-reply@foodbridge.local"
    )
    from_name = str(current_app.config.get("MAIL_FROM_NAME") or "FoodBridge")

    message = EmailMessage()
    message["From"] = formataddr((from_name, from_email))
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    if html:
        message.add_alternative(html, subtype="html")

    if current_app.config.get("MAIL_SUPPRESS_SEND", True):
        _store_outbox_message(message)
        return

    _smtp_send(message)
    current_app.logger.info("Transactional email delivered | subject=%s", subject)
