"""Phase 3 authentication, session, CSRF, and CLI tests."""

from __future__ import annotations

import unittest
from datetime import timedelta

from sqlalchemy.exc import IntegrityError

from app import create_app
from app.config import ProductionConfig
from app.extensions import db
from app.models import User


class AuthTestCase(unittest.TestCase):
    """Shared SQLite setup and helpers for authentication tests."""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")

    def setUp(self):
        with self.app.app_context():
            db.drop_all()
            db.create_all()
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def register(self, headers=None, **overrides):
        payload = {
            "email": "user@example.com",
            "password": "longpassword1",
            "full_name": "Test User",
            "role": "donor",
        }
        payload.update(overrides)
        return self.client.post(
            "/api/v1/auth/register",
            json=payload,
            headers=headers,
        )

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
            db.session.add(user)
            db.session.commit()
            return user.id

    def user_count(self):
        with self.app.app_context():
            return db.session.scalar(
                db.select(db.func.count()).select_from(User)
            )


class UserModelTest(AuthTestCase):
    def test_password_is_hashed_and_verifiable(self):
        user_id = self.create_user()

        with self.app.app_context():
            user = db.session.get(User, user_id)
            self.assertNotEqual(user.password_hash, "longpassword1")
            self.assertTrue(user.password_hash.startswith("scrypt:"))
            self.assertTrue(user.check_password("longpassword1"))
            self.assertFalse(user.check_password("wrongpassword1"))

    def test_public_dict_excludes_password_hash(self):
        user_id = self.create_user()

        with self.app.app_context():
            payload = db.session.get(User, user_id).to_public_dict()

        self.assertNotIn("password_hash", payload)
        self.assertNotIn("password", payload)
        self.assertEqual(payload["email"], "user@example.com")
        self.assertEqual(payload["role"], "donor")
        self.assertTrue(payload["is_active"])

    def test_defaults_are_applied(self):
        with self.app.app_context():
            user = User(
                email="default@example.com",
                full_name="Default User",
                password_hash="placeholder",
            )
            db.session.add(user)
            db.session.commit()

            self.assertEqual(user.role, "donor")
            self.assertTrue(user.is_active)

    def test_duplicate_email_is_rejected(self):
        self.create_user()

        with self.app.app_context():
            db.session.add(
                User(
                    email="user@example.com",
                    full_name="Other User",
                    password_hash="placeholder",
                )
            )
            with self.assertRaises(IntegrityError):
                db.session.commit()
            db.session.rollback()

    def test_invalid_role_is_rejected(self):
        with self.app.app_context():
            db.session.add(
                User(
                    email="bad-role@example.com",
                    full_name="Bad Role",
                    role="superuser",
                    password_hash="placeholder",
                )
            )
            with self.assertRaises(IntegrityError):
                db.session.commit()
            db.session.rollback()


class RegistrationTest(AuthTestCase):
    def test_register_creates_account_without_session(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertNotIn("password_hash", payload["user"])
        self.assertEqual(payload["user"]["email"], "user@example.com")

        with self.app.app_context():
            user = db.session.execute(
                db.select(User).where(User.email == "user@example.com")
            ).scalar_one()
            self.assertTrue(user.check_password("longpassword1"))
            self.assertNotEqual(user.password_hash, "longpassword1")

        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

    def test_register_normalizes_email(self):
        response = self.register(email="  User@Example.COM  ")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.get_json()["user"]["email"], "user@example.com"
        )

    def test_register_defaults_to_donor(self):
        response = self.register(role=None)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["user"]["role"], "donor")

    def test_register_allows_ngo_and_volunteer(self):
        for role in ("ngo", "volunteer"):
            with self.subTest(role=role):
                response = self.register(
                    email=f"{role}@example.com",
                    role=role,
                )
                self.assertEqual(response.status_code, 201)
                self.assertEqual(
                    response.get_json()["user"]["role"], role
                )

    def test_register_rejects_admin_role(self):
        response = self.register(role="admin")

        self.assertEqual(response.status_code, 422)
        self.assertIn(
            "role", response.get_json()["error"]["fields"]
        )

    def test_register_rejects_duplicate_email_case_insensitively(self):
        self.assertEqual(
            self.register(email="User@Example.com").status_code, 201
        )

        response = self.register(email="user@example.com")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "EMAIL_ALREADY_REGISTERED",
        )

    def test_register_validation_errors(self):
        cases = (
            ({"email": None}, "email"),
            ({"email": "not-an-email"}, "email"),
            ({"email": "a" * 250 + "@example.com"}, "email"),
            ({"full_name": None}, "full_name"),
            ({"full_name": " "}, "full_name"),
            ({"full_name": "A"}, "full_name"),
            ({"full_name": "A" * 121}, "full_name"),
            ({"full_name": "Test\x00User"}, "full_name"),
            ({"password": None}, "password"),
            ({"password": "short1"}, "password"),
            ({"password": "longpassword"}, "password"),
            ({"password": "123456789012"}, "password"),
            ({"password": "a1" * 65}, "password"),
            ({"password": "longpassword1\x00"}, "password"),
            (
                {
                    "email": "user1@example.com",
                    "password": "user1@example.com",
                },
                "password",
            ),
            ({"role": "admin"}, "role"),
            ({"role": "superuser"}, "role"),
            ({"role": 123}, "role"),
        )

        for overrides, field in cases:
            with self.subTest(overrides=overrides):
                response = self.register(**overrides)
                self.assertEqual(response.status_code, 422)
                error = response.get_json()["error"]
                self.assertEqual(error["code"], "VALIDATION_ERROR")
                self.assertIn(field, error["fields"])

        self.assertEqual(self.user_count(), 0)

    def test_register_rejects_malformed_json(self):
        response = self.client.post(
            "/api/v1/auth/register",
            data="{not-json",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()["error"]["code"], "INVALID_JSON"
        )

        response = self.client.post(
            "/api/v1/auth/register",
            json=["not", "an", "object"],
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()["error"]["code"], "INVALID_JSON"
        )

    def test_register_requires_json_content_type(self):
        response = self.client.post(
            "/api/v1/auth/register",
            data="email=user@example.com",
            content_type="application/x-www-form-urlencoded",
        )

        self.assertEqual(response.status_code, 415)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "UNSUPPORTED_MEDIA_TYPE",
        )


class LoginTest(AuthTestCase):
    def test_login_success_and_me(self):
        self.create_user()

        response = self.login()

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertIn("csrf_token", payload)
        self.assertNotIn("password_hash", payload["user"])

        me = self.client.get("/api/v1/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(
            me.get_json()["user"]["email"], "user@example.com"
        )

    def test_login_rejects_wrong_password(self):
        self.create_user()

        response = self.login(password="wrongpassword1")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "INVALID_CREDENTIALS",
        )
        self.assertEqual(
            self.client.get("/api/v1/auth/me").status_code, 401
        )

    def test_login_unknown_email_uses_same_error(self):
        self.create_user()

        wrong_password = self.login(
            password="wrongpassword1"
        ).get_json()
        unknown_email = self.login(
            email="unknown@example.com"
        ).get_json()

        self.assertEqual(wrong_password, unknown_email)

    def test_login_inactive_user_is_rejected(self):
        self.create_user(is_active=False)

        response = self.login()

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "INVALID_CREDENTIALS",
        )

    def test_login_normalizes_email(self):
        self.create_user()

        response = self.login(email="  USER@EXAMPLE.COM  ")

        self.assertEqual(response.status_code, 200)

    def test_login_updates_last_login_at(self):
        user_id = self.create_user()

        with self.app.app_context():
            self.assertIsNone(
                db.session.get(User, user_id).last_login_at
            )

        self.assertEqual(self.login().status_code, 200)

        with self.app.app_context():
            self.assertIsNotNone(
                db.session.get(User, user_id).last_login_at
            )

    def test_login_validation_errors(self):
        cases = (
            ({"email": None}, "email"),
            ({"email": "not-an-email"}, "email"),
            ({"password": None}, "password"),
            ({"password": ""}, "password"),
            ({"password": "a1" * 65}, "password"),
        )

        for overrides, field in cases:
            with self.subTest(overrides=overrides):
                response = self.login(**overrides)
                self.assertEqual(response.status_code, 422)
                error = response.get_json()["error"]
                self.assertEqual(error["code"], "VALIDATION_ERROR")
                self.assertIn(field, error["fields"])

    def test_login_requires_json_content_type(self):
        response = self.client.post(
            "/api/v1/auth/login",
            data="email=user@example.com",
            content_type="application/x-www-form-urlencoded",
        )

        self.assertEqual(response.status_code, 415)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "UNSUPPORTED_MEDIA_TYPE",
        )


class SessionTest(AuthTestCase):
    def test_me_requires_authentication(self):
        response = self.client.get("/api/v1/auth/me")

        self.assertEqual(response.status_code, 401)
        self.assertTrue(response.is_json)
        self.assertEqual(
            response.get_json()["error"]["code"], "UNAUTHORIZED"
        )

    def test_logout_clears_session(self):
        self.create_user()
        self.assertEqual(self.login().status_code, 200)

        response = self.client.post("/api/v1/auth/logout")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["message"], "Logged out."
        )
        self.assertEqual(
            self.client.get("/api/v1/auth/me").status_code, 401
        )

    def test_logout_requires_authentication(self):
        response = self.client.post("/api/v1/auth/logout")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.get_json()["error"]["code"], "UNAUTHORIZED"
        )

    def test_login_sets_httponly_samesite_cookie(self):
        self.create_user()

        response = self.login()
        cookies = response.headers.getlist("Set-Cookie")
        session_cookie = next(
            cookie
            for cookie in cookies
            if "foodbridge_session=" in cookie
        )

        self.assertIn("HttpOnly", session_cookie)
        self.assertIn("SameSite=Lax", session_cookie)

    def test_deactivating_user_invalidates_existing_session(self):
        user_id = self.create_user()
        self.assertEqual(self.login().status_code, 200)

        with self.app.app_context():
            user = db.session.get(User, user_id)
            user.is_active = False
            db.session.commit()

        self.assertEqual(
            self.client.get("/api/v1/auth/me").status_code, 401
        )

    def test_production_cookie_settings_are_secure(self):
        self.assertTrue(ProductionConfig.SESSION_COOKIE_SECURE)
        self.assertEqual(ProductionConfig.SESSION_COOKIE_SAMESITE, "None")
        self.assertTrue(ProductionConfig.SESSION_COOKIE_PARTITIONED)
        self.assertTrue(ProductionConfig.REMEMBER_COOKIE_SECURE)
        self.assertEqual(ProductionConfig.REMEMBER_COOKIE_SAMESITE, "None")
        self.assertFalse(ProductionConfig.WTF_CSRF_SSL_STRICT)
        self.assertEqual(
            ProductionConfig.PERMANENT_SESSION_LIFETIME,
            timedelta(hours=8),
        )


class CsrfTest(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.addCleanup(
            self.app.config.__setitem__,
            "WTF_CSRF_ENABLED",
            False,
        )

    def _token(self):
        response = self.client.get("/api/v1/auth/csrf")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def test_csrf_endpoint_returns_token_and_no_store(self):
        response = self.client.get("/api/v1/auth/csrf")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["csrf_token"])
        self.assertEqual(
            response.headers.get("Cache-Control"), "no-store"
        )

    def test_unsafe_request_without_token_is_rejected(self):
        response = self.register()

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "CSRF_TOKEN_INVALID",
        )

    def test_register_with_token_succeeds(self):
        token = self._token()

        response = self.register(headers={"X-CSRFToken": token})

        self.assertEqual(response.status_code, 201)

    def test_login_rotates_token_and_logout_requires_new_token(self):
        old_token = self._token()
        self.assertEqual(
            self.register(
                headers={"X-CSRFToken": old_token}
            ).status_code,
            201,
        )

        login_response = self.login(
            headers={"X-CSRFToken": old_token}
        )
        self.assertEqual(login_response.status_code, 200)
        new_token = login_response.get_json()["csrf_token"]
        self.assertNotEqual(new_token, old_token)

        stale_logout = self.client.post(
            "/api/v1/auth/logout",
            headers={"X-CSRFToken": old_token},
        )
        self.assertEqual(stale_logout.status_code, 400)
        self.assertEqual(
            stale_logout.get_json()["error"]["code"],
            "CSRF_TOKEN_INVALID",
        )

        logout_response = self.client.post(
            "/api/v1/auth/logout",
            headers={"X-CSRFToken": new_token},
        )
        self.assertEqual(logout_response.status_code, 200)
        self.assertEqual(
            self.client.get("/api/v1/auth/me").status_code, 401
        )


class CreateUserCommandTest(AuthTestCase):
    def invoke(
        self,
        role="donor",
        email="admin@example.com",
        full_name="Admin User",
        password="longpassword1",
        confirmation=None,
    ):
        if confirmation is None:
            confirmation = password
        return self.app.test_cli_runner().invoke(
            args=["create-user", "--role", role],
            input=(
                f"{email}\n{full_name}\n"
                f"{password}\n{confirmation}\n"
            ),
        )

    def test_create_user_creates_admin(self):
        result = self.invoke(role="admin")

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Created user", result.output)
        self.assertNotIn("longpassword1", result.output)

        with self.app.app_context():
            user = db.session.execute(
                db.select(User).where(
                    User.email == "admin@example.com"
                )
            ).scalar_one()
            self.assertEqual(user.role, "admin")
            self.assertTrue(user.check_password("longpassword1"))

    def test_create_user_defaults_to_donor(self):
        result = self.invoke()

        self.assertEqual(result.exit_code, 0, result.output)

        with self.app.app_context():
            user = db.session.execute(
                db.select(User).where(
                    User.email == "admin@example.com"
                )
            ).scalar_one()
            self.assertEqual(user.role, "donor")

    def test_create_user_rejects_duplicate_email(self):
        self.create_user(email="admin@example.com")

        result = self.invoke()

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("already exists", result.output)
        self.assertEqual(self.user_count(), 1)

    def test_create_user_rejects_invalid_password(self):
        result = self.invoke(password="short1")

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("at least 12", result.output)
        self.assertEqual(self.user_count(), 0)

    def test_create_user_rejects_password_mismatch(self):
        result = self.invoke(confirmation="differentpassword1")

        self.assertNotEqual(result.exit_code, 0)
        self.assertEqual(self.user_count(), 0)

    def test_create_user_rejects_invalid_role(self):
        result = self.invoke(role="superuser")

        self.assertNotEqual(result.exit_code, 0)
        self.assertEqual(self.user_count(), 0)

    def test_create_user_rejects_invalid_email(self):
        result = self.invoke(email="not-an-email")

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("valid email", result.output)
        self.assertEqual(self.user_count(), 0)


if __name__ == "__main__":
    unittest.main()
