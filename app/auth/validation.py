"""Validation helpers for authentication requests."""

from __future__ import annotations

import re
from typing import Any

from email_validator import EmailNotValidError, validate_email
from flask import request

from ..models.user import DEFAULT_USER_ROLE, SELF_REGISTER_ROLES

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
MAX_EMAIL_LENGTH = 255
MAX_TOKEN_LENGTH = 256
MIN_FULL_NAME_LENGTH = 2
MAX_FULL_NAME_LENGTH = 120

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


class AuthRequestError(Exception):
    """A request-level authentication error (bad JSON or media type)."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class ValidationError(Exception):
    """One or more invalid account fields."""

    def __init__(
        self,
        fields: dict[str, str],
        message: str = "Please correct the highlighted fields.",
    ) -> None:
        super().__init__(message)
        self.fields = fields
        self.message = message


def get_json_object() -> dict[str, Any]:
    """Read a JSON object from the request or raise a request error."""

    if not request.is_json:
        raise AuthRequestError(
            415,
            "UNSUPPORTED_MEDIA_TYPE",
            "Content-Type must be application/json.",
        )

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise AuthRequestError(
            400,
            "INVALID_JSON",
            "Request body must be a JSON object.",
        )
    return payload


def normalize_email(value: Any) -> str:
    """Validate and normalize an email address for storage and lookup."""

    if not isinstance(value, str):
        raise ValueError("Email is required.")

    email = value.strip()
    if not email:
        raise ValueError("Email is required.")
    if len(email) > MAX_EMAIL_LENGTH:
        raise ValueError(
            f"Email must be at most {MAX_EMAIL_LENGTH} characters."
        )

    try:
        validated = validate_email(email, check_deliverability=False)
    except EmailNotValidError:
        raise ValueError("Enter a valid email address.") from None

    return validated.normalized.lower()


def validate_password(value: Any, email: str | None = None) -> str:
    """Apply the account password policy without modifying the password."""

    if not isinstance(value, str):
        raise ValueError("Password is required.")
    if len(value) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
        )
    if len(value) > MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at most {MAX_PASSWORD_LENGTH} characters."
        )
    if _CONTROL_CHARS.search(value):
        raise ValueError("Password must not contain control characters.")
    if not any(character.isalpha() for character in value):
        raise ValueError("Password must include at least one letter.")
    if not any(character.isdigit() for character in value):
        raise ValueError("Password must include at least one number.")

    if email:
        local_part = email.split("@", 1)[0].lower()
        lowered = value.lower()
        if lowered == email.lower() or (
            local_part and lowered == local_part
        ):
            raise ValueError(
                "Password must not be the same as the email address."
            )

    return value


def validate_full_name(value: Any) -> str:
    """Normalize a display name and reject control characters."""

    if not isinstance(value, str):
        raise ValueError("Full name is required.")

    name = " ".join(value.split())
    if len(name) < MIN_FULL_NAME_LENGTH:
        raise ValueError(
            f"Full name must be at least {MIN_FULL_NAME_LENGTH} characters."
        )
    if len(name) > MAX_FULL_NAME_LENGTH:
        raise ValueError(
            f"Full name must be at most {MAX_FULL_NAME_LENGTH} characters."
        )
    if _CONTROL_CHARS.search(name):
        raise ValueError("Full name must not contain control characters.")

    return name


def validate_registration_role(value: Any) -> str:
    """Return a self-registration role; admin accounts are CLI-only."""

    if value is None:
        return DEFAULT_USER_ROLE
    if not isinstance(value, str):
        raise ValueError("Role must be a string.")

    role = value.strip().lower()
    if role == "admin":
        raise ValueError(
            "Admin accounts can only be created by an administrator."
        )
    if role not in SELF_REGISTER_ROLES:
        raise ValueError("Role must be donor, ngo, or volunteer.")

    return role


def validate_registration(payload: dict[str, Any]) -> dict[str, str]:
    """Validate and normalize a registration payload."""

    fields: dict[str, str] = {}
    data: dict[str, str] = {}

    try:
        data["email"] = normalize_email(payload.get("email"))
    except ValueError as error:
        fields["email"] = str(error)

    try:
        data["full_name"] = validate_full_name(payload.get("full_name"))
    except ValueError as error:
        fields["full_name"] = str(error)

    try:
        data["password"] = validate_password(
            payload.get("password"), data.get("email")
        )
    except ValueError as error:
        fields["password"] = str(error)

    try:
        data["role"] = validate_registration_role(payload.get("role"))
    except ValueError as error:
        fields["role"] = str(error)

    if fields:
        raise ValidationError(fields)

    return data


def validate_login(payload: dict[str, Any]) -> dict[str, str]:
    """Validate a login payload without applying registration policy."""

    fields: dict[str, str] = {}
    data: dict[str, str] = {}

    try:
        data["email"] = normalize_email(payload.get("email"))
    except ValueError as error:
        fields["email"] = str(error)

    password = payload.get("password")
    if not isinstance(password, str) or not password:
        fields["password"] = "Password is required."
    elif len(password) > MAX_PASSWORD_LENGTH:
        fields["password"] = (
            f"Password must be at most {MAX_PASSWORD_LENGTH} characters."
        )
    else:
        data["password"] = password

    if fields:
        raise ValidationError(fields)

    return data


def validate_email_payload(payload: dict[str, Any]) -> dict[str, str]:
    """Validate a request that only needs an email address."""

    try:
        email = normalize_email(payload.get("email"))
    except ValueError as error:
        raise ValidationError({"email": str(error)}) from None
    return {"email": email}


def validate_token_value(value: Any) -> str:
    """Validate the opaque token carried by a verification/reset link."""

    if not isinstance(value, str):
        raise ValueError("This link is invalid or has expired.")
    token = value.strip()
    if not token or len(token) > MAX_TOKEN_LENGTH:
        raise ValueError("This link is invalid or has expired.")
    if any(
        ord(character) < 0x21 or ord(character) > 0x7E
        for character in token
    ):
        raise ValueError("This link is invalid or has expired.")
    return token


def validate_token_payload(payload: dict[str, Any]) -> str:
    """Validate a JSON body containing one action token."""

    try:
        return validate_token_value(payload.get("token"))
    except ValueError as error:
        raise ValidationError({"token": str(error)}) from None


def validate_password_reset_payload(
    payload: dict[str, Any],
) -> tuple[str, str]:
    """Validate a password-reset body before looking up the token owner."""

    fields: dict[str, str] = {}
    token = ""
    password = ""

    try:
        token = validate_token_value(payload.get("token"))
    except ValueError as error:
        fields["token"] = str(error)

    try:
        password = validate_password(payload.get("password"))
    except ValueError as error:
        fields["password"] = str(error)

    if fields:
        raise ValidationError(fields)

    return token, password
