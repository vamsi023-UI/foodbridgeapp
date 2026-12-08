"""Verification and password-reset email composition."""

from __future__ import annotations

import html
from urllib.parse import quote

from flask import current_app

from ..extensions import db
from ..mail import MailDeliveryError, send_email
from ..models import EMAIL_VERIFICATION_PURPOSE, PASSWORD_RESET_PURPOSE, User
from ..security.tokens import issue_token


def _expiry_label(seconds: int) -> str:
    if seconds % 86400 == 0:
        days = seconds // 86400
        return f"{days} day" + ("" if days == 1 else "s")
    if seconds % 3600 == 0:
        hours = seconds // 3600
        return f"{hours} hour" + ("" if hours == 1 else "s")
    minutes = max(1, seconds // 60)
    return f"{minutes} minute" + ("" if minutes == 1 else "s")


def _action_link(fragment_name: str, token: str) -> str:
    base = str(current_app.config.get("APP_BASE_URL") or "").rstrip("/")
    return f"{base}/#{fragment_name}={quote(token, safe='')}"


def _shell(
    title: str,
    greeting: str,
    intro: str,
    action_label: str,
    link: str,
    expiry: str,
    footer: str,
) -> str:
    safe_title = html.escape(title)
    safe_greeting = html.escape(greeting)
    safe_intro = html.escape(intro)
    safe_label = html.escape(action_label)
    safe_link = html.escape(link, quote=True)
    safe_expiry = html.escape(expiry)
    safe_footer = html.escape(footer)
    return f"""<!doctype html>
<html lang="en">
  <body style="margin:0;padding:0;background:#f3ead8;color:#2b2117;font-family:Georgia,'Times New Roman',serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3ead8;padding:28px 12px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#fffaf0;border:1px solid #ddc79a;border-radius:18px;padding:32px 30px;">
            <tr>
              <td style="text-align:center;padding-bottom:18px;">
                <div style="font-size:11px;letter-spacing:0.22em;text-transform:uppercase;color:#84977a;">FoodBridge</div>
                <h1 style="margin:10px 0 0;font-size:26px;line-height:1.25;font-weight:normal;color:#2b2117;">{safe_title}</h1>
              </td>
            </tr>
            <tr>
              <td style="font-size:15px;line-height:1.65;color:#5b4c3c;">
                <p style="margin:0 0 12px;">{safe_greeting}</p>
                <p style="margin:0 0 20px;">{safe_intro}</p>
                <p style="margin:0 0 24px;text-align:center;">
                  <a href="{safe_link}" style="display:inline-block;padding:12px 22px;border-radius:999px;background:#5b6b4f;color:#fffaf0;text-decoration:none;font-family:Arial,sans-serif;font-size:13px;letter-spacing:0.04em;">{safe_label}</a>
                </p>
                <p style="margin:0 0 8px;font-size:12px;color:#8a7a66;">This link expires in {safe_expiry}.</p>
                <p style="margin:0;font-size:12px;color:#8a7a66;word-break:break-all;">If the button does not work, open this link:<br />{safe_link}</p>
              </td>
            </tr>
            <tr>
              <td style="padding-top:22px;border-top:1px solid #eadcc2;font-size:12px;line-height:1.55;color:#8a7a66;">
                {safe_footer}
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""


def _deliver(
    user: User,
    subject: str,
    text: str,
    html_body: str,
    log_label: str,
) -> bool:
    try:
        send_email(user.email, subject, text, html_body)
    except (MailDeliveryError, OSError, ValueError) as error:
        current_app.logger.warning(
            "%s email delivery failed | user_id=%s | error=%s",
            log_label,
            user.id,
            error.__class__.__name__,
        )
        return False
    return True


def send_verification_email(
    user: User, requested_ip: str | None = None
) -> bool:
    """Create and deliver an email-verification link."""

    ttl = int(
        current_app.config.get("EMAIL_VERIFICATION_TOKEN_TTL_SECONDS", 86400)
    )
    token, _record = issue_token(
        user.id,
        EMAIL_VERIFICATION_PURPOSE,
        ttl,
        requested_ip=requested_ip,
    )
    db.session.commit()

    link = _action_link("verify", token)
    expiry = _expiry_label(ttl)
    subject = "Verify your FoodBridge email"
    greeting = f"Hello {user.full_name},"
    intro = (
        "Welcome to FoodBridge. Confirm this email address to secure your "
        "account and make password recovery possible."
    )
    footer = (
        "If you did not create this account, you can ignore this message. "
        "No one can sign in to your account from this email."
    )
    text = (
        f"{greeting}\n\n{intro}\n\nVerify your email:\n{link}\n\n"
        f"This link expires in {expiry}.\n\n{footer}\n"
    )
    html_body = _shell(
        "Verify your email",
        greeting,
        intro,
        "Verify email",
        link,
        expiry,
        footer,
    )
    return _deliver(
        user,
        subject,
        text,
        html_body,
        "Verification",
    )


def send_password_reset_email(
    user: User, requested_ip: str | None = None
) -> bool:
    """Create and deliver a password-reset link."""

    ttl = int(current_app.config.get("PASSWORD_RESET_TOKEN_TTL_SECONDS", 3600))
    token, _record = issue_token(
        user.id,
        PASSWORD_RESET_PURPOSE,
        ttl,
        requested_ip=requested_ip,
    )
    db.session.commit()

    link = _action_link("reset", token)
    expiry = _expiry_label(ttl)
    subject = "Reset your FoodBridge password"
    greeting = f"Hello {user.full_name},"
    intro = (
        "A password reset was requested for your FoodBridge account. "
        "Choose a new password using the button below."
    )
    footer = (
        "If you did not request this, you can ignore this message. "
        "Your current password will remain unchanged."
    )
    text = (
        f"{greeting}\n\n{intro}\n\nChoose a new password:\n{link}\n\n"
        f"This link expires in {expiry}.\n\n{footer}\n"
    )
    html_body = _shell(
        "Reset your password",
        greeting,
        intro,
        "Choose a new password",
        link,
        expiry,
        footer,
    )
    return _deliver(
        user,
        subject,
        text,
        html_body,
        "Password reset",
    )
