"""Optional MySQL integration tests for Phase 3 authentication.

These tests are skipped unless TEST_MYSQL_URL is set and the dedicated
foodbridge_test database is reachable.
"""

from __future__ import annotations

import os
import unittest

from sqlalchemy import inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DatabaseError, OperationalError

from app import create_app
from app.extensions import db
from app.models import User

MYSQL_TEST_URL = os.getenv("TEST_MYSQL_URL")


@unittest.skipUnless(
    MYSQL_TEST_URL,
    "TEST_MYSQL_URL is not configured; skipping MySQL integration tests.",
)
class Phase3MySQLTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parsed = make_url(MYSQL_TEST_URL)
        if not parsed.database or not parsed.database.endswith("_test"):
            raise AssertionError(
                "TEST_MYSQL_URL must point to a database ending in '_test'."
            )

        cls.app = create_app("testing_mysql")
        cls.context = cls.app.app_context()
        cls.context.push()

        try:
            db.drop_all()
            db.create_all()
        except OperationalError as error:
            db.session.remove()
            cls.context.pop()
            raise unittest.SkipTest(
                "MySQL test database is not reachable: "
                f"{error.__class__.__name__}."
            ) from error

    @classmethod
    def tearDownClass(cls):
        db.session.remove()
        db.drop_all()
        cls.context.pop()

    def setUp(self):
        db.drop_all()
        db.create_all()

    def tearDown(self):
        db.session.remove()

    def test_users_table_and_unicode_round_trip(self):
        tables = set(inspect(db.engine).get_table_names())
        self.assertIn("users", tables)

        user = User(
            email="mysql@example.com",
            full_name="పరీక్ష వినియోగదారు",
            role="volunteer",
        )
        user.set_password("longpassword1")
        db.session.add(user)
        db.session.commit()
        db.session.expire_all()

        stored = db.session.execute(
            db.select(User).where(User.email == "mysql@example.com")
        ).scalar_one()
        self.assertEqual(stored.full_name, "పరీక్ష వినియోగదారు")
        self.assertEqual(stored.role, "volunteer")
        self.assertTrue(stored.check_password("longpassword1"))
        self.assertTrue(stored.password_hash.startswith("scrypt:"))

    def test_duplicate_email_is_case_insensitive(self):
        first = User(
            email="case@example.com",
            full_name="First User",
            role="donor",
        )
        first.set_password("longpassword1")
        db.session.add(first)
        db.session.commit()

        db.session.add(
            User(
                email="CASE@EXAMPLE.COM",
                full_name="Second User",
                role="donor",
                password_hash="placeholder",
            )
        )
        with self.assertRaises(DatabaseError):
            db.session.commit()
        db.session.rollback()

    def test_invalid_role_is_rejected(self):
        db.session.add(
            User(
                email="bad-role@example.com",
                full_name="Bad Role",
                role="superuser",
                password_hash="placeholder",
            )
        )
        with self.assertRaises(DatabaseError):
            db.session.commit()
        db.session.rollback()

    def test_register_and_login_over_mysql(self):
        client = self.app.test_client()

        registered = client.post(
            "/api/v1/auth/register",
            json={
                "email": "api@example.com",
                "password": "longpassword1",
                "full_name": "API User",
                "role": "ngo",
            },
        )
        self.assertEqual(registered.status_code, 201)

        logged_in = client.post(
            "/api/v1/auth/login",
            json={
                "email": "api@example.com",
                "password": "longpassword1",
            },
        )
        self.assertEqual(logged_in.status_code, 200)
        self.assertEqual(
            logged_in.get_json()["user"]["role"], "ngo"
        )

        me = client.get("/api/v1/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(
            me.get_json()["user"]["email"], "api@example.com"
        )


if __name__ == "__main__":
    unittest.main()
