"""Authentication API endpoints."""

from __future__ import annotations

from flask import current_app, g, jsonify, session
from flask_login import current_user, login_required, login_user, logout_user
from flask_wtf.csrf import generate_csrf
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from ..errors import json_error
from ..extensions import db
from ..models import (
    EMAIL_VERIFICATION_PURPOSE,
    PASSWORD_RESET_PURPOSE,
    User,
)
from ..models.base import utcnow
from ..security.rate_limit import (
    check_limit,
    clear_limit,
    client_ip,
    rate_limited_response,
    record_attempt,
    record_failure,
)
from ..security.tokens import (
    consume_token,
    find_valid_token,
    invalidate_user_tokens,
)
from . import auth_bp
from .emails import send_password_reset_email, send_verification_email
from .validation import (
    AuthRequestError,
    ValidationError,
    get_json_object,
    validate_email_payload,
    validate_login,
    validate_password,
    validate_password_reset_payload,
    validate_registration,
    validate_token_payload,
)

_DUMMY_PASSWORD_HASH: str | None = None


def _dummy_password_hash() -> str:
    """Lazily create a hash used to equalize unknown-email login timing."""

    global _DUMMY_PASSWORD_HASH
    if _DUMMY_PASSWORD_HASH is None:
        _DUMMY_PASSWORD_HASH = generate_password_hash(
            "foodbridge-dummy-password", method="scrypt"
        )
    return _DUMMY_PASSWORD_HASH


def _request_error(error: AuthRequestError):
    return json_error(error.status, error.message, error.code)


def _validation_error(error: ValidationError):
    return json_error(
        422,
        error.message,
        "VALIDATION_ERROR",
        fields=error.fields,
    )


def _invalid_credentials():
    return json_error(
        401,
        "Invalid email or password.",
        "INVALID_CREDENTIALS",
    )


def _invalid_link():
    return json_error(
        400,
        "This link is invalid or has expired.",
        "INVALID_OR_EXPIRED_TOKEN",
    )


def _first_blocked(decisions):
    blocked = [decision for decision in decisions if not decision.allowed]
    if not blocked:
        return None
    return max(blocked, key=lambda decision: decision.retry_after)


def _find_user_by_email(email: str) -> User | None:
    return db.session.execute(
        db.select(User).where(User.email == email)
    ).scalar_one_or_none()


def _record_login_failure(email: str, ip: str) -> None:
    record_failure("login_email", email)
    record_failure("login_ip", ip)


@auth_bp.post("/register")
def register():
    """Create an account and send a verification email."""

    try:
        payload = get_json_object()
        data = validate_registration(payload)
    except AuthRequestError as error:
        return _request_error(error)
    except ValidationError as error:
        return _validation_error(error)

    if _find_user_by_email(data["email"]) is not None:
        return json_error(
            409,
            "An account with this email already exists.",
            "EMAIL_ALREADY_REGISTERED",
        )

    user = User(
        email=data["email"],
        full_name=data["full_name"],
        role=data["role"],
    )
    user.set_password(data["password"])
    db.session.add(user)

    try:
        # Flush first so the token can reference the new account. The email
        # helper commits both records before attempting delivery.
        db.session.flush()
        verification_sent = send_verification_email(
            user, requested_ip=client_ip()
        )
    except IntegrityError:
        # Covers the race between the lookup above and another registration.
        db.session.rollback()
        return json_error(
            409,
            "An account with this email already exists.",
            "EMAIL_ALREADY_REGISTERED",
        )

    current_app.logger.info(
        "User registered id=%s role=%s verified=%s",
        user.id,
        user.role,
        user.email_verified,
    )
    return (
        jsonify(
            ok=True,
            user=user.to_public_dict(),
            verification_email_sent=verification_sent,
        ),
        201,
    )


@auth_bp.post("/login")
def login():
    """Verify credentials and establish a signed session."""

    try:
        payload = get_json_object()
        data = validate_login(payload)
    except AuthRequestError as error:
        return _request_error(error)
    except ValidationError as error:
        return _validation_error(error)

    ip = client_ip()
    blocked = _first_blocked(
        (
            check_limit("login_email", data["email"]),
            check_limit("login_ip", ip),
        )
    )
    if blocked is not None:
        current_app.logger.info("Login blocked by rate limit")
        return rate_limited_response(blocked)

    user = _find_user_by_email(data["email"])
    if user is None:
        # Perform a hash check even when the account does not exist so the
        # response time does not reveal whether an email is registered.
        check_password_hash(_dummy_password_hash(), data["password"])
        _record_login_failure(data["email"], ip)
        current_app.logger.info("Login failed")
        return _invalid_credentials()

    if not user.check_password(data["password"]) or not user.is_active:
        _record_login_failure(data["email"], ip)
        current_app.logger.info("Login failed")
        return _invalid_credentials()

    clear_limit("login_email", data["email"])

    user.last_login_at = utcnow()
    db.session.commit()

    # Rotate the session and CSRF token when the authenticated identity
    # changes. The client receives the new token in the response.
    session.clear()
    if not login_user(user):
        return _invalid_credentials()
    session.permanent = True
    session["auth_version"] = user.auth_version
    # Drop any request-cached token from before the session was cleared so the
    # response token is always backed by the new session.
    g.pop("csrf_token", None)
    csrf_token = generate_csrf()

    current_app.logger.info("User login id=%s", user.id)
    return jsonify(
        ok=True,
        user=user.to_public_dict(),
        csrf_token=csrf_token,
    )


@auth_bp.post("/logout")
@login_required
def logout():
    """End the current session and clear its CSRF token."""

    user_id = current_user.id
    logout_user()
    session.clear()
    current_app.logger.info("User logout id=%s", user_id)
    return jsonify(ok=True, message="Logged out.")


@auth_bp.get("/me")
@login_required
def me():
    """Return the currently authenticated account."""

    return jsonify(ok=True, user=current_user.to_public_dict())


@auth_bp.get("/csrf")
def csrf_token():
    """Issue a CSRF token tied to the current session."""

    # Ensure a token is generated for this session even if an outer
    # application context cached an earlier value.
    g.pop("csrf_token", None)
    return jsonify(ok=True, csrf_token=generate_csrf())


@auth_bp.post("/verify-email")
def verify_email():
    """Consume an email-verification link."""

    try:
        payload = get_json_object()
        token = validate_token_payload(payload)
    except AuthRequestError as error:
        return _request_error(error)
    except ValidationError as error:
        return _validation_error(error)

    decision = record_attempt("verify_ip", client_ip())
    if not decision.allowed:
        return rate_limited_response(decision)

    record = find_valid_token(token, EMAIL_VERIFICATION_PURPOSE)
    if record is None:
        return _invalid_link()

    user = db.session.get(User, record.user_id)
    if user is None or not user.is_active:
        return _invalid_link()

    consume_token(record)
    user.mark_email_verified()
    invalidate_user_tokens(user.id, purpose=EMAIL_VERIFICATION_PURPOSE)
    db.session.commit()

    current_app.logger.info("Email verified user_id=%s", user.id)
    return jsonify(ok=True, message="Email verified.")


@auth_bp.post("/resend-verification")
def resend_verification():
    """Send another verification link without revealing account existence."""

    try:
        payload = get_json_object()
        data = validate_email_payload(payload)
    except AuthRequestError as error:
        return _request_error(error)
    except ValidationError as error:
        return _validation_error(error)

    ip = client_ip()
    blocked = _first_blocked(
        (
            record_attempt("resend_email", data["email"]),
            record_attempt("resend_ip", ip),
        )
    )
    if blocked is not None:
        return rate_limited_response(blocked)

    user = _find_user_by_email(data["email"])
    if user is not None and user.is_active and not user.email_verified:
        send_verification_email(user, requested_ip=ip)

    current_app.logger.info("Verification resend requested")
    return jsonify(
        ok=True,
        message=(
            "If the account needs verification, a new link has been sent."
        ),
    )


@auth_bp.post("/forgot-password")
def forgot_password():
    """Send a password-reset link without revealing account existence."""

    try:
        payload = get_json_object()
        data = validate_email_payload(payload)
    except AuthRequestError as error:
        return _request_error(error)
    except ValidationError as error:
        return _validation_error(error)

    ip = client_ip()
    blocked = _first_blocked(
        (
            record_attempt("forgot_email", data["email"]),
            record_attempt("forgot_ip", ip),
        )
    )
    if blocked is not None:
        return rate_limited_response(blocked)

    user = _find_user_by_email(data["email"])
    if user is not None and user.is_active:
        send_password_reset_email(user, requested_ip=ip)

    current_app.logger.info("Password reset requested")
    return jsonify(
        ok=True,
        message=(
            "If an account exists for that email, a reset link has been sent."
        ),
    )


@auth_bp.post("/reset-password")
def reset_password():
    """Consume a reset token and replace the account password."""

    try:
        payload = get_json_object()
        token, password = validate_password_reset_payload(payload)
    except AuthRequestError as error:
        return _request_error(error)
    except ValidationError as error:
        return _validation_error(error)

    decision = record_attempt("reset_ip", client_ip())
    if not decision.allowed:
        return rate_limited_response(decision)

    record = find_valid_token(token, PASSWORD_RESET_PURPOSE)
    if record is None:
        return _invalid_link()

    user = db.session.get(User, record.user_id)
    if user is None or not user.is_active:
        return _invalid_link()

    try:
        validate_password(password, user.email)
    except ValueError as error:
        return _validation_error(ValidationError({"password": str(error)}))

    user.set_password(password)
    user.auth_version = (user.auth_version or 0) + 1
    user.mark_email_verified()
    consume_token(record)
    invalidate_user_tokens(user.id)
    db.session.commit()

    # A successful reset proves control of the mailbox, so clear any login
    # lockout for that address. Failure here must not invalidate the reset.
    try:
        clear_limit("login_email", user.email)
    except Exception:  # pragma: no cover - defensive database hygiene
        db.session.rollback()
        current_app.logger.warning("Could not clear login throttle after reset")

    current_app.logger.info("Password reset user_id=%s", user.id)
    return jsonify(ok=True, message="Password updated. Please sign in.")
