"""Shared validation, serialization, and permission helpers for the API."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from flask import g, request
from flask_login import current_user
from sqlalchemy import select

from ...extensions import db
from ...media import build_media_url
from ...models import Donation, FoodRequest, Ngo, Volunteer
from ...models.enums import DONATION_CATEGORIES

DONATION_UNITS: tuple[str, ...] = (
    "Servings",
    "kg",
    "Packs",
    "Litres",
    "Boxes",
    "Dozens",
)
VOLUNTEER_ROLES: tuple[str, ...] = (
    "Delivery rider",
    "Van driver",
    "Sorting & packing",
    "Pickup coordinator",
)
VOLUNTEER_AVAILABILITIES: tuple[str, ...] = (
    "Weekdays",
    "Weekends",
    "Anytime",
    "Evenings",
)

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_LINKED_NGO_UNSET = object()


class ApiError(Exception):
    """A structured API error returned through the shared error envelope."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields


def get_json_object() -> dict[str, Any]:
    """Read a JSON object from the current request."""

    if not request.is_json:
        raise ApiError(
            415,
            "UNSUPPORTED_MEDIA_TYPE",
            "Content-Type must be application/json.",
        )
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ApiError(
            400,
            "INVALID_JSON",
            "Request body must be a JSON object.",
        )
    return payload


def require_authenticated():
    """Return the signed-in user or raise a consistent 401 error."""

    if not current_user.is_authenticated:
        raise ApiError(401, "UNAUTHORIZED", "Authentication required.")
    return current_user


def is_admin() -> bool:
    return (
        current_user.is_authenticated and current_user.role == "admin"
    )


def ensure_admin() -> None:
    require_authenticated()
    if not is_admin():
        raise ApiError(
            403,
            "FORBIDDEN",
            "Only an administrator can perform this action.",
        )


def linked_ngo_id() -> str | None:
    """Return the NGO linked to the signed-in account, cached per request."""

    if not current_user.is_authenticated:
        return None
    cached = getattr(g, "_foodbridge_linked_ngo_id", _LINKED_NGO_UNSET)
    if cached is not _LINKED_NGO_UNSET:
        return cached
    value = db.session.scalar(
        select(Ngo.id).where(Ngo.user_id == current_user.id)
    )
    g._foodbridge_linked_ngo_id = value
    return value


def can_manage_donation(donation: Donation) -> bool:
    if not current_user.is_authenticated:
        return False
    if is_admin():
        return True
    return donation.created_by_id == current_user.id


def can_view_donation_contact(donation: Donation) -> bool:
    if not current_user.is_authenticated:
        return False
    if is_admin() or donation.created_by_id == current_user.id:
        return True
    return (
        current_user.role == "ngo"
        and donation.ngo_id is not None
        and linked_ngo_id() == donation.ngo_id
    )


def can_collect_donation(donation: Donation) -> bool:
    if not current_user.is_authenticated:
        return False
    if is_admin() or donation.created_by_id == current_user.id:
        return True
    return (
        current_user.role == "ngo"
        and donation.ngo_id is not None
        and linked_ngo_id() == donation.ngo_id
    )


def can_approve_request(food_request: FoodRequest) -> bool:
    if not current_user.is_authenticated:
        return False
    if is_admin():
        return True
    donation = food_request.donation
    return donation is not None and donation.created_by_id == current_user.id


def can_collect_request(food_request: FoodRequest) -> bool:
    if not current_user.is_authenticated:
        return False
    if is_admin():
        return True
    donation = food_request.donation
    if donation is not None and donation.created_by_id == current_user.id:
        return True
    return (
        current_user.role == "ngo"
        and linked_ngo_id() == food_request.ngo_id
    )


def can_manage_ngo(ngo: Ngo) -> bool:
    if not current_user.is_authenticated:
        return False
    return is_admin() or ngo.user_id == current_user.id


def can_request_for_ngo(ngo_id: str) -> bool:
    if not current_user.is_authenticated:
        return False
    if is_admin():
        return True
    return (
        current_user.role == "ngo"
        and linked_ngo_id() == ngo_id
    )


def can_manage_volunteer(volunteer: Volunteer) -> bool:
    if not current_user.is_authenticated:
        return False
    return is_admin() or volunteer.user_id == current_user.id


def _number(value: Any) -> Any:
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    return value


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def serialize_donation(donation: Donation) -> dict[str, Any]:
    can_manage = can_manage_donation(donation)
    data: dict[str, Any] = {
        "id": donation.id,
        "food_name": donation.food_name,
        "donor_name": donation.donor_name,
        "category": donation.category,
        "quantity": _number(donation.quantity),
        "unit": donation.unit,
        "prep_date": _iso(donation.prep_date),
        "prep_time": (
            donation.prep_time.strftime("%H:%M")
            if donation.prep_time
            else None
        ),
        "expiry_time": (
            donation.expiry_time.strftime("%H:%M")
            if donation.expiry_time
            else None
        ),
        "pickup_location": donation.pickup_location,
        "description": donation.description,
        "image_url": build_media_url(donation.image_key),
        "image_updated_at": _iso(donation.image_updated_at),
        "status": donation.status,
        "completed_at": _iso(donation.completed_at),
        "ngo_id": donation.ngo_id,
        "latitude": donation.latitude,
        "longitude": donation.longitude,
        "created_at": _iso(donation.created_at),
        "updated_at": _iso(donation.updated_at),
        "permissions": {
            "edit": can_manage,
            "delete": can_manage,
            "collect": (
                donation.status == "Reserved"
                and can_collect_donation(donation)
            ),
            "request": (
                donation.status == "Available"
                and (
                    is_admin()
                    or (
                        current_user.is_authenticated
                        and current_user.role == "ngo"
                        and linked_ngo_id() is not None
                    )
                )
            ),
            "certificate": donation.status == "Collected",
            "manage_requests": can_manage,
            "manage_photo": can_manage,
        },
    }
    if can_view_donation_contact(donation):
        data["contact_number"] = donation.contact_number
    return data


def serialize_request(food_request: FoodRequest) -> dict[str, Any]:
    return {
        "id": food_request.id,
        "donation_id": food_request.donation_id,
        "ngo_id": food_request.ngo_id,
        "status": food_request.status,
        "note": food_request.note,
        "created_at": _iso(food_request.created_at),
        "updated_at": _iso(food_request.updated_at),
        "permissions": {
            "approve": (
                food_request.status == "Pending"
                and can_approve_request(food_request)
            ),
            "reject": (
                food_request.status == "Pending"
                and can_approve_request(food_request)
            ),
            "collect": (
                food_request.status == "Approved"
                and can_collect_request(food_request)
            ),
        },
    }


def serialize_ngo(ngo: Ngo) -> dict[str, Any]:
    return {
        "id": ngo.id,
        "name": ngo.name,
        "short_name": ngo.short_name,
        "area": ngo.area,
        "focus": ngo.focus,
        "needs": list(ngo.needs or []),
        "latitude": ngo.latitude,
        "longitude": ngo.longitude,
        "response_time": ngo.response_time,
        "tone": ngo.tone,
        "permissions": {
            "manage": can_manage_ngo(ngo),
            "connect": is_admin(),
            "disconnect": is_admin(),
            "request": can_request_for_ngo(ngo.id),
        },
    }


def serialize_connection(connection) -> dict[str, Any]:
    return {
        "ngo_id": connection.ngo_id,
        "connected_at": _iso(connection.connected_at),
    }


def serialize_volunteer(volunteer: Volunteer) -> dict[str, Any]:
    can_manage = can_manage_volunteer(volunteer)
    data: dict[str, Any] = {
        "id": volunteer.id,
        "name": volunteer.name,
        "area": volunteer.area,
        "role": volunteer.role,
        "availability": volunteer.availability,
        "active": volunteer.active,
        "deliveries": volunteer.deliveries,
        "joined_at": _iso(volunteer.joined_at),
        "created_at": _iso(volunteer.created_at),
        "updated_at": _iso(volunteer.updated_at),
        "permissions": {
            "manage": can_manage,
            "toggle": can_manage,
        },
    }
    if can_manage:
        data["phone"] = volunteer.phone
    return data


def _string_field(
    payload: dict[str, Any],
    key: str,
    label: str,
    fields: dict[str, str],
    *,
    required: bool,
    min_length: int = 1,
    max_length: int,
    allow_control: bool = False,
) -> str | None:
    if key not in payload:
        if required:
            fields[key] = f"{label} is required."
        return None
    value = payload[key]
    if value is None:
        if required:
            fields[key] = f"{label} is required."
        return None
    if not isinstance(value, str):
        fields[key] = f"{label} must be a string."
        return None
    text = value.strip()
    if len(text) < min_length:
        fields[key] = f"{label} is required."
        return None
    if len(text) > max_length:
        fields[key] = f"{label} must be at most {max_length} characters."
        return None
    if not allow_control and _CONTROL_CHARS.search(text):
        fields[key] = f"{label} must not contain control characters."
        return None
    return text


def validate_donation(
    payload: dict[str, Any], *, partial: bool = False
) -> dict[str, Any]:
    """Validate donation fields and return normalized model values."""

    fields: dict[str, str] = {}
    data: dict[str, Any] = {}

    for key, label, max_length in (
        ("food_name", "Food name", 160),
        ("donor_name", "Donor name", 120),
        ("pickup_location", "Pickup location", 255),
    ):
        value = _string_field(
            payload,
            key,
            label,
            fields,
            required=not partial,
            min_length=2 if key != "pickup_location" else 4,
            max_length=max_length,
        )
        if value is not None:
            data[key] = value

    if "category" in payload or not partial:
        value = _string_field(
            payload,
            "category",
            "Food category",
            fields,
            required=not partial,
            max_length=40,
        )
        if value is not None:
            if value not in DONATION_CATEGORIES:
                fields["category"] = "Choose a valid food category."
            else:
                data["category"] = value

    if "unit" in payload or not partial:
        value = _string_field(
            payload,
            "unit",
            "Quantity unit",
            fields,
            required=not partial,
            max_length=24,
        )
        if value is not None:
            if value not in DONATION_UNITS:
                fields["unit"] = "Choose a valid quantity unit."
            else:
                data["unit"] = value

    if "quantity" in payload or not partial:
        if "quantity" not in payload:
            fields["quantity"] = "Quantity is required."
        else:
            raw_quantity = payload["quantity"]
            if isinstance(raw_quantity, bool):
                fields["quantity"] = "Enter a quantity greater than zero."
            else:
                try:
                    quantity = Decimal(str(raw_quantity))
                except (InvalidOperation, ValueError):
                    quantity = None
                if (
                    quantity is None
                    or not quantity.is_finite()
                    or quantity <= 0
                ):
                    fields["quantity"] = (
                        "Enter a quantity greater than zero."
                    )
                else:
                    quantity = quantity.quantize(Decimal("0.01"))
                    if quantity > Decimal("999999.99"):
                        fields["quantity"] = (
                            "Quantity must be at most 999999.99."
                        )
                    else:
                        data["quantity"] = quantity

    if "prep_date" in payload or not partial:
        if "prep_date" not in payload:
            fields["prep_date"] = "Preparation date is required."
        else:
            raw_date = payload["prep_date"]
            parsed_date = None
            if isinstance(raw_date, str):
                try:
                    parsed_date = date.fromisoformat(raw_date.strip())
                except ValueError:
                    parsed_date = None
            if parsed_date is None:
                fields["prep_date"] = "Choose a valid preparation date."
            elif parsed_date > date.today():
                fields["prep_date"] = (
                    "Preparation date cannot be in the future."
                )
            else:
                data["prep_date"] = parsed_date

    for key, label in (
        ("prep_time", "Preparation time"),
        ("expiry_time", "Expiry time"),
    ):
        if key not in payload and partial:
            continue
        if key not in payload:
            fields[key] = f"{label} is required."
            continue
        raw_time = payload[key]
        parsed_time = None
        if isinstance(raw_time, str):
            try:
                parsed_time = datetime.strptime(
                    raw_time.strip(), "%H:%M"
                ).time()
            except ValueError:
                parsed_time = None
        if parsed_time is None:
            fields[key] = f"Choose a valid {label.lower()}."
        else:
            data[key] = parsed_time

    if "contact_number" in payload or not partial:
        value = _string_field(
            payload,
            "contact_number",
            "Contact number",
            fields,
            required=not partial,
            max_length=32,
        )
        if value is not None:
            digits = re.sub(r"\D", "", value)
            if len(digits) < 10 or len(digits) > 13:
                fields["contact_number"] = (
                    "Enter a valid 10 to 13 digit contact number."
                )
            else:
                data["contact_number"] = value

    if "description" in payload:
        raw_description = payload["description"]
        if raw_description is None or raw_description == "":
            data["description"] = None
        elif not isinstance(raw_description, str):
            fields["description"] = "Description must be a string."
        else:
            description = raw_description.strip()
            if len(description) > 2000:
                fields["description"] = (
                    "Description must be at most 2000 characters."
                )
            else:
                data["description"] = description or None

    if fields:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Please correct the highlighted fields.",
            fields=fields,
        )
    if partial and not data:
        raise ApiError(
            400,
            "NO_FIELDS",
            "Provide at least one donation field to update.",
        )
    return data


def validate_request(payload: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, str] = {}
    donation_id = _string_field(
        payload,
        "donation_id",
        "Donation",
        fields,
        required=True,
        max_length=20,
    )
    ngo_id = _string_field(
        payload,
        "ngo_id",
        "NGO",
        fields,
        required=True,
        max_length=40,
    )
    note = None
    if "note" in payload and payload["note"] not in (None, ""):
        if not isinstance(payload["note"], str):
            fields["note"] = "Note must be a string."
        else:
            note = payload["note"].strip()
            if len(note) > 180:
                fields["note"] = "Note must be at most 180 characters."
            elif _CONTROL_CHARS.search(note):
                fields["note"] = (
                    "Note must not contain control characters."
                )

    if fields:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Please correct the highlighted fields.",
            fields=fields,
        )
    return {
        "donation_id": donation_id,
        "ngo_id": ngo_id,
        "note": note,
    }


def validate_volunteer_create(payload: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, str] = {}
    name = _string_field(
        payload,
        "name",
        "Full name",
        fields,
        required=True,
        min_length=2,
        max_length=120,
    )
    phone = _string_field(
        payload,
        "phone",
        "Contact number",
        fields,
        required=True,
        max_length=32,
    )
    area = _string_field(
        payload,
        "area",
        "Neighbourhood",
        fields,
        required=True,
        min_length=2,
        max_length=80,
    )
    role = _string_field(
        payload,
        "role",
        "Volunteer role",
        fields,
        required=True,
        max_length=80,
    )
    availability = _string_field(
        payload,
        "availability",
        "Availability",
        fields,
        required=True,
        max_length=40,
    )

    if phone is not None:
        digits = re.sub(r"\D", "", phone)
        if len(digits) < 10 or len(digits) > 13:
            fields["phone"] = (
                "Enter a valid 10 to 13 digit contact number."
            )
    if role is not None and role not in VOLUNTEER_ROLES:
        fields["role"] = "Choose a valid volunteer role."
    if (
        availability is not None
        and availability not in VOLUNTEER_AVAILABILITIES
    ):
        fields["availability"] = "Choose a valid availability."

    if fields:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Please correct the highlighted fields.",
            fields=fields,
        )
    return {
        "name": name,
        "phone": phone,
        "area": area,
        "role": role,
        "availability": availability,
    }


def validate_volunteer_update(payload: dict[str, Any]) -> dict[str, Any]:
    active = payload.get("active")
    if not isinstance(active, bool):
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Choose whether the volunteer is active.",
            fields={"active": "Active must be true or false."},
        )
    return {"active": active}


def validate_connection(payload: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, str] = {}
    ngo_id = _string_field(
        payload,
        "ngo_id",
        "NGO",
        fields,
        required=True,
        max_length=40,
    )
    if fields:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Please correct the highlighted fields.",
            fields=fields,
        )
    return {"ngo_id": ngo_id}


def next_id(model, column, prefix: str, start: int) -> str:
    """Return the next available human-readable identifier."""

    values = db.session.scalars(
        select(column).where(column.like(f"{prefix}-%"))
    ).all()
    highest = start - 1
    for value in values:
        if not isinstance(value, str) or not value.startswith(prefix + "-"):
            continue
        suffix = value[len(prefix) + 1 :]
        if suffix.isdigit():
            highest = max(highest, int(suffix))
    return f"{prefix}-{max(start, highest + 1)}"


def coordinates_for_location(
    location: str, seed_index: int = 0
) -> tuple[float, float]:
    """Approximate Bengaluru coordinates for a free-text pickup location."""

    from ...seed_data import LOCATION_LOOKUP

    text = str(location or "").lower()
    match = next(
        (
            entry
            for entry in LOCATION_LOOKUP
            if any(term in text for term in entry["terms"])
        ),
        LOCATION_LOOKUP[-1],
    )
    jitter = 0.006
    lat_offset = ((seed_index % 5) - 2) * jitter
    lng_offset = (((seed_index * 3) % 5) - 2) * jitter
    return match["lat"] + lat_offset, match["lng"] + lng_offset


def seed_index_for_id(identifier: str) -> int:
    try:
        return int(identifier.rsplit("-", 1)[1])
    except (IndexError, ValueError):
        return 0
