"""Database-backed FoodBridge domain API."""

from __future__ import annotations

from flask import Blueprint

from ...errors import json_error
from .common import ApiError

domain_bp = Blueprint("domain", __name__, url_prefix="/api/v1")


@domain_bp.errorhandler(ApiError)
def handle_api_error(error: ApiError):
    """Convert domain API exceptions into the shared JSON error envelope."""

    return json_error(
        error.status,
        error.message,
        error.code,
        fields=error.fields,
    )


# Import route modules after the blueprint and error handler exist.
from . import donations, ngos, requests, volunteers  # noqa: E402,F401
