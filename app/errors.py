"""Consistent error handling for FoodBridge.

API requests under /api/ receive JSON errors. Normal frontend requests keep
Flask's standard HTML error responses so the existing UI is unaffected.
"""

from __future__ import annotations

import re

from flask import jsonify, request
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException

DEFAULT_MESSAGES = {
    400: "Bad request.",
    401: "Authentication required.",
    403: "Permission denied.",
    404: "Resource not found.",
    405: "Method not allowed.",
    409: "The request conflicts with the current state.",
    413: "The request body is too large.",
    415: "Unsupported media type.",
    422: "The submitted data could not be processed.",
    429: "Too many requests. Please try again later.",
    500: "Internal server error.",
    503: "Service temporarily unavailable.",
}


def _is_api_request() -> bool:
    return request.path.startswith("/api/")


def _error_code(name: str | None, status: int) -> str:
    if name:
        code = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").upper()
        if code:
            return code
    return {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        413: "REQUEST_TOO_LARGE",
        415: "UNSUPPORTED_MEDIA_TYPE",
        422: "UNPROCESSABLE_ENTITY",
        429: "RATE_LIMITED",
        500: "INTERNAL_SERVER_ERROR",
        503: "SERVICE_UNAVAILABLE",
    }.get(status, "HTTP_ERROR")


def json_error(
    status: int,
    message: str,
    code: str,
    fields: dict | None = None,
    headers: dict | None = None,
):
    """Return the shared JSON error envelope.

    ``fields`` is optional and is used by validation errors so API clients
    can highlight individual inputs without changing the existing contract.
    ``headers`` carries protocol metadata such as ``Retry-After``.
    """

    error = {
        "code": code,
        "message": message,
        "status": status,
    }
    if fields:
        error["fields"] = fields
    response = jsonify({"ok": False, "error": error})
    if headers:
        response.headers.update(headers)
    return response, status


def register_error_handlers(app) -> None:
    """Register application-wide error handlers."""

    @app.errorhandler(HTTPException)
    def handle_http_exception(error: HTTPException):
        status = error.code or 500
        if _is_api_request():
            message = DEFAULT_MESSAGES.get(
                status, error.description or "The request could not be completed."
            )
            return json_error(status, message, _error_code(error.name, status))
        # Preserve Flask's normal HTML error pages for the existing frontend.
        return error

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error: CSRFError):
        if _is_api_request():
            return json_error(
                400,
                "Your session token is missing or expired. "
                "Refresh and try again.",
                "CSRF_TOKEN_INVALID",
            )
        return error

    @app.errorhandler(SQLAlchemyError)
    def handle_database_error(error: SQLAlchemyError):
        app.logger.exception(
            "Database error on %s %s", request.method, request.path
        )
        if _is_api_request():
            return json_error(
                503,
                "Database service is unavailable.",
                "DATABASE_UNAVAILABLE",
            )
        return "Database service is unavailable.", 503

    @app.errorhandler(Exception)
    def handle_unexpected_error(error: Exception):
        app.logger.exception(
            "Unhandled error on %s %s", request.method, request.path
        )
        if _is_api_request():
            return json_error(
                500,
                "An unexpected error occurred.",
                "INTERNAL_SERVER_ERROR",
            )
        return "Internal Server Error", 500
