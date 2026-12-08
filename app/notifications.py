"""Best-effort email notifications for donation and request events.

Notifications never change the outcome of the workflow that triggers them:
composition and delivery errors are logged without recipient addresses or
message bodies, and the API response is allowed to continue.
"""

from __future__ import annotations

import html
from decimal import Decimal
from functools import wraps
from typing import Any, Callable, Iterable, TypeVar

from flask import current_app

from .mail import send_email
from .models import Donation, FoodRequest, User

_ReturnType = TypeVar("_ReturnType")


def _guard(event: str) -> Callable[[Callable[..., _ReturnType]], Callable[..., _ReturnType]]:
    """Return a decorator that keeps notification bugs out of API responses."""

    def decorator(function: Callable[..., _ReturnType]) -> Callable[..., _ReturnType]:
        @wraps(function)
        def wrapper(*args: Any, **kwargs: Any) -> _ReturnType:
            try:
                return function(*args, **kwargs)
            except Exception as error:  # pragma: no cover - safety net
                current_app.logger.warning(
                    "Notification composition failed | event=%s | error=%s",
                    event,
                    error.__class__.__name__,
                )
                return 0  # type: ignore[return-value]

        return wrapper

    return decorator


def _quantity_label(donation: Donation) -> str:
    quantity = donation.quantity
    if isinstance(quantity, Decimal) and quantity == quantity.to_integral_value():
        quantity = quantity.to_integral_value()
    return f"{quantity} {donation.unit}"


def _pickup_date(donation: Donation) -> str:
    return donation.prep_date.strftime("%d %b %Y")


def _time_label(value) -> str:
    return value.strftime("%H:%M")


def _base_url() -> str:
    return str(current_app.config.get("APP_BASE_URL") or "").rstrip("/")


def _render_text(
    greeting: str,
    paragraphs: Iterable[str],
    details: Iterable[tuple[str, str]],
    footer: str,
) -> str:
    lines = [greeting, ""]
    for paragraph in paragraphs:
        lines.extend([paragraph, ""])
    for label, value in details:
        lines.append(f"{label}: {value}")
    if details:
        lines.append("")
    link = _base_url()
    if link:
        lines.extend([f"Open FoodBridge: {link}", ""])
    lines.append(footer)
    return "\n".join(lines).strip() + "\n"


def _render_html(
    title: str,
    greeting: str,
    paragraphs: Iterable[str],
    details: Iterable[tuple[str, str]],
    footer: str,
) -> str:
    safe_title = html.escape(title)
    safe_greeting = html.escape(greeting)
    paragraph_html = "".join(
        f'<p style="margin:0 0 12px;">{html.escape(paragraph)}</p>'
        for paragraph in paragraphs
    )
    detail_rows = "".join(
        (
            '<tr>'
            f'<td style="padding:7px 14px 7px 0;color:#8a7a66;'
            f'vertical-align:top;white-space:nowrap;">{html.escape(label)}</td>'
            f'<td style="padding:7px 0;color:#2b2117;">{html.escape(value)}</td>'
            "</tr>"
        )
        for label, value in details
    )
    details_html = (
        f'<table role="presentation" cellpadding="0" cellspacing="0" '
        f'style="width:100%;margin:6px 0 20px;font-size:14px;'
        f'border-top:1px solid #eadcc2;border-bottom:1px solid #eadcc2;">'
        f"{detail_rows}</table>"
        if detail_rows
        else ""
    )
    link = _base_url()
    button = (
        f'<p style="margin:0 0 20px;text-align:center;">'
        f'<a href="{html.escape(link, quote=True)}" '
        f'style="display:inline-block;padding:12px 22px;border-radius:999px;'
        f'background:#5b6b4f;color:#fffaf0;text-decoration:none;'
        f'font-family:Arial,sans-serif;font-size:13px;letter-spacing:0.04em;">'
        f"Open FoodBridge</a></p>"
        if link
        else ""
    )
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
                {paragraph_html}
                {details_html}
                {button}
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


def _recipients(users: Iterable[User | None]) -> list[User]:
    seen: set[int] = set()
    recipients: list[User] = []
    for user in users:
        if user is None or not user.email or not user.is_active:
            continue
        if user.id in seen:
            continue
        seen.add(user.id)
        recipients.append(user)
    return recipients


def _deliver(
    event: str,
    users: Iterable[User | None],
    subject: str,
    title: str,
    paragraphs: Iterable[str],
    details: Iterable[tuple[str, str]],
    footer: str,
) -> int:
    if not current_app.config.get("EMAIL_NOTIFICATIONS_ENABLED", True):
        return 0

    paragraph_list = list(paragraphs)
    detail_list = list(details)
    delivered = 0
    for user in _recipients(users):
        greeting = f"Hello {user.full_name},"
        text = _render_text(greeting, paragraph_list, detail_list, footer)
        html_body = _render_html(
            title, greeting, paragraph_list, detail_list, footer
        )
        try:
            send_email(user.email, subject, text, html_body)
        except Exception as error:
            current_app.logger.warning(
                "Notification email delivery failed "
                "| event=%s | user_id=%s | error=%s",
                event,
                user.id,
                error.__class__.__name__,
            )
            continue
        delivered += 1
    return delivered


def _donation_details(donation: Donation) -> list[tuple[str, str]]:
    return [
        ("Donation", donation.id),
        ("Food", donation.food_name),
        ("Quantity", _quantity_label(donation)),
        ("Pickup location", donation.pickup_location),
        ("Pickup date", _pickup_date(donation)),
        ("Pickup from", _time_label(donation.prep_time)),
        ("Best before", _time_label(donation.expiry_time)),
    ]


def _request_details(food_request: FoodRequest) -> list[tuple[str, str]]:
    donation = food_request.donation
    details = [
        ("Request", food_request.id),
        ("NGO", food_request.ngo.name),
    ]
    details.extend(_donation_details(donation))
    return details


@_guard("donation_created")
def notify_donation_created(donation: Donation) -> int:
    """Send the donor a receipt for a newly published donation."""

    return _deliver(
        "donation_created",
        [donation.created_by],
        f"Your FoodBridge donation {donation.id} is live",
        "Donation published",
        [
            "Your surplus food listing is now visible to FoodBridge NGO "
            "partners.",
            "You will receive another email when an NGO requests it.",
        ],
        _donation_details(donation),
        "Sign in to manage this listing or update its details.",
    )


@_guard("request_created")
def notify_request_created(food_request: FoodRequest) -> int:
    """Tell the donor that an NGO has requested their donation."""

    donation = food_request.donation
    details = _request_details(food_request)
    if food_request.note:
        details.append(("NGO note", food_request.note))
    return _deliver(
        "request_created",
        [donation.created_by],
        f"New FoodBridge request {food_request.id} for {donation.food_name}",
        "New food request",
        [
            "A FoodBridge NGO partner has requested your donation.",
            "Sign in to review the request and approve or reject it.",
        ],
        details,
        "Approving a request reserves the donation for that NGO.",
    )


@_guard("request_approved")
def notify_request_approved(food_request: FoodRequest) -> int:
    """Notify the assigned NGO and the donor about an approval."""

    donation = food_request.donation
    return _deliver(
        "request_approved",
        [food_request.ngo.user, donation.created_by],
        f"FoodBridge request {food_request.id} approved",
        "Request approved",
        [
            "The request below has been approved and the donation is now "
            "reserved for pickup.",
            "Please coordinate the handover using the details in FoodBridge.",
        ],
        _request_details(food_request),
        "Sign in to view contact details and mark the donation collected "
        "after pickup.",
    )


@_guard("request_rejected")
def notify_request_rejected(
    food_request: FoodRequest, *, superseded: bool = False
) -> int:
    """Notify an NGO that its request was rejected or closed."""

    if superseded:
        subject = f"FoodBridge request {food_request.id} closed"
        title = "Request closed"
        paragraphs = [
            "Another request for this donation was approved first, so this "
            "pending request was closed.",
            "The donation is no longer available.",
        ]
        footer = "Browse FoodBridge for other available surplus food."
    else:
        subject = f"FoodBridge request {food_request.id} not approved"
        title = "Request not approved"
        paragraphs = [
            "Your request was not approved for this donation.",
            "The donation remains available to other NGO partners.",
        ]
        footer = "Browse FoodBridge for other available surplus food."

    return _deliver(
        "request_rejected",
        [food_request.ngo.user],
        subject,
        title,
        paragraphs,
        _request_details(food_request),
        footer,
    )


@_guard("request_collected")
def notify_request_collected(food_request: FoodRequest) -> int:
    """Send a collection receipt to the NGO and the donor."""

    donation = food_request.donation
    collected_at = (
        donation.completed_at.strftime("%d %b %Y %H:%M UTC")
        if donation.completed_at
        else "just now"
    )
    details = _request_details(food_request)
    details.append(("Collected", collected_at))
    return _deliver(
        "request_collected",
        [food_request.ngo.user, donation.created_by],
        f"FoodBridge collection receipt for {food_request.id}",
        "Food collected",
        [
            "This food request is complete. Thank you for helping rescue "
            "surplus food.",
            "A collection certificate is available in FoodBridge.",
        ],
        details,
        "Keep this email as a record of the completed collection.",
    )


@_guard("donation_collected")
def notify_donation_collected(
    donation: Donation, food_requests: Iterable[FoodRequest] = ()
) -> int:
    """Send a collection receipt for the direct donation workflow."""

    request_list = list(food_requests)
    ngo_users = [request.ngo.user for request in request_list]
    if donation.ngo is not None:
        ngo_users.append(donation.ngo.user)

    collected_at = (
        donation.completed_at.strftime("%d %b %Y %H:%M UTC")
        if donation.completed_at
        else "just now"
    )
    details = _donation_details(donation)
    details.append(("Collected", collected_at))
    if request_list:
        details.append(
            ("Request", ", ".join(item.id for item in request_list))
        )
    if donation.ngo is not None:
        details.append(("NGO", donation.ngo.name))

    return _deliver(
        "donation_collected",
        [donation.created_by, *ngo_users],
        f"FoodBridge donation {donation.id} collected",
        "Donation collected",
        [
            "Your donation has been marked collected. Thank you for helping "
            "rescue surplus food.",
            "A collection certificate is available in FoodBridge.",
        ],
        details,
        "Keep this email as a record of the completed collection.",
    )
