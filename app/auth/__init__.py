"""Authentication blueprint and Flask-Login integration."""

from __future__ import annotations

from flask import Blueprint, request, session

from ..errors import json_error
from ..extensions import db, login_manager
from ..models import User

auth_bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")


@login_manager.user_loader
def load_user(user_id: str):
    """Load an active account from the signed session identifier."""

    try:
        user = db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None

    if user is None or not user.is_active:
        return None
    # Password resets increment auth_version, which invalidates every session
    # that was issued before the reset.
    if session.get("auth_version") != user.auth_version:
        return None
    return user


@login_manager.unauthorized_handler
def unauthorized():
    """Return JSON for API requests instead of redirecting to a login page."""

    if request.path.startswith("/api/"):
        return json_error(
            401,
            "Authentication required.",
            "UNAUTHORIZED",
        )
    return "Authentication required.", 401


# Import after auth_bp and the login handlers are defined so the route module
# can import the blueprint without a circular-import failure.
from . import routes  # noqa: E402,F401  (register routes)
