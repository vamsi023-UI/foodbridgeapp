"""Generate, hash, and consume single-use account tokens."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Optional

from flask import current_app
from sqlalchemy import delete, update

from ..extensions import db
from ..models import AuthToken
from ..models.base import utcnow
from ..models.auth_token import (
    AUTH_TOKEN_PURPOSES,
    EMAIL_VERIFICATION_PURPOSE,
    PASSWORD_RESET_PURPOSE,
)

TOKEN_BYTES = 32
MAX_TOKEN_LENGTH = 256
TOKEN_RETENTION = timedelta(days=7)
THROTTLE_RETENTION = timedelta(days=30)


def _secret() -> bytes:
    """Return the application secret used as the token HMAC key."""

    return str(current_app.config["SECRET_KEY"]).encode("utf-8")


def generate_token() -> str:
    """Return a URL-safe random token with 256 bits of entropy."""

    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(token: str) -> str:
    """Return the stored HMAC-SHA256 digest for a plaintext token."""

    return hmac.new(
        _secret(), token.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def normalize_token(value: object) -> Optional[str]:
    """Validate the shape of a token received from an email link."""

    if not isinstance(value, str):
        return None
    token = value.strip()
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return None
    if any(ord(character) < 0x21 or ord(character) > 0x7E for character in token):
        return None
    return token


def issue_token(
    user_id: int,
    purpose: str,
    ttl_seconds: int,
    requested_ip: str | None = None,
) -> tuple[str, AuthToken]:
    """Create a new token and invalidate earlier unused tokens.

    The caller owns the transaction and must commit after this function.
    """

    if purpose not in AUTH_TOKEN_PURPOSES:
        raise ValueError("Unsupported authentication token purpose.")
    if ttl_seconds <= 0:
        raise ValueError("Token lifetime must be positive.")

    now = utcnow()
    db.session.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user_id,
            AuthToken.purpose == purpose,
            AuthToken.used_at.is_(None),
        )
        .values(used_at=now)
    )

    token = generate_token()
    record = AuthToken(
        user_id=user_id,
        purpose=purpose,
        token_hash=hash_token(token),
        expires_at=now + timedelta(seconds=ttl_seconds),
        requested_ip=requested_ip or None,
    )
    db.session.add(record)
    return token, record


def find_valid_token(token: str, purpose: str) -> AuthToken | None:
    """Return an unused, unexpired token record without consuming it."""

    if purpose not in AUTH_TOKEN_PURPOSES:
        return None
    if normalize_token(token) is None:
        return None

    statement = db.select(AuthToken).where(
        AuthToken.token_hash == hash_token(token),
        AuthToken.purpose == purpose,
        AuthToken.used_at.is_(None),
    )
    if db.engine.dialect.name != "sqlite":
        statement = statement.with_for_update()
    record = db.session.execute(statement).scalar_one_or_none()
    if record is None or record.expires_at <= utcnow():
        return None
    return record


def consume_token(record: AuthToken) -> None:
    """Mark a token as used exactly once."""

    if record.used_at is None:
        record.used_at = utcnow()


def invalidate_user_tokens(
    user_id: int, purpose: str | None = None
) -> int:
    """Invalidate every unused token for a user, optionally by purpose."""

    statement = update(AuthToken).where(
        AuthToken.user_id == user_id,
        AuthToken.used_at.is_(None),
    )
    if purpose is not None:
        statement = statement.where(AuthToken.purpose == purpose)
    result = db.session.execute(statement.values(used_at=utcnow()))
    return int(result.rowcount or 0)


def purge_expired_tokens(now: datetime | None = None) -> int:
    """Delete spent or long-expired token rows."""

    cutoff = (now or utcnow()) - TOKEN_RETENTION
    result = db.session.execute(
        delete(AuthToken).where(
            (AuthToken.expires_at < cutoff)
            | (AuthToken.used_at < cutoff)
        )
    )
    db.session.commit()
    return int(result.rowcount or 0)
