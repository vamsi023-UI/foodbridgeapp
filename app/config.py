"""Application configuration for the FoodBridge Flask backend.

Configuration values are read from environment variables. A local ``.env``
file is loaded when present, but it is never committed or served by Flask.
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

# FoodBridge project root (the directory containing index.html).
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load .env before the configuration classes read os.environ.
# Existing environment variables always take precedence.
load_dotenv(PROJECT_ROOT / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value.strip())
    except (TypeError, ValueError):
        return default


def _env_csv(name: str) -> tuple[str, ...]:
    """Read a comma-separated environment variable as a tuple of entries."""

    raw = os.getenv(name, "")
    return tuple(part.strip() for part in raw.split(",") if part.strip())


MYSQL_ENGINE_OPTIONS = {
    "pool_pre_ping": True,
    "pool_recycle": 280,
    "pool_size": 5,
    "max_overflow": 10,
}


def _engine_options_for_uri(uri: str | None) -> dict:
    """Use MySQL pool settings only for non-SQLite databases."""

    if not uri or uri.startswith("sqlite"):
        return {}
    return dict(MYSQL_ENGINE_OPTIONS)


class BaseConfig:
    """Shared configuration."""

    ENV_NAME = "base"
    DEBUG = False
    TESTING = False

    SECRET_KEY = os.getenv("SECRET_KEY")

    # SQLAlchemy / MySQL preparation. Tables are never created at startup;
    # Flask-Migrate owns every schema change.
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = _env_bool("SQLALCHEMY_ECHO", False)
    SQLALCHEMY_ENGINE_OPTIONS = _engine_options_for_uri(
        SQLALCHEMY_DATABASE_URI
    )

    # Logging
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

    # Upload / request safeguards. A photo is limited to 5 MiB by product
    # policy; the extra MiB covers multipart framing and small form fields.
    MAX_CONTENT_LENGTH = 6 * 1024 * 1024

    # Public application URL used in verification and password-reset emails.
    # Production must override this with an absolute https:// origin.
    APP_BASE_URL = os.getenv("APP_BASE_URL", "http://127.0.0.1:5000").rstrip(
        "/"
    )
    # Only enable when a trusted reverse proxy overwrites X-Forwarded-For.
    TRUST_PROXY_HEADERS = _env_bool("TRUST_PROXY_HEADERS", False)
    # Exact frontend origins allowed to make credentialed cross-origin API
    # requests. Production sets the known GitHub Pages origin by default and
    # can override it with CORS_ALLOWED_ORIGINS.
    CORS_ALLOWED_ORIGINS = _env_csv("CORS_ALLOWED_ORIGINS")

    # Single-use email verification and password-reset links.
    EMAIL_VERIFICATION_TOKEN_TTL_SECONDS = _env_int(
        "EMAIL_VERIFICATION_TOKEN_TTL_SECONDS", 24 * 60 * 60
    )
    PASSWORD_RESET_TOKEN_TTL_SECONDS = _env_int(
        "PASSWORD_RESET_TOKEN_TTL_SECONDS", 60 * 60
    )

    # Database-backed throttling works across multiple application workers
    # without requiring Redis. Values are attempts per window, with a lockout
    # applied once the window limit is reached.
    AUTH_RATE_LIMIT_ENABLED = _env_bool("AUTH_RATE_LIMIT_ENABLED", True)
    AUTH_RATE_LIMITS = {
        "login_email": {
            "max_attempts": 5,
            "window_seconds": 15 * 60,
            "lockout_seconds": 15 * 60,
        },
        "login_ip": {
            "max_attempts": 30,
            "window_seconds": 15 * 60,
            "lockout_seconds": 15 * 60,
        },
        "forgot_email": {
            "max_attempts": 3,
            "window_seconds": 60 * 60,
            "lockout_seconds": 60 * 60,
        },
        "forgot_ip": {
            "max_attempts": 10,
            "window_seconds": 60 * 60,
            "lockout_seconds": 60 * 60,
        },
        "resend_email": {
            "max_attempts": 3,
            "window_seconds": 60 * 60,
            "lockout_seconds": 60 * 60,
        },
        "resend_ip": {
            "max_attempts": 10,
            "window_seconds": 60 * 60,
            "lockout_seconds": 60 * 60,
        },
        "verify_ip": {
            "max_attempts": 30,
            "window_seconds": 60 * 60,
            "lockout_seconds": 60 * 60,
        },
        "reset_ip": {
            "max_attempts": 20,
            "window_seconds": 60 * 60,
            "lockout_seconds": 60 * 60,
        },
    }

    # Transactional email. Development and tests suppress real delivery and
    # write messages to instance/outbox instead of contacting an SMTP server.
    MAIL_SUPPRESS_SEND = _env_bool("MAIL_SUPPRESS_SEND", True)
    MAIL_FROM = os.getenv("MAIL_FROM", "no-reply@foodbridge.local")
    MAIL_FROM_NAME = os.getenv("MAIL_FROM_NAME", "FoodBridge")
    MAIL_OUTBOX_DIR = os.getenv("MAIL_OUTBOX_DIR")
    # Best-effort workflow emails (new donation, request updates, receipts).
    EMAIL_NOTIFICATIONS_ENABLED = _env_bool(
        "EMAIL_NOTIFICATIONS_ENABLED", True
    )
    SMTP_HOST = os.getenv("SMTP_HOST")
    SMTP_PORT = _env_int("SMTP_PORT", 587)
    SMTP_USERNAME = os.getenv("SMTP_USERNAME")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")
    SMTP_USE_TLS = _env_bool("SMTP_USE_TLS", True)
    SMTP_USE_SSL = _env_bool("SMTP_USE_SSL", False)

    # Food photos. "local" is the development backend; production should use
    # Cloudflare R2 ("r2"). Images are never stored as database BLOBs.
    MEDIA_STORAGE_BACKEND = os.getenv(
        "MEDIA_STORAGE_BACKEND", "local"
    ).strip().lower()
    MEDIA_LOCAL_ROOT = os.getenv("MEDIA_LOCAL_ROOT")
    MEDIA_MAX_BYTES = _env_int("MEDIA_MAX_BYTES", 5 * 1024 * 1024)
    MEDIA_MAX_DIMENSION = _env_int("MEDIA_MAX_DIMENSION", 2400)
    MEDIA_MAX_PIXELS = _env_int("MEDIA_MAX_PIXELS", 40_000_000)
    MEDIA_USER_QUOTA_BYTES = _env_int(
        "MEDIA_USER_QUOTA_BYTES", 50 * 1024 * 1024
    )
    MEDIA_TOTAL_QUOTA_BYTES = _env_int(
        "MEDIA_TOTAL_QUOTA_BYTES", 1024 * 1024 * 1024
    )
    # A deliberate opt-in for hosts that cannot reach an object-storage
    # endpoint. Normal production deployments must use R2.
    MEDIA_ALLOW_LOCAL = _env_bool("MEDIA_ALLOW_LOCAL", False)
    R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID")
    R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID")
    R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY")
    R2_BUCKET = os.getenv("R2_BUCKET")
    R2_PUBLIC_BASE_URL = os.getenv("R2_PUBLIC_BASE_URL")
    R2_ENDPOINT_URL = os.getenv("R2_ENDPOINT_URL")

    # Session-based authentication. Cookies contain only signed session
    # identifiers and the CSRF token, never passwords or personal data.
    SESSION_COOKIE_NAME = "foodbridge_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    SESSION_REFRESH_EACH_REQUEST = True
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_PROTECTION = "strong"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = False

    # Keep Unicode responses readable (Telugu, Kannada, Tamil, Hindi).
    JSON_AS_ASCII = False
    JSON_SORT_KEYS = False

    # CSRF protection is enabled for every unsafe request. Testing overrides
    # this so API tests do not need to fetch a token for every request.
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600


class DevelopmentConfig(BaseConfig):
    """Local development configuration.

    If DATABASE_URL is not configured, the application falls back to a local
    SQLite file so the app can run without MySQL. Tables are never created
    automatically.
    """

    ENV_NAME = "development"
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = (
        os.getenv("DATABASE_URL") or "sqlite:///foodbridge_dev.sqlite3"
    )
    SQLALCHEMY_ENGINE_OPTIONS = _engine_options_for_uri(
        os.getenv("DATABASE_URL")
    )


class TestingConfig(BaseConfig):
    """Fast, isolated configuration for the normal automated test suite."""

    ENV_NAME = "testing"
    TESTING = True
    DEBUG = False
    SECRET_KEY = os.getenv("TEST_SECRET_KEY", "foodbridge-test-only-secret")
    TEST_MYSQL_URL = os.getenv("TEST_MYSQL_URL")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "TEST_DATABASE_URL", "sqlite:///:memory:"
    )
    SQLALCHEMY_ENGINE_OPTIONS = _engine_options_for_uri(
        os.getenv("TEST_DATABASE_URL")
    )
    WTF_CSRF_ENABLED = False
    PROPAGATE_EXCEPTIONS = True
    APP_BASE_URL = "http://localhost"
    # Rate-limit behavior is enabled explicitly by the Phase 6 security
    # tests so older suites can exercise authentication without collisions.
    AUTH_RATE_LIMIT_ENABLED = False
    MAIL_SUPPRESS_SEND = True
    # Tests never contact cloud storage; media tests point this at a temporary
    # directory.
    MEDIA_STORAGE_BACKEND = "local"


class TestingMySQLConfig(TestingConfig):
    """Optional integration configuration for the foodbridge_test database."""

    ENV_NAME = "testing_mysql"
    SQLALCHEMY_DATABASE_URI = os.getenv("TEST_MYSQL_URL")
    SQLALCHEMY_ENGINE_OPTIONS = _engine_options_for_uri(
        os.getenv("TEST_MYSQL_URL")
    )


class ProductionConfig(BaseConfig):
    """Production configuration.

    SECRET_KEY and DATABASE_URL are required and validated by create_app().
    """

    ENV_NAME = "production"
    DEBUG = False
    SECRET_KEY = os.getenv("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    SQLALCHEMY_ENGINE_OPTIONS = _engine_options_for_uri(
        os.getenv("DATABASE_URL")
    )
    APP_BASE_URL = os.getenv("APP_BASE_URL")
    CORS_ALLOWED_ORIGINS = _env_csv("CORS_ALLOWED_ORIGINS") or (
        "https://vamsi023-ui.github.io",
    )
    # The production frontend is served from GitHub Pages on a different
    # origin. Flask-WTF's default strict Referer check compares the Referer
    # with this API host and would reject every HTTPS cross-origin write. CSRF
    # tokens remain mandatory, and app.security.cors rejects foreign Origins.
    WTF_CSRF_SSL_STRICT = False
    SESSION_COOKIE_SECURE = True
    # The static frontend runs on GitHub Pages, a different site from the
    # alwaysdata backend. Cross-site XHR needs SameSite=None and Secure; the
    # Partitioned attribute keeps the session usable where CHIPS is supported.
    SESSION_COOKIE_SAMESITE = "None"
    SESSION_COOKIE_PARTITIONED = True
    REMEMBER_COOKIE_SECURE = True
    REMEMBER_COOKIE_SAMESITE = "None"
    PREFERRED_URL_SCHEME = "https"
    # Production sends real email unless explicitly suppressed for an
    # isolated staging environment.
    MAIL_SUPPRESS_SEND = _env_bool("MAIL_SUPPRESS_SEND", False)


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "testing_mysql": TestingMySQLConfig,
    "production": ProductionConfig,
}


def get_config(name: str):
    """Return a configuration class by name."""

    key = (name or "development").strip().lower()
    if key not in CONFIG_MAP:
        raise ValueError(
            f"Unknown configuration '{name}'. "
            f"Choose one of: {', '.join(sorted(CONFIG_MAP))}."
        )
    return CONFIG_MAP[key]
