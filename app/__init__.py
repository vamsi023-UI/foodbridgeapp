"""FoodBridge Flask application factory.

The existing frontend remains in the project root and is served explicitly by
this module. Backend source files are never exposed through a static route.
"""

from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

from flask import Flask, abort, request, send_from_directory

from . import models as _models  # noqa: F401  (register model metadata)
from .api.domain import domain_bp
from .api.health import health_bp
from .auth import auth_bp
from .cli import register_cli
from .config import CONFIG_MAP, MYSQL_ENGINE_OPTIONS, PROJECT_ROOT, get_config
from .errors import register_error_handlers
from .extensions import csrf, db, login_manager, migrate
from .security.cors import normalize_allowed_origins, register_cors
from .media import (
    CACHE_CONTROL,
    HARD_MAX_UPLOAD_BYTES,
    content_type_for_key,
    storage_key_is_safe,
)

# Only these image extensions may be served from the existing images folder.
IMAGE_MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def _configure_logging(app: Flask) -> None:
    """Configure application logging without logging secrets."""

    level_name = str(app.config.get("LOG_LEVEL", "INFO")).upper()
    level = getattr(logging, level_name, logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
            )
        )
        root_logger.addHandler(handler)

    app.logger.setLevel(level)


def _apply_runtime_config(app: Flask, config_name: str) -> None:
    """Validate required secrets and normalize runtime-only settings."""

    insecure_secret_values = {
        "",
        "change-me",
        "replace-me",
        "replace-with-a-long-random-secret",
    }

    # Secrets must come from the environment. Development gets an ephemeral
    # key so the app can start; production must provide a strong SECRET_KEY.
    secret_key = app.config.get("SECRET_KEY")
    if config_name == "production":
        if (
            not secret_key
            or len(secret_key) < 32
            or secret_key.strip().lower() in insecure_secret_values
        ):
            raise RuntimeError(
                "SECRET_KEY must be a strong value of at least 32 characters "
                "in the environment for production."
            )
    elif not secret_key:
        app.config["SECRET_KEY"] = secrets.token_hex(32)
        app.logger.warning(
            "SECRET_KEY is not set. Using an ephemeral development key; "
            "sessions will not survive a restart."
        )

    database_uri = app.config.get("SQLALCHEMY_DATABASE_URI")
    if not database_uri:
        if config_name == "production":
            raise RuntimeError(
                "DATABASE_URL must be set in the environment for production."
            )
        database_uri = "sqlite:///foodbridge_dev.sqlite3"
        app.config["SQLALCHEMY_DATABASE_URI"] = database_uri

    # Accept the common mysql:// form and route it through PyMySQL.
    if database_uri.startswith("mysql://"):
        database_uri = "mysql+pymysql://" + database_uri[len("mysql://") :]
        app.config["SQLALCHEMY_DATABASE_URI"] = database_uri

    if config_name == "production" and not database_uri.startswith(
        "mysql+pymysql://"
    ):
        raise RuntimeError(
            "DATABASE_URL must point to MySQL using mysql+pymysql:// "
            "in production."
        )

    # Email links must never be built from an untrusted Host header. Production
    # must provide a stable https origin; development falls back to localhost.
    base_url = str(app.config.get("APP_BASE_URL") or "").rstrip("/")
    if config_name == "production":
        if not base_url.startswith("https://"):
            raise RuntimeError(
                "APP_BASE_URL must be an absolute https:// URL in production."
            )
    elif not base_url:
        base_url = "http://127.0.0.1:5000"
    app.config["APP_BASE_URL"] = base_url

    # Credentialed cross-origin API calls are restricted to exact, validated
    # frontend origins. Wildcards are never accepted.
    try:
        allowed_origins = normalize_allowed_origins(
            app.config.get("CORS_ALLOWED_ORIGINS"),
            require_https=config_name == "production",
        )
    except ValueError as error:
        raise RuntimeError(str(error)) from None
    app.config["CORS_ALLOWED_ORIGINS"] = allowed_origins

    # Validate messaging configuration early instead of failing on the first
    # registration or password-reset request.
    smtp_port = app.config.get("SMTP_PORT")
    if not isinstance(smtp_port, int) or not 1 <= smtp_port <= 65535:
        raise RuntimeError("SMTP_PORT must be an integer between 1 and 65535.")
    if app.config.get("SMTP_USE_TLS") and app.config.get("SMTP_USE_SSL"):
        raise RuntimeError("SMTP_USE_TLS and SMTP_USE_SSL cannot both be enabled.")
    if config_name == "production":
        if not app.config.get("MAIL_SUPPRESS_SEND") and not app.config.get(
            "SMTP_HOST"
        ):
            raise RuntimeError(
                "SMTP_HOST must be configured for production email delivery, "
                "or MAIL_SUPPRESS_SEND=1 for a staging environment."
            )

    # Food-photo storage. Local disk is for development and explicitly
    # approved constrained hosts; the normal production path is Cloudflare R2.
    media_backend = str(
        app.config.get("MEDIA_STORAGE_BACKEND") or "local"
    ).strip().lower()
    if media_backend not in {"local", "r2"}:
        raise RuntimeError(
            "MEDIA_STORAGE_BACKEND must be either 'local' or 'r2'."
        )
    app.config["MEDIA_STORAGE_BACKEND"] = media_backend

    media_root = app.config.get("MEDIA_LOCAL_ROOT")
    if media_root:
        media_path = Path(str(media_root)).expanduser()
        if not media_path.is_absolute():
            media_path = (PROJECT_ROOT / media_path).resolve()
    else:
        media_path = (Path(app.instance_path) / "uploads").resolve()
    app.config["MEDIA_LOCAL_ROOT"] = str(media_path)

    media_max_bytes = app.config.get("MEDIA_MAX_BYTES")
    if (
        not isinstance(media_max_bytes, int)
        or media_max_bytes < 1
        or media_max_bytes > HARD_MAX_UPLOAD_BYTES
    ):
        raise RuntimeError(
            "MEDIA_MAX_BYTES must be an integer between 1 and 5 MiB."
        )
    media_max_dimension = app.config.get("MEDIA_MAX_DIMENSION")
    if (
        not isinstance(media_max_dimension, int)
        or not 256 <= media_max_dimension <= 4096
    ):
        raise RuntimeError(
            "MEDIA_MAX_DIMENSION must be an integer between 256 and 4096."
        )
    media_max_pixels = app.config.get("MEDIA_MAX_PIXELS")
    if (
        not isinstance(media_max_pixels, int)
        or not 100_000 <= media_max_pixels <= 100_000_000
    ):
        raise RuntimeError(
            "MEDIA_MAX_PIXELS must be an integer between 100000 and 100000000."
        )
    for key in ("MEDIA_USER_QUOTA_BYTES", "MEDIA_TOTAL_QUOTA_BYTES"):
        value = app.config.get(key)
        if not isinstance(value, int) or value < 0:
            raise RuntimeError(f"{key} must be a non-negative integer.")

    if media_backend == "r2":
        required_r2 = {
            "R2_ACCESS_KEY_ID": app.config.get("R2_ACCESS_KEY_ID"),
            "R2_SECRET_ACCESS_KEY": app.config.get("R2_SECRET_ACCESS_KEY"),
            "R2_BUCKET": app.config.get("R2_BUCKET"),
            "R2_PUBLIC_BASE_URL": app.config.get("R2_PUBLIC_BASE_URL"),
        }
        missing = [name for name, value in required_r2.items() if not value]
        if not app.config.get("R2_ENDPOINT_URL") and not app.config.get(
            "R2_ACCOUNT_ID"
        ):
            missing.append("R2_ACCOUNT_ID")
        if missing:
            raise RuntimeError(
                "Cloudflare R2 media storage requires: "
                + ", ".join(sorted(missing))
                + "."
            )
        public_base = str(
            app.config.get("R2_PUBLIC_BASE_URL") or ""
        ).rstrip("/")
        if not public_base.startswith(("http://", "https://")):
            raise RuntimeError(
                "R2_PUBLIC_BASE_URL must be an absolute http(s) URL."
            )
        if config_name == "production" and not public_base.startswith(
            "https://"
        ):
            raise RuntimeError(
                "R2_PUBLIC_BASE_URL must use https:// in production."
            )
        app.config["R2_PUBLIC_BASE_URL"] = public_base
        endpoint = str(app.config.get("R2_ENDPOINT_URL") or "").rstrip("/")
        if endpoint and not endpoint.startswith(("http://", "https://")):
            raise RuntimeError(
                "R2_ENDPOINT_URL must be an absolute http(s) URL."
            )
        app.config["R2_ENDPOINT_URL"] = endpoint or None
        try:
            import boto3  # noqa: F401
        except ImportError as error:
            raise RuntimeError(
                "Cloudflare R2 media storage requires the boto3 package."
            ) from error

    if config_name == "production" and media_backend == "local":
        if not app.config.get("MEDIA_ALLOW_LOCAL"):
            raise RuntimeError(
                "MEDIA_STORAGE_BACKEND must be 'r2' in production. Set "
                "MEDIA_ALLOW_LOCAL=1 only for a host with a documented "
                "cloud-storage constraint."
            )
        app.logger.warning(
            "Production media storage is local disk. Move to Cloudflare R2 "
            "when the deployment host permits outbound object storage."
        )

    # SQLite does not need MySQL pool options, especially for in-memory tests.
    if database_uri.startswith("sqlite"):
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {}
        if config_name == "development" and not os.getenv("DATABASE_URL"):
            app.logger.warning(
                "DATABASE_URL is not configured; using the local SQLite "
                "fallback instead of MySQL."
            )
    elif not app.config.get("SQLALCHEMY_ENGINE_OPTIONS"):
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = dict(
            MYSQL_ENGINE_OPTIONS
        )

    # Preserve readable Unicode in JSON responses for the five UI languages.
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    app.config["JSON_AS_ASCII"] = False


def _register_frontend_routes(app: Flask) -> None:
    """Serve the existing frontend files without moving or rewriting them."""

    @app.get("/")
    def serve_index():
        return send_from_directory(
            str(PROJECT_ROOT), "index.html", mimetype="text/html"
        )

    @app.get("/style.css")
    def serve_stylesheet():
        return send_from_directory(
            str(PROJECT_ROOT), "style.css", mimetype="text/css"
        )

    @app.get("/script.js")
    def serve_script():
        return send_from_directory(
            str(PROJECT_ROOT),
            "script.js",
            mimetype="application/javascript",
        )

    @app.get("/api.js")
    def serve_api_adapter():
        # Same-origin API client loaded by index.html before script.js.
        return send_from_directory(
            str(PROJECT_ROOT),
            "api.js",
            mimetype="application/javascript",
        )

    @app.get("/images/<path:filename>")
    def serve_image(filename: str):
        extension = Path(filename).suffix.lower()
        mimetype = IMAGE_MIME_TYPES.get(extension)
        if not mimetype:
            abort(404)
        return send_from_directory(
            str(PROJECT_ROOT / "images"),
            filename,
            mimetype=mimetype,
        )

    @app.get("/media/<path:key>")
    def serve_uploaded_media(key: str):
        """Serve locally stored uploads; R2 objects use their public URL."""

        if app.config.get("MEDIA_STORAGE_BACKEND") != "local":
            abort(404)
        if not storage_key_is_safe(key):
            abort(404)
        response = send_from_directory(
            str(app.config["MEDIA_LOCAL_ROOT"]),
            key,
            mimetype=content_type_for_key(key),
            conditional=True,
        )
        response.headers["Cache-Control"] = CACHE_CONTROL
        return response


def _register_security_headers(app: Flask) -> None:
    """Add conservative security headers without breaking the frontend."""

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(self)"
        )
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response


def create_app(config_name: str | None = None) -> Flask:
    """Create and configure the FoodBridge Flask application."""

    selected_config = (
        config_name
        or os.getenv("FLASK_ENV")
        or os.getenv("FLASK_CONFIG")
        or "development"
    )
    selected_config = selected_config.strip().lower()

    if selected_config not in CONFIG_MAP:
        raise ValueError(
            f"Unknown configuration '{selected_config}'. "
            f"Choose one of: {', '.join(sorted(CONFIG_MAP))}."
        )

    app = Flask(
        __name__,
        instance_relative_config=True,
        static_folder=None,
    )
    app.config.from_object(get_config(selected_config))

    os.makedirs(app.instance_path, exist_ok=True)

    _configure_logging(app)
    _apply_runtime_config(app, selected_config)

    # Prepare database, migration, authentication, and CSRF support.
    # No tables are created here.
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    register_cli(app)

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(domain_bp)
    register_error_handlers(app)
    register_cors(app)
    _register_frontend_routes(app)
    _register_security_headers(app)

    # Tests inspect suppressed messages through this list. Production never
    # retains message bodies in memory.
    app.extensions["foodbridge_mail_outbox"] = []

    app.logger.info(
        "FoodBridge backend initialized | env=%s | debug=%s",
        selected_config,
        app.debug,
    )
    app.logger.info("Serving existing frontend from %s", PROJECT_ROOT)

    return app
