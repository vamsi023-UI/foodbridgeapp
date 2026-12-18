"""Exact-origin CORS policy for the FoodBridge REST API.

The frontend may be served from GitHub Pages while the Flask API runs on a
separate HTTPS origin. Credentialed CORS therefore needs an explicit allowlist;
wildcards and prefix matching are deliberately rejected.
"""

from __future__ import annotations

from collections.abc import Iterable
from urllib.parse import urlsplit

from flask import current_app, request

from ..errors import json_error

API_PREFIX = "/api/"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
ALLOWED_METHODS = ("GET", "POST", "PATCH", "DELETE", "OPTIONS")
ALLOWED_HEADERS = ("Accept", "Content-Type", "X-CSRFToken")
EXPOSED_HEADERS = ("Retry-After",)
PREFLIGHT_MAX_AGE_SECONDS = 600


def _origin_parts(value: str) -> tuple[str, str, int | None] | None:
    """Parse a serialized origin into (scheme, host, port), or return None."""

    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None

    scheme = parsed.scheme.lower()
    if (
        scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        return None

    host = parsed.hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    default_port = 80 if scheme == "http" else 443
    if port == default_port:
        port = None
    return scheme, host, port


def normalize_allowed_origins(
    value: str | Iterable[str] | None,
    *,
    require_https: bool = False,
) -> tuple[str, ...]:
    """Return validated, normalized exact origins for the CORS allowlist."""

    if value is None:
        entries: list[str] = []
    elif isinstance(value, str):
        entries = [part.strip() for part in value.split(",")]
    elif isinstance(value, Iterable):
        entries = []
        for item in value:
            if isinstance(item, str):
                entries.extend(part.strip() for part in item.split(","))
            else:
                entries.append(str(item).strip())
    else:
        raise ValueError(
            "CORS_ALLOWED_ORIGINS must be a comma-separated list of origins."
        )

    origins: list[str] = []
    for entry in entries:
        if not entry:
            continue
        if entry == "*":
            raise ValueError(
                "CORS_ALLOWED_ORIGINS must list exact origins; '*' is not "
                "allowed when credentialed requests are enabled."
            )
        parts = _origin_parts(entry)
        if parts is None:
            raise ValueError(
                "CORS_ALLOWED_ORIGINS must contain origins only, such as "
                "https://vamsi023-ui.github.io (no path, credentials, query, "
                "or fragment)."
            )
        scheme, host, port = parts
        if require_https and scheme != "https":
            raise ValueError(
                "CORS_ALLOWED_ORIGINS must use https:// origins in production."
            )
        origin = f"{scheme}://{host}" if port is None else f"{scheme}://{host}:{port}"
        if origin not in origins:
            origins.append(origin)

    return tuple(origins)


def _allowed_origins() -> tuple[str, ...]:
    raw = current_app.config.get("CORS_ALLOWED_ORIGINS", ())
    if isinstance(raw, str):
        return normalize_allowed_origins(raw)
    return tuple(str(origin) for origin in (raw or ()))


def _request_origin() -> str:
    return (request.headers.get("Origin") or "").strip()


def _trusted_forwarded_scheme() -> str | None:
    if not current_app.config.get("TRUST_PROXY_HEADERS"):
        return None
    forwarded = request.headers.get("X-Forwarded-Proto", "")
    candidate = forwarded.split(",", 1)[0].strip().lower()
    return candidate if candidate in {"http", "https"} else None


def _is_same_origin(origin: str) -> bool:
    """Compare an Origin header with this API's browser-visible origin."""

    origin_parts = _origin_parts(origin)
    if origin_parts is None:
        return False
    scheme = _trusted_forwarded_scheme() or request.scheme
    request_parts = _origin_parts(f"{scheme}://{request.host}")
    return request_parts is not None and origin_parts == request_parts


def _append_vary(response, value: str) -> None:
    existing = [
        part.strip()
        for part in response.headers.get("Vary", "").split(",")
        if part.strip()
    ]
    seen = {part.lower() for part in existing}
    for token in value.split(","):
        item = token.strip()
        if item and item.lower() not in seen:
            existing.append(item)
            seen.add(item.lower())
    if existing:
        response.headers["Vary"] = ", ".join(existing)


def register_cors(app) -> None:
    """Register exact-origin CORS and preflight handling for /api/ routes."""

    @app.before_request
    def handle_cors_preflight():
        if request.method != "OPTIONS" or not request.path.startswith(API_PREFIX):
            return None

        origin = _request_origin()
        if not origin:
            return None
        if origin not in _allowed_origins():
            return json_error(
                403,
                "This origin is not allowed to access the FoodBridge API.",
                "ORIGIN_NOT_ALLOWED",
            )

        requested_method = (
            request.headers.get("Access-Control-Request-Method") or ""
        ).strip().upper()
        if requested_method and requested_method not in ALLOWED_METHODS:
            return json_error(405, "Method not allowed.", "METHOD_NOT_ALLOWED")

        requested_headers = request.headers.get(
            "Access-Control-Request-Headers"
        )
        if requested_headers:
            allowed_lookup = {header.lower() for header in ALLOWED_HEADERS}
            requested = {
                name.strip().lower()
                for name in requested_headers.split(",")
                if name.strip()
            }
            if not requested.issubset(allowed_lookup):
                return json_error(
                    403,
                    "One or more requested headers are not allowed.",
                    "CORS_HEADERS_NOT_ALLOWED",
                )

        response = current_app.make_response(("", 204))
        response.headers["Access-Control-Allow-Methods"] = ", ".join(
            ALLOWED_METHODS
        )
        response.headers["Access-Control-Allow-Headers"] = ", ".join(
            ALLOWED_HEADERS
        )
        response.headers["Access-Control-Max-Age"] = str(
            PREFLIGHT_MAX_AGE_SECONDS
        )
        _append_vary(
            response,
            "Origin, Access-Control-Request-Method, "
            "Access-Control-Request-Headers",
        )
        return response

    @app.before_request
    def enforce_api_origin():
        """Reject state-changing API requests from foreign browser origins.

        Same-origin Flask usage stays allowed. Requests without an Origin
        header (CLI clients, older browsers) remain protected by CSRF tokens.
        """

        if (
            not request.path.startswith(API_PREFIX)
            or request.method not in UNSAFE_METHODS
        ):
            return None
        origin = _request_origin()
        if (
            origin
            and not _is_same_origin(origin)
            and origin not in _allowed_origins()
        ):
            return json_error(
                403,
                "This origin is not allowed to access the FoodBridge API.",
                "ORIGIN_NOT_ALLOWED",
            )
        return None

    @app.after_request
    def add_cors_headers(response):
        if not request.path.startswith(API_PREFIX):
            return response

        # API responses vary by Origin even when the header is absent so a
        # shared cache cannot reuse a response across origins.
        _append_vary(response, "Origin")

        origin = _request_origin()
        if not origin or origin not in _allowed_origins():
            return response

        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        if request.method != "OPTIONS":
            response.headers["Access-Control-Expose-Headers"] = ", ".join(
                EXPOSED_HEADERS
            )
        return response
