"""Database-backed authentication throttling.

The counters live in MySQL so limits remain effective across multiple WSGI
workers and application restarts. Email addresses and IP addresses are stored
only as keyed HMAC digests.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Mapping

from flask import current_app, request
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from ..errors import json_error
from ..extensions import db
from ..models import AuthThrottle
from ..models.base import utcnow

THROTTLE_RETENTION = timedelta(days=30)


@dataclass(frozen=True)
class RateLimitDecision:
    """The result of checking or recording a throttled action."""

    allowed: bool
    retry_after: int = 0


ALLOWED = RateLimitDecision(allowed=True)


def _limits() -> Mapping[str, Mapping[str, int]]:
    return current_app.config.get("AUTH_RATE_LIMITS", {}) or {}


def _settings(scope: str) -> Mapping[str, int] | None:
    return _limits().get(scope)


def _enabled() -> bool:
    return bool(current_app.config.get("AUTH_RATE_LIMIT_ENABLED", True))


def _secret() -> bytes:
    return str(current_app.config["SECRET_KEY"]).encode("utf-8")


def _key_hash(scope: str, key: str) -> str:
    return hmac.new(
        _secret(), f"{scope}\0{key}".encode("utf-8"), hashlib.sha256
    ).hexdigest()


def client_ip() -> str:
    """Return the client address, honoring a proxy only when configured."""

    remote = request.remote_addr or "unknown"
    if current_app.config.get("TRUST_PROXY_HEADERS"):
        forwarded = request.headers.get("X-Forwarded-For", "")
        candidate = forwarded.split(",", 1)[0].strip()
        if candidate:
            try:
                return str(ipaddress.ip_address(candidate))
            except ValueError:
                pass
    try:
        return str(ipaddress.ip_address(remote))
    except ValueError:
        return remote[:45]


def _record_for(scope: str, key: str) -> AuthThrottle | None:
    statement = db.select(AuthThrottle).where(
        AuthThrottle.scope == scope,
        AuthThrottle.key_hash == _key_hash(scope, key),
    )
    if db.engine.dialect.name != "sqlite":
        statement = statement.with_for_update()
    return db.session.execute(statement).scalar_one_or_none()


def _reset_window(
    record: AuthThrottle,
    settings: Mapping[str, int],
    now: datetime,
) -> None:
    window = timedelta(seconds=settings["window_seconds"])
    if now >= record.window_started_at + window:
        record.window_started_at = now
        record.attempts = 0
        record.blocked_until = None


def _decision(
    record: AuthThrottle,
    settings: Mapping[str, int],
    now: datetime,
) -> RateLimitDecision:
    if record.blocked_until and record.blocked_until > now:
        return RateLimitDecision(
            allowed=False,
            retry_after=max(
                1, int((record.blocked_until - now).total_seconds())
            ),
        )
    if record.attempts >= settings["max_attempts"]:
        return RateLimitDecision(
            allowed=False,
            retry_after=max(
                1,
                settings["lockout_seconds"],
            ),
        )
    return ALLOWED


def check_limit(scope: str, key: str) -> RateLimitDecision:
    """Check whether an action is currently blocked without counting it."""

    if not _enabled():
        return ALLOWED
    settings = _settings(scope)
    if not settings:
        return ALLOWED

    record = _record_for(scope, key)
    if record is None:
        return ALLOWED

    now = utcnow()
    _reset_window(record, settings, now)
    if record.blocked_until and record.blocked_until > now:
        return _decision(record, settings, now)
    if record.attempts >= settings["max_attempts"]:
        if record.blocked_until is None:
            record.blocked_until = now + timedelta(
                seconds=settings["lockout_seconds"]
            )
            record.updated_at = now
            db.session.commit()
        return _decision(record, settings, now)

    db.session.commit()
    return ALLOWED


def _increment(scope: str, key: str) -> RateLimitDecision:
    """Increment a counter atomically and return the resulting decision."""

    settings = _settings(scope)
    if not settings:
        return ALLOWED

    now = utcnow()
    record = _record_for(scope, key)

    if record is None:
        record = AuthThrottle(
            scope=scope,
            key_hash=_key_hash(scope, key),
            attempts=1,
            window_started_at=now,
            updated_at=now,
        )
        db.session.add(record)
        try:
            db.session.commit()
        except IntegrityError:
            # Another worker created the same counter between the lookup and
            # this insert. Retry against the existing row.
            db.session.rollback()
            record = _record_for(scope, key)
            if record is None:
                raise
            _reset_window(record, settings, now)
            record.attempts += 1
            record.updated_at = now
            if record.attempts >= settings["max_attempts"]:
                record.blocked_until = now + timedelta(
                    seconds=settings["lockout_seconds"]
                )
            db.session.commit()
            if record.attempts > settings["max_attempts"]:
                return _decision(record, settings, now)
            return ALLOWED
    else:
        _reset_window(record, settings, now)
        record.attempts += 1
        record.updated_at = now
        if record.attempts >= settings["max_attempts"]:
            record.blocked_until = now + timedelta(
                seconds=settings["lockout_seconds"]
            )
        db.session.commit()

    if record.attempts > settings["max_attempts"]:
        return _decision(record, settings, now)
    return ALLOWED


def record_failure(scope: str, key: str) -> RateLimitDecision:
    """Count a failed authentication attempt."""

    if not _enabled() or not _settings(scope):
        return ALLOWED
    return _increment(scope, key)


def record_attempt(scope: str, key: str) -> RateLimitDecision:
    """Count an attempt before performing a token action."""

    if not _enabled() or not _settings(scope):
        return ALLOWED
    return _increment(scope, key)


def clear_limit(scope: str, key: str) -> None:
    """Remove a counter after a successful, trusted action."""

    if not _enabled() or not _settings(scope):
        return
    db.session.execute(
        delete(AuthThrottle).where(
            AuthThrottle.scope == scope,
            AuthThrottle.key_hash == _key_hash(scope, key),
        )
    )
    db.session.commit()


def purge_expired_throttles(now: datetime | None = None) -> int:
    """Delete counters that have been idle beyond the retention period."""

    cutoff = (now or utcnow()) - THROTTLE_RETENTION
    result = db.session.execute(
        delete(AuthThrottle).where(AuthThrottle.updated_at < cutoff)
    )
    db.session.commit()
    return int(result.rowcount or 0)


def rate_limited_response(decision: RateLimitDecision):
    """Return the standard 429 envelope with a Retry-After header."""

    return json_error(
        429,
        "Too many attempts. Please try again later.",
        "RATE_LIMITED",
        headers={"Retry-After": str(max(1, decision.retry_after))},
    )
