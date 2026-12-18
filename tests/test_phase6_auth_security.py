"""Phase 6 Stage 1 authentication, token, and rate-limit tests."""

from __future__ import annotations

import re
import unittest
from datetime import timedelta
from unittest.mock import patch

from app import create_app
from app.config import ProductionConfig
from app.errors import json_error
from app.extensions import db
from app.mail import MailDeliveryError
from app.models import AuthThrottle, AuthToken, User
from app.models.base import utcnow
from app.security.rate_limit import client_ip
from app.security.tokens import hash_token


class Phase6AuthTestCase(unittest.TestCase):
    """Shared SQLite setup with Phase 6 security behavior enabled."""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")
        cls.default_limits = {
            scope: dict(settings)
            for scope, settings in cls.app.config["AUTH_RATE_LIMITS"].items()
        }

    def setUp(self):
        with self.app.app_context():
            db.drop_all()
            db.create_all()
        self.app.config.update(
            AUTH_RATE_LIMIT_ENABLED=True,
            AUTH_RATE_LIMITS={
                scope: dict(settings)
                for scope, settings in self.default_limits.items()
            },
            APP_BASE_URL="http://localhost",
            EMAIL_VERIFICATION_TOKEN_TTL_SECONDS=86400,
            PASSWORD_RESET_TOKEN_TTL_SECONDS=3600,
            MAIL_SUPPRESS_SEND=True,
        )
        self.app.extensions["foodbridge_mail_outbox"].clear()
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    # ------------------------------------------------------------------
    # Request helpers
    # ------------------------------------------------------------------
    def register(self, **overrides):
        payload = {
            "email": "user@example.com",
            "password": "longpassword1",
            "full_name": "Test User",
            "role": "donor",
        }
        payload.update(overrides)
        return self.client.post("/api/v1/auth/register", json=payload)

    def login(
        self,
        email="user@example.com",
        password="longpassword1",
        headers=None,
    ):
        return self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
            headers=headers,
        )

    def create_user(
        self,
        email="user@example.com",
        password="longpassword1",
        full_name="Test User",
        role="donor",
        verified=True,
        is_active=True,
    ):
        with self.app.app_context():
            user = User(
                email=email,
                full_name=full_name,
                role=role,
                is_active=is_active,
            )
            user.set_password(password)
            if verified:
                user.mark_email_verified()
            db.session.add(user)
            db.session.commit()
            return user.id

    # ------------------------------------------------------------------
    # Database and mail inspection helpers
    # ------------------------------------------------------------------
    def mail_messages(self):
        return self.app.extensions["foodbridge_mail_outbox"]

    def mail_count(self):
        return len(self.mail_messages())

    def token_from_mail(self, kind=None):
        pattern = re.compile(r"#(verify|reset)=([A-Za-z0-9_\-]+)")
        for message in reversed(self.mail_messages()):
            for body in (message["text"], message["html"]):
                for match in pattern.finditer(body):
                    if kind is None or match.group(1) == kind:
                        return match.group(2)
        self.fail(f"No {kind or 'authentication'} token found in mail.")

    def user_values(self, email="user@example.com"):
        with self.app.app_context():
            user = db.session.execute(
                db.select(User).where(User.email == email)
            ).scalar_one()
            return {
                "id": user.id,
                "email_verified": user.email_verified,
                "email_verified_at": user.email_verified_at,
                "auth_version": user.auth_version,
                "is_active": user.is_active,
                "password_hash": user.password_hash,
            }

    def token_records(self, purpose=None):
        with self.app.app_context():
            statement = db.select(AuthToken)
            if purpose:
                statement = statement.where(AuthToken.purpose == purpose)
            records = db.session.execute(
                statement.order_by(AuthToken.id)
            ).scalars().all()
            return [
                {
                    "id": record.id,
                    "user_id": record.user_id,
                    "purpose": record.purpose,
                    "token_hash": record.token_hash,
                    "expires_at": record.expires_at,
                    "used_at": record.used_at,
                }
                for record in records
            ]

    def latest_token(self, purpose):
        records = self.token_records(purpose)
        return records[-1] if records else None

    def throttle_rows(self, scope=None):
        with self.app.app_context():
            statement = db.select(AuthThrottle)
            if scope:
                statement = statement.where(AuthThrottle.scope == scope)
            rows = db.session.execute(statement).scalars().all()
            return [
                {
                    "scope": row.scope,
                    "key_hash": row.key_hash,
                    "attempts": row.attempts,
                    "blocked_until": row.blocked_until,
                    "window_started_at": row.window_started_at,
                }
                for row in rows
            ]


class EmailVerificationTest(Phase6AuthTestCase):
    def test_registration_creates_unverified_account_and_hashed_token(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["user"]["email_verified"])
        self.assertTrue(payload["verification_email_sent"])
        self.assertEqual(self.mail_count(), 1)
        self.assertIn("Verify", self.mail_messages()[0]["subject"])
        self.assertIn("#verify=", self.mail_messages()[0]["text"])

        values = self.user_values()
        self.assertFalse(values["email_verified"])
        self.assertIsNone(values["email_verified_at"])
        self.assertEqual(values["auth_version"], 0)
        self.assertFalse(values["password_hash"].endswith("longpassword1"))

        token = self.token_from_mail("verify")
        record = self.latest_token("email_verification")
        self.assertIsNotNone(record)
        self.assertNotEqual(record["token_hash"], token)
        with self.app.app_context():
            self.assertEqual(record["token_hash"], hash_token(token))
        self.assertIsNone(record["used_at"])
        self.assertGreater(
            record["expires_at"], utcnow() + timedelta(hours=23)
        )

    def test_verification_marks_email_and_token_is_single_use(self):
        self.register()
        token = self.token_from_mail("verify")

        response = self.client.post(
            "/api/v1/auth/verify-email", json={"token": token}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["message"], "Email verified.")

        values = self.user_values()
        self.assertTrue(values["email_verified"])
        self.assertIsNotNone(values["email_verified_at"])
        record = self.latest_token("email_verification")
        self.assertIsNotNone(record["used_at"])

        replay = self.client.post(
            "/api/v1/auth/verify-email", json={"token": token}
        )
        self.assertEqual(replay.status_code, 400)
        self.assertEqual(
            replay.get_json()["error"]["code"],
            "INVALID_OR_EXPIRED_TOKEN",
        )

    def test_expired_verification_token_is_rejected(self):
        self.register()
        token = self.token_from_mail("verify")

        with self.app.app_context():
            record = db.session.execute(
                db.select(AuthToken).where(
                    AuthToken.purpose == "email_verification"
                )
            ).scalar_one()
            record.expires_at = utcnow() - timedelta(seconds=1)
            db.session.commit()

        response = self.client.post(
            "/api/v1/auth/verify-email", json={"token": token}
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "INVALID_OR_EXPIRED_TOKEN",
        )
        self.assertFalse(self.user_values()["email_verified"])

    def test_verification_token_cannot_reset_password(self):
        self.register()
        token = self.token_from_mail("verify")

        response = self.client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "replacementpass2"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "INVALID_OR_EXPIRED_TOKEN",
        )
        self.assertTrue(
            self.user_values()["password_hash"].startswith("scrypt:")
        )
        with self.app.app_context():
            user = db.session.execute(db.select(User)).scalar_one()
            self.assertTrue(user.check_password("longpassword1"))
            self.assertFalse(user.check_password("replacementpass2"))

        # The rejected reset did not consume the verification token.
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/verify-email", json={"token": token}
            ).status_code,
            200,
        )

    def test_resend_verification_rotates_the_previous_link(self):
        self.register()
        first_token = self.token_from_mail("verify")

        response = self.client.post(
            "/api/v1/auth/resend-verification",
            json={"email": "user@example.com"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.mail_count(), 2)
        second_token = self.token_from_mail("verify")
        self.assertNotEqual(first_token, second_token)
        first_record, second_record = self.token_records(
            "email_verification"
        )
        self.assertIsNotNone(first_record["used_at"])
        self.assertIsNone(second_record["used_at"])

        old_link = self.client.post(
            "/api/v1/auth/verify-email", json={"token": first_token}
        )
        new_link = self.client.post(
            "/api/v1/auth/verify-email", json={"token": second_token}
        )
        self.assertEqual(old_link.status_code, 400)
        self.assertEqual(new_link.status_code, 200)

    def test_resend_verification_does_not_reveal_account_state(self):
        unknown = self.client.post(
            "/api/v1/auth/resend-verification",
            json={"email": "nobody@example.com"},
        )
        self.assertEqual(unknown.status_code, 200)
        self.assertEqual(self.mail_count(), 0)

        self.create_user(verified=True)
        verified = self.client.post(
            "/api/v1/auth/resend-verification",
            json={"email": "user@example.com"},
        )
        self.assertEqual(verified.status_code, 200)
        self.assertEqual(self.mail_count(), 0)

        self.create_user(email="waiting@example.com", verified=False)
        waiting = self.client.post(
            "/api/v1/auth/resend-verification",
            json={"email": "waiting@example.com"},
        )
        self.assertEqual(waiting.status_code, 200)
        self.assertEqual(self.mail_count(), 1)
        self.assertIn("#verify=", self.mail_messages()[0]["text"])

    def test_resend_verification_is_rate_limited(self):
        responses = [
            self.client.post(
                "/api/v1/auth/resend-verification",
                json={"email": "nobody@example.com"},
            )
            for _ in range(4)
        ]

        self.assertEqual(
            [response.status_code for response in responses],
            [200, 200, 200, 429],
        )
        blocked = responses[-1]
        self.assertEqual(blocked.get_json()["error"]["code"], "RATE_LIMITED")
        self.assertGreaterEqual(int(blocked.headers["Retry-After"]), 1)
        self.assertEqual(self.mail_count(), 0)

    def test_verification_email_failure_does_not_expose_details(self):
        with patch(
            "app.auth.emails.send_email",
            side_effect=MailDeliveryError("offline"),
        ):
            response = self.register()

        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.get_json()["verification_email_sent"])
        self.assertEqual(self.mail_count(), 0)
        self.assertFalse(self.user_values()["email_verified"])
        self.assertEqual(len(self.token_records("email_verification")), 1)


class PasswordResetTest(Phase6AuthTestCase):
    def test_forgot_password_is_private_for_unknown_and_known_accounts(self):
        unknown = self.client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "nobody@example.com"},
        )
        self.assertEqual(unknown.status_code, 200)
        self.assertEqual(self.mail_count(), 0)

        self.create_user(verified=False)
        known = self.client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "user@example.com"},
        )
        self.assertEqual(known.status_code, 200)
        self.assertEqual(
            known.get_json()["message"], unknown.get_json()["message"]
        )
        self.assertEqual(self.mail_count(), 1)
        self.assertIn("#reset=", self.mail_messages()[0]["text"])
        self.assertEqual(
            self.latest_token("password_reset")["purpose"], "password_reset"
        )

    def test_forgot_password_is_rate_limited(self):
        responses = [
            self.client.post(
                "/api/v1/auth/forgot-password",
                json={"email": "nobody@example.com"},
            )
            for _ in range(4)
        ]

        self.assertEqual(
            [response.status_code for response in responses],
            [200, 200, 200, 429],
        )
        self.assertEqual(
            responses[-1].get_json()["error"]["code"], "RATE_LIMITED"
        )
        self.assertGreaterEqual(
            int(responses[-1].headers["Retry-After"]), 1
        )

    def test_reset_changes_password_verifies_email_and_revokes_session(self):
        self.create_user(verified=False)
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 200)

        self.client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "user@example.com"},
        )
        token = self.token_from_mail("reset")
        response = self.client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "replacementpass2"},
        )

        self.assertEqual(response.status_code, 200)
        values = self.user_values()
        self.assertTrue(values["email_verified"])
        self.assertEqual(values["auth_version"], 1)
        with self.app.app_context():
            user = db.session.execute(db.select(User)).scalar_one()
            self.assertTrue(user.check_password("replacementpass2"))
            self.assertFalse(user.check_password("longpassword1"))
        self.assertTrue(
            all(
                record["used_at"] is not None
                for record in self.token_records()
            )
        )

        # The session issued before the reset no longer maps to the account.
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)
        self.assertEqual(self.login(password="longpassword1").status_code, 401)
        self.assertEqual(
            self.login(password="replacementpass2").status_code, 200
        )

    def test_reset_rejects_weak_password_without_consuming_token(self):
        self.create_user()
        self.client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "user@example.com"},
        )
        token = self.token_from_mail("reset")

        weak = self.client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "short1"},
        )
        self.assertEqual(weak.status_code, 422)
        self.assertIn("password", weak.get_json()["error"]["fields"])
        self.assertIsNone(self.latest_token("password_reset")["used_at"])
        with self.app.app_context():
            self.assertTrue(
                db.session.execute(db.select(User)).scalar_one().check_password(
                    "longpassword1"
                )
            )

        strong = self.client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "replacementpass2"},
        )
        self.assertEqual(strong.status_code, 200)
        replay = self.client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "anotherpassword3"},
        )
        self.assertEqual(replay.status_code, 400)

    def test_expired_reset_token_is_rejected(self):
        self.create_user()
        self.client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "user@example.com"},
        )
        token = self.token_from_mail("reset")

        with self.app.app_context():
            record = db.session.execute(
                db.select(AuthToken).where(
                    AuthToken.purpose == "password_reset"
                )
            ).scalar_one()
            record.expires_at = utcnow() - timedelta(seconds=1)
            db.session.commit()

        response = self.client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "replacementpass2"},
        )
        self.assertEqual(response.status_code, 400)
        with self.app.app_context():
            self.assertTrue(
                db.session.execute(db.select(User)).scalar_one().check_password(
                    "longpassword1"
                )
            )

    def test_reset_invalidates_outstanding_verification_tokens(self):
        self.register()
        verification_token = self.token_from_mail("verify")
        self.client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "user@example.com"},
        )
        reset_token = self.token_from_mail("reset")

        self.assertEqual(
            self.client.post(
                "/api/v1/auth/reset-password",
                json={
                    "token": reset_token,
                    "password": "replacementpass2",
                },
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/verify-email",
                json={"token": verification_token},
            ).status_code,
            400,
        )
        # A reset proves control of the mailbox, so the account is verified.
        self.assertTrue(self.user_values()["email_verified"])


class LoginRateLimitTest(Phase6AuthTestCase):
    def test_failed_logins_lock_the_account_with_retry_after(self):
        self.create_user()

        failures = [self.login(password="wrongpassword1") for _ in range(5)]
        self.assertEqual(
            [response.status_code for response in failures],
            [401, 401, 401, 401, 401],
        )

        blocked = self.login()
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(
            blocked.get_json()["error"]["code"], "RATE_LIMITED"
        )
        retry_after = int(blocked.headers["Retry-After"])
        self.assertGreaterEqual(retry_after, 1)
        self.assertLessEqual(retry_after, 15 * 60)

        rows = self.throttle_rows("login_email")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["attempts"], 5)
        self.assertIsNotNone(rows[0]["blocked_until"])
        self.assertEqual(len(rows[0]["key_hash"]), 64)
        self.assertNotIn("user@example.com", rows[0]["key_hash"])

        # A successful login is possible once the lockout window passes.
        with self.app.app_context():
            row = db.session.execute(
                db.select(AuthThrottle).where(
                    AuthThrottle.scope == "login_email"
                )
            ).scalar_one()
            row.window_started_at = utcnow() - timedelta(seconds=901)
            row.blocked_until = utcnow() - timedelta(seconds=1)
            db.session.commit()

        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.throttle_rows("login_email"), [])

    def test_successful_login_clears_failed_email_attempts(self):
        self.create_user()
        for _ in range(4):
            self.assertEqual(
                self.login(password="wrongpassword1").status_code, 401
            )

        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.throttle_rows("login_email"), [])

    def test_ip_limit_applies_across_different_accounts(self):
        limits = self.app.config["AUTH_RATE_LIMITS"]
        limits["login_ip"] = {
            "max_attempts": 2,
            "window_seconds": 60,
            "lockout_seconds": 60,
        }
        limits["login_email"] = {
            "max_attempts": 100,
            "window_seconds": 60,
            "lockout_seconds": 60,
        }

        first = self.login(email="one@example.com", password="wrongpassword1")
        second = self.login(email="two@example.com", password="wrongpassword1")
        third = self.login(email="three@example.com", password="wrongpassword1")

        self.assertEqual(first.status_code, 401)
        self.assertEqual(second.status_code, 401)
        self.assertEqual(third.status_code, 429)
        self.assertEqual(
            third.get_json()["error"]["code"], "RATE_LIMITED"
        )
        self.assertGreaterEqual(int(third.headers["Retry-After"]), 1)

    def test_disabled_rate_limiting_allows_attempts_and_writes_no_rows(self):
        self.app.config["AUTH_RATE_LIMIT_ENABLED"] = False
        self.create_user()

        for _ in range(8):
            self.assertEqual(
                self.login(password="wrongpassword1").status_code, 401
            )
        self.assertEqual(self.throttle_rows(), [])

    def test_throttle_key_hashes_are_scoped(self):
        self.create_user()
        self.login(password="wrongpassword1")
        self.login(email="unknown@example.com", password="wrongpassword1")

        rows = self.throttle_rows("login_email")
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]["key_hash"], rows[1]["key_hash"])
        self.assertTrue(
            all(
                re.fullmatch(r"[0-9a-f]{64}", row["key_hash"])
                for row in rows
            )
        )

        # The client helper normalizes the test client address.
        with self.app.test_request_context(
            "/", environ_base={"REMOTE_ADDR": "127.0.0.1"}
        ):
            self.assertEqual(client_ip(), "127.0.0.1")


class SessionSecurityTest(Phase6AuthTestCase):
    def test_auth_version_change_invalidates_existing_session(self):
        user_id = self.create_user()
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 200)

        with self.app.app_context():
            user = db.session.get(User, user_id)
            user.auth_version = (user.auth_version or 0) + 1
            db.session.commit()

        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)
        self.assertEqual(self.login().status_code, 200)

    def test_rate_limited_response_sets_retry_after_header(self):
        with self.app.test_request_context("/api/v1/auth/login"):
            response, status = json_error(
                429,
                "Slow down.",
                "RATE_LIMITED",
                headers={"Retry-After": "120"},
            )
        self.assertEqual(status, 429)
        self.assertEqual(response.headers["Retry-After"], "120")


class CliSecurityTest(Phase6AuthTestCase):
    def test_create_user_command_creates_verified_account(self):
        result = self.app.test_cli_runner().invoke(
            args=["create-user", "--role", "admin"],
            input=(
                "admin@example.com\nAdmin User\n"
                "longpassword1\nlongpassword1\n"
            ),
        )

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertNotIn("longpassword1", result.output)
        self.assertTrue(self.user_values("admin@example.com")[
            "email_verified"
        ])

    def test_verify_user_command_marks_account_verified(self):
        self.create_user(email="waiting@example.com", verified=False)

        result = self.app.test_cli_runner().invoke(
            args=["verify-user", "--email", "waiting@example.com"]
        )

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Email verified", result.output)
        self.assertTrue(
            self.user_values("waiting@example.com")["email_verified"]
        )

    def test_purge_auth_data_removes_expired_rows(self):
        user_id = self.create_user()
        old = utcnow() - timedelta(days=31)
        with self.app.app_context():
            db.session.add(
                AuthToken(
                    user_id=user_id,
                    purpose="password_reset",
                    token_hash="a" * 64,
                    expires_at=utcnow() - timedelta(days=8),
                    created_at=old,
                )
            )
            db.session.add(
                AuthThrottle(
                    scope="login_email",
                    key_hash="b" * 64,
                    attempts=2,
                    window_started_at=old,
                    updated_at=old,
                )
            )
            db.session.commit()

        result = self.app.test_cli_runner().invoke(
            args=["purge-auth-data"]
        )

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.token_records(), [])
        self.assertEqual(self.throttle_rows(), [])


class ProductionEmailConfigTest(unittest.TestCase):
    """Validate production email/security settings without contacting MySQL."""

    BASE_OVERRIDES = {
        "SECRET_KEY": "s" * 64,
        "SQLALCHEMY_DATABASE_URI": (
            "mysql+pymysql://user:pass@127.0.0.1:3306/foodbridge"
        ),
        "APP_BASE_URL": "https://foodbridge.example",
        "MAIL_SUPPRESS_SEND": True,
        "SMTP_HOST": None,
        "SMTP_PORT": 587,
        "SMTP_USE_TLS": True,
        "SMTP_USE_SSL": False,
        "MEDIA_STORAGE_BACKEND": "r2",
        "R2_ACCOUNT_ID": "account-id",
        "R2_ACCESS_KEY_ID": "access-key",
        "R2_SECRET_ACCESS_KEY": "secret-key",
        "R2_BUCKET": "foodbridge-media",
        "R2_PUBLIC_BASE_URL": "https://media.foodbridge.example",
        "R2_ENDPOINT_URL": None,
    }

    def _create(self, **overrides):
        from contextlib import ExitStack

        values = dict(self.BASE_OVERRIDES)
        values.update(overrides)
        with ExitStack() as stack:
            for name, value in values.items():
                stack.enter_context(
                    patch.object(ProductionConfig, name, value)
                )
            return create_app("production")

    def test_production_requires_https_base_url(self):
        with self.assertRaisesRegex(RuntimeError, "APP_BASE_URL"):
            self._create(APP_BASE_URL="http://foodbridge.example")

    def test_production_requires_smtp_when_sending_is_enabled(self):
        with self.assertRaisesRegex(RuntimeError, "SMTP_HOST"):
            self._create(MAIL_SUPPRESS_SEND=False)

    def test_production_rejects_tls_and_ssl_together(self):
        with self.assertRaisesRegex(RuntimeError, "SMTP_USE_TLS"):
            self._create(SMTP_USE_SSL=True)

    def test_production_rejects_invalid_smtp_port(self):
        with self.assertRaisesRegex(RuntimeError, "SMTP_PORT"):
            self._create(SMTP_PORT="not-a-port")

    def test_valid_production_settings_create_the_app(self):
        app = self._create(
            MAIL_SUPPRESS_SEND=False,
            SMTP_HOST="smtp.example.com",
        )
        self.assertEqual(app.config["APP_BASE_URL"], "https://foodbridge.example")
        self.assertFalse(app.config["MAIL_SUPPRESS_SEND"])
        self.assertEqual(
            app.config["CORS_ALLOWED_ORIGINS"],
            ("https://vamsi023-ui.github.io",),
        )
        self.assertEqual(app.config["SESSION_COOKIE_SAMESITE"], "None")
        self.assertTrue(app.config["SESSION_COOKIE_SECURE"])
        self.assertTrue(app.config["SESSION_COOKIE_PARTITIONED"])
        self.assertEqual(app.config["REMEMBER_COOKIE_SAMESITE"], "None")
        self.assertTrue(app.config["REMEMBER_COOKIE_SECURE"])
        self.assertFalse(app.config["WTF_CSRF_SSL_STRICT"])

    def test_production_default_origin_can_preflight(self):
        app = self._create()
        response = app.test_client().options(
            "/api/v1/auth/login",
            base_url="https://api.example",
            headers={
                "Origin": "https://vamsi023-ui.github.io",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type, x-csrftoken",
            },
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(
            response.headers["Access-Control-Allow-Origin"],
            "https://vamsi023-ui.github.io",
        )
        self.assertEqual(
            response.headers["Access-Control-Allow-Credentials"], "true"
        )

    def test_production_accepts_exact_cors_origin_override(self):
        app = self._create(
            CORS_ALLOWED_ORIGINS=(
                "https://vamsi023-ui.github.io",
                "https://frontend.example",
            )
        )
        self.assertEqual(
            app.config["CORS_ALLOWED_ORIGINS"],
            ("https://vamsi023-ui.github.io", "https://frontend.example"),
        )

    def test_production_rejects_wildcard_or_insecure_cors_origin(self):
        for value in (
            "*",
            "http://vamsi023-ui.github.io",
            "https://vamsi023-ui.github.io/foodbridgeapp",
            "https://vamsi023-ui.github.io, *",
        ):
            with self.subTest(value=value):
                with self.assertRaisesRegex(RuntimeError, "CORS_ALLOWED_ORIGINS"):
                    self._create(CORS_ALLOWED_ORIGINS=value)


if __name__ == "__main__":
    unittest.main()
