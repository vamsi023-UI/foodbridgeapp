"""Cross-origin deployment tests for GitHub Pages + separate Flask API.

These tests exercise credentialed CORS, preflight handling, cross-site cookies,
and the CSRF + Origin checks that make cross-origin login/registration work.
"""

from __future__ import annotations

import unittest

from app import create_app
from app.extensions import db
from app.models import User
from app.security.cors import normalize_allowed_origins

ALLOWED_ORIGIN = "https://vamsi023-ui.github.io"
API_ORIGIN = "https://api.example"
GH_PAGES_REFERER = f"{ALLOWED_ORIGIN}/foodbridgeapp/"
REGISTRATION = {
    "email": "cross-origin@example.com",
    "password": "longpassword1",
    "full_name": "Asha Rao",
    "role": "donor",
}


class CorsNormalizationTest(unittest.TestCase):
    def test_normalizes_exact_origins_and_deduplicates(self):
        self.assertEqual(
            normalize_allowed_origins(
                "https://VAMSI023-UI.github.io:443, "
                "https://vamsi023-ui.github.io/, "
                "http://localhost:80/, http://localhost:5000"
            ),
            (
                "https://vamsi023-ui.github.io",
                "http://localhost",
                "http://localhost:5000",
            ),
        )
        self.assertEqual(normalize_allowed_origins(None), ())
        self.assertEqual(normalize_allowed_origins(()), ())
        self.assertEqual(normalize_allowed_origins(" , "), ())

    def test_rejects_wildcards_paths_credentials_query_and_fragment(self):
        for bad in (
            "*",
            "https://vamsi023-ui.github.io/foodbridgeapp",
            "https://user:pass@vamsi023-ui.github.io",
            "https://vamsi023-ui.github.io/?x=1",
            "https://vamsi023-ui.github.io/#frag",
            "ftp://vamsi023-ui.github.io",
            "vamsi023-ui.github.io",
            "https://vamsi023-ui.github.io:notaport",
        ):
            with self.subTest(value=bad):
                with self.assertRaisesRegex(ValueError, "CORS_ALLOWED_ORIGINS"):
                    normalize_allowed_origins(bad)

    def test_production_requires_https_origins(self):
        with self.assertRaisesRegex(ValueError, "https"):
            normalize_allowed_origins(
                "http://vamsi023-ui.github.io", require_https=True
            )
        self.assertEqual(
            normalize_allowed_origins(
                "https://vamsi023-ui.github.io", require_https=True
            ),
            (ALLOWED_ORIGIN,),
        )


class CrossOriginApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")
        cls.app.config.update(
            CORS_ALLOWED_ORIGINS=(ALLOWED_ORIGIN,),
            SESSION_COOKIE_SAMESITE="None",
            SESSION_COOKIE_SECURE=True,
            SESSION_COOKIE_PARTITIONED=True,
            WTF_CSRF_ENABLED=True,
            WTF_CSRF_SSL_STRICT=False,
            AUTH_RATE_LIMIT_ENABLED=False,
        )

    def setUp(self):
        with self.app.app_context():
            db.drop_all()
            db.create_all()
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def fetch_csrf(self, origin=ALLOWED_ORIGIN):
        headers = {"Origin": origin} if origin else {}
        response = self.client.get(
            "/api/v1/auth/csrf", base_url=API_ORIGIN, headers=headers
        )
        self.assertEqual(response.status_code, 200)
        return response, response.get_json()["csrf_token"]

    def cross_origin_headers(self, token, origin=ALLOWED_ORIGIN):
        return {
            "Origin": origin,
            "Referer": GH_PAGES_REFERER,
            "X-CSRFToken": token,
        }

    def register_user(self, token, **overrides):
        payload = dict(REGISTRATION)
        payload.update(overrides)
        return self.client.post(
            "/api/v1/auth/register",
            base_url=API_ORIGIN,
            json=payload,
            headers=self.cross_origin_headers(token),
        )

    def assert_credentialed_cors(self, response, origin=ALLOWED_ORIGIN):
        self.assertEqual(
            response.headers.get("Access-Control-Allow-Origin"), origin
        )
        self.assertEqual(
            response.headers.get("Access-Control-Allow-Credentials"), "true"
        )
        self.assertIn("origin", response.headers.get("Vary", "").lower())

    def test_https_cross_origin_register_login_session_and_logout(self):
        csrf_response, token = self.fetch_csrf()
        self.assert_credentialed_cors(csrf_response)
        self.assertEqual(csrf_response.headers["Cache-Control"], "no-store")
        csrf_cookie = next(
            cookie
            for cookie in csrf_response.headers.getlist("Set-Cookie")
            if "foodbridge_session=" in cookie
        )
        for attribute in (
            "Secure",
            "HttpOnly",
            "SameSite=None",
            "Partitioned",
        ):
            self.assertIn(attribute, csrf_cookie)

        register_response = self.register_user(token)
        self.assertEqual(register_response.status_code, 201)
        self.assert_credentialed_cors(register_response)
        self.assertEqual(
            register_response.get_json()["user"]["email"], REGISTRATION["email"]
        )

        _, login_token = self.fetch_csrf()
        login_response = self.client.post(
            "/api/v1/auth/login",
            base_url=API_ORIGIN,
            json={
                "email": REGISTRATION["email"],
                "password": REGISTRATION["password"],
            },
            headers=self.cross_origin_headers(login_token),
        )
        self.assertEqual(login_response.status_code, 200)
        self.assert_credentialed_cors(login_response)
        session_cookie = next(
            cookie
            for cookie in login_response.headers.getlist("Set-Cookie")
            if "foodbridge_session=" in cookie
        )
        for attribute in (
            "Secure",
            "HttpOnly",
            "SameSite=None",
            "Partitioned",
        ):
            self.assertIn(attribute, session_cookie)

        me_response = self.client.get(
            "/api/v1/auth/me",
            base_url=API_ORIGIN,
            headers={"Origin": ALLOWED_ORIGIN, "Referer": GH_PAGES_REFERER},
        )
        self.assertEqual(me_response.status_code, 200)
        self.assertEqual(
            me_response.get_json()["user"]["email"], REGISTRATION["email"]
        )
        self.assert_credentialed_cors(me_response)

        rotated_token = login_response.get_json()["csrf_token"]
        logout_response = self.client.post(
            "/api/v1/auth/logout",
            base_url=API_ORIGIN,
            headers=self.cross_origin_headers(rotated_token),
        )
        self.assertEqual(logout_response.status_code, 200)
        self.assert_credentialed_cors(logout_response)

        after_logout = self.client.get(
            "/api/v1/auth/me",
            base_url=API_ORIGIN,
            headers={"Origin": ALLOWED_ORIGIN},
        )
        self.assertEqual(after_logout.status_code, 401)
        self.assert_credentialed_cors(after_logout)

    def test_invalid_credentials_duplicate_and_validation_errors_are_readable(self):
        _, token = self.fetch_csrf()
        self.assertEqual(self.register_user(token).status_code, 201)

        duplicate = self.register_user(token)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(
            duplicate.get_json()["error"]["code"],
            "EMAIL_ALREADY_REGISTERED",
        )
        self.assert_credentialed_cors(duplicate)

        invalid = self.client.post(
            "/api/v1/auth/login",
            base_url=API_ORIGIN,
            json={
                "email": REGISTRATION["email"],
                "password": "wrong-password-1",
            },
            headers=self.cross_origin_headers(token),
        )
        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(
            invalid.get_json()["error"]["code"], "INVALID_CREDENTIALS"
        )
        self.assertIn("Invalid email or password", invalid.get_json()["error"]["message"])
        self.assert_credentialed_cors(invalid)

        missing = self.client.post(
            "/api/v1/auth/register",
            base_url=API_ORIGIN,
            json={"email": "missing@example.com"},
            headers=self.cross_origin_headers(token),
        )
        self.assertEqual(missing.status_code, 422)
        error = missing.get_json()["error"]
        self.assertEqual(error["code"], "VALIDATION_ERROR")
        self.assertIn("password", error["fields"])
        self.assertIn("full_name", error["fields"])
        self.assert_credentialed_cors(missing)

    def test_preflight_allows_configured_origin_and_expected_headers(self):
        response = self.client.options(
            "/api/v1/auth/login",
            base_url=API_ORIGIN,
            headers={
                "Origin": ALLOWED_ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type, x-csrftoken",
            },
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(
            response.headers["Access-Control-Allow-Origin"], ALLOWED_ORIGIN
        )
        self.assertEqual(
            response.headers["Access-Control-Allow-Credentials"], "true"
        )
        self.assertIn("POST", response.headers["Access-Control-Allow-Methods"])
        self.assertIn(
            "X-CSRFToken", response.headers["Access-Control-Allow-Headers"]
        )
        self.assertEqual(response.headers["Access-Control-Max-Age"], "600")
        vary = response.headers["Vary"].lower()
        self.assertIn("origin", vary)
        self.assertIn("access-control-request-method", vary)
        self.assertIn("access-control-request-headers", vary)

    def test_preflight_rejects_untrusted_origin(self):
        for origin in (
            "https://evil.example",
            "https://vamsi023-ui.github.io.evil.example",
            "null",
        ):
            with self.subTest(origin=origin):
                response = self.client.options(
                    "/api/v1/auth/login",
                    base_url=API_ORIGIN,
                    headers={
                        "Origin": origin,
                        "Access-Control-Request-Method": "POST",
                    },
                )
                self.assertEqual(response.status_code, 403)
                self.assertEqual(
                    response.get_json()["error"]["code"], "ORIGIN_NOT_ALLOWED"
                )
                self.assertNotIn("Access-Control-Allow-Origin", response.headers)
                self.assertNotIn(
                    "Access-Control-Allow-Credentials", response.headers
                )
                self.assertIn("origin", response.headers["Vary"].lower())

    def test_preflight_rejects_unsupported_method_and_headers(self):
        bad_method = self.client.options(
            "/api/v1/auth/login",
            base_url=API_ORIGIN,
            headers={
                "Origin": ALLOWED_ORIGIN,
                "Access-Control-Request-Method": "PUT",
            },
        )
        self.assertEqual(bad_method.status_code, 405)
        self.assertEqual(
            bad_method.get_json()["error"]["code"], "METHOD_NOT_ALLOWED"
        )

        bad_header = self.client.options(
            "/api/v1/auth/login",
            base_url=API_ORIGIN,
            headers={
                "Origin": ALLOWED_ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "x-csrftoken, x-evil",
            },
        )
        self.assertEqual(bad_header.status_code, 403)
        self.assertEqual(
            bad_header.get_json()["error"]["code"], "CORS_HEADERS_NOT_ALLOWED"
        )

    def test_unsafe_request_from_untrusted_origin_is_rejected(self):
        _, token = self.fetch_csrf()
        response = self.client.post(
            "/api/v1/auth/register",
            base_url=API_ORIGIN,
            json=REGISTRATION,
            headers=self.cross_origin_headers(
                token, origin="https://evil.example"
            ),
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.get_json()["error"]["code"], "ORIGIN_NOT_ALLOWED"
        )
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)
        with self.app.app_context():
            self.assertEqual(db.session.query(User).count(), 0)

    def test_simple_and_error_responses_only_expose_allowed_origins(self):
        allowed = self.client.get(
            "/api/v1/health", headers={"Origin": ALLOWED_ORIGIN}
        )
        self.assertEqual(allowed.status_code, 200)
        self.assert_credentialed_cors(allowed)
        self.assertIn(
            "Retry-After", allowed.headers["Access-Control-Expose-Headers"]
        )

        disallowed = self.client.get(
            "/api/v1/health", headers={"Origin": "https://evil.example"}
        )
        self.assertEqual(disallowed.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Origin", disallowed.headers)
        self.assertNotIn(
            "Access-Control-Allow-Credentials", disallowed.headers
        )
        self.assertIn("origin", disallowed.headers["Vary"].lower())

        no_origin = self.client.get("/api/v1/health")
        self.assertEqual(no_origin.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Origin", no_origin.headers)
        self.assertIn("origin", no_origin.headers["Vary"].lower())

        not_found = self.client.get(
            "/api/v1/does-not-exist", headers={"Origin": ALLOWED_ORIGIN}
        )
        self.assertEqual(not_found.status_code, 404)
        self.assertEqual(
            not_found.get_json()["error"]["code"], "NOT_FOUND"
        )
        self.assert_credentialed_cors(not_found)

        frontend = self.client.get("/", headers={"Origin": ALLOWED_ORIGIN})
        self.assertEqual(frontend.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Origin", frontend.headers)

    def test_same_origin_flask_requests_remain_allowed(self):
        csrf_response = self.client.get(
            "/api/v1/auth/csrf",
            base_url=API_ORIGIN,
            headers={"Origin": API_ORIGIN, "Referer": f"{API_ORIGIN}/"},
        )
        self.assertEqual(csrf_response.status_code, 200)
        token = csrf_response.get_json()["csrf_token"]
        response = self.client.post(
            "/api/v1/auth/register",
            base_url=API_ORIGIN,
            json=REGISTRATION,
            headers={
                "Origin": API_ORIGIN,
                "Referer": f"{API_ORIGIN}/",
                "X-CSRFToken": token,
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertNotIn(
            "Access-Control-Allow-Origin", response.headers
        )

    def test_trusted_forwarded_https_keeps_same_origin_working(self):
        app = create_app("testing")
        app.config.update(
            TRUST_PROXY_HEADERS=True,
            CORS_ALLOWED_ORIGINS=(ALLOWED_ORIGIN,),
            WTF_CSRF_ENABLED=True,
            WTF_CSRF_SSL_STRICT=False,
            AUTH_RATE_LIMIT_ENABLED=False,
        )
        with app.app_context():
            db.drop_all()
            db.create_all()
        try:
            client = app.test_client()
            csrf_response = client.get(
                "/api/v1/auth/csrf",
                base_url="http://api.example",
                headers={
                    "Origin": API_ORIGIN,
                    "X-Forwarded-Proto": "https",
                },
            )
            self.assertEqual(csrf_response.status_code, 200)
            token = csrf_response.get_json()["csrf_token"]
            response = client.post(
                "/api/v1/auth/register",
                base_url="http://api.example",
                json=REGISTRATION,
                headers={
                    "Origin": API_ORIGIN,
                    "Referer": f"{API_ORIGIN}/",
                    "X-Forwarded-Proto": "https",
                    "X-CSRFToken": token,
                },
            )
            self.assertEqual(response.status_code, 201)
        finally:
            with app.app_context():
                db.session.remove()
                db.drop_all()


if __name__ == "__main__":
    unittest.main()
