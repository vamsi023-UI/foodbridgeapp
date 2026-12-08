"""Optional MySQL integration tests for Phase 6 authentication security."""

from __future__ import annotations

import io
import os
import re
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from PIL import Image
from sqlalchemy import inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DatabaseError, IntegrityError, OperationalError

from app import create_app
from app.auth import load_user
from app.extensions import db
from app.media import reset_storage
from app.models import AuthThrottle, AuthToken, Donation, User
from app.models.base import utcnow

MYSQL_TEST_URL = os.getenv("TEST_MYSQL_URL")


@unittest.skipUnless(
    MYSQL_TEST_URL,
    "TEST_MYSQL_URL is not configured; skipping MySQL integration tests.",
)
class Phase6MySQLTest(unittest.TestCase):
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
        cls.media_dir = tempfile.TemporaryDirectory()
        cls.app.config.update(
            AUTH_RATE_LIMIT_ENABLED=True,
            APP_BASE_URL="http://localhost",
            MAIL_SUPPRESS_SEND=True,
            MEDIA_STORAGE_BACKEND="local",
            MEDIA_LOCAL_ROOT=str(
                Path(cls.media_dir.name) / "uploads"
            ),
        )
        reset_storage()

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
        reset_storage()
        db.session.remove()
        db.drop_all()
        cls.context.pop()
        cls.media_dir.cleanup()

    def setUp(self):
        db.drop_all()
        db.create_all()
        self.app.extensions["foodbridge_mail_outbox"].clear()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()

    def _register(self, email="mysql-phase6@example.com"):
        return self.client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": "longpassword1",
                "full_name": "MySQL Phase Six",
                "role": "donor",
            },
        )

    def _token_from_mail(self, kind):
        pattern = re.compile(rf"#{kind}=([A-Za-z0-9_\-]+)")
        for message in reversed(self.app.extensions["foodbridge_mail_outbox"]):
            match = pattern.search(message["text"])
            if match:
                return match.group(1)
        self.fail(f"No {kind} token found in the mail outbox.")

    def test_security_tables_and_constraints_exist(self):
        tables = set(inspect(db.engine).get_table_names())
        self.assertIn("auth_tokens", tables)
        self.assertIn("auth_throttles", tables)

        user = User(
            email="mysql-schema@example.com",
            full_name="MySQL Schema",
            password_hash="placeholder",
        )
        db.session.add(user)
        db.session.commit()
        self.assertIsNone(user.email_verified_at)
        self.assertEqual(user.auth_version, 0)

        db.session.add(
            AuthToken(
                user_id=user.id,
                purpose="email_verification",
                token_hash="a" * 64,
                expires_at=utcnow() + timedelta(hours=1),
            )
        )
        db.session.add(
            AuthThrottle(
                scope="login_email",
                key_hash="b" * 64,
                attempts=0,
                window_started_at=utcnow(),
            )
        )
        db.session.commit()
        self.assertEqual(
            db.session.scalar(
                db.select(db.func.count()).select_from(AuthToken)
            ),
            1,
        )

        db.session.add(
            AuthToken(
                user_id=user.id,
                purpose="not_a_real_purpose",
                token_hash="c" * 64,
                expires_at=utcnow() + timedelta(hours=1),
            )
        )
        with self.assertRaises(DatabaseError):
            db.session.commit()
        db.session.rollback()

        db.session.add(
            AuthThrottle(
                scope="login_email",
                key_hash="d" * 64,
                attempts=-1,
                window_started_at=utcnow(),
            )
        )
        with self.assertRaises(DatabaseError):
            db.session.commit()
        db.session.rollback()

    def test_deleting_a_user_cascades_tokens_on_mysql(self):
        user = User(
            email="mysql-cascade@example.com",
            full_name="MySQL Cascade",
            password_hash="placeholder",
        )
        db.session.add(user)
        db.session.commit()
        db.session.add(
            AuthToken(
                user_id=user.id,
                purpose="password_reset",
                token_hash="e" * 64,
                expires_at=utcnow() + timedelta(hours=1),
            )
        )
        db.session.commit()

        db.session.delete(user)
        db.session.commit()

        self.assertEqual(
            db.session.scalar(
                db.select(db.func.count()).select_from(AuthToken)
            ),
            0,
        )

    def test_verification_login_and_reset_flow_over_mysql(self):
        registration = self._register()
        self.assertEqual(registration.status_code, 201)
        self.assertFalse(registration.get_json()["user"]["email_verified"])
        verification_token = self._token_from_mail("verify")

        verified = self.client.post(
            "/api/v1/auth/verify-email",
            json={"token": verification_token},
        )
        self.assertEqual(verified.status_code, 200)
        self.assertTrue(
            db.session.execute(db.select(User)).scalar_one().email_verified
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/verify-email",
                json={"token": verification_token},
            ).status_code,
            400,
        )

        login = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "mysql-phase6@example.com",
                "password": "longpassword1",
            },
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(
            self.client.get("/api/v1/auth/me").status_code, 200
        )

        forgot = self.client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "mysql-phase6@example.com"},
        )
        self.assertEqual(forgot.status_code, 200)
        reset_token = self._token_from_mail("reset")
        reset = self.client.post(
            "/api/v1/auth/reset-password",
            json={
                "token": reset_token,
                "password": "replacementpass2",
            },
        )
        self.assertEqual(reset.status_code, 200)

        user = db.session.execute(db.select(User)).scalar_one()
        db.session.refresh(user)
        self.assertTrue(user.check_password("replacementpass2"))
        self.assertFalse(user.check_password("longpassword1"))
        self.assertEqual(user.auth_version, 1)
        self.assertTrue(user.email_verified)

        # The class-wide app context caches Flask-Login's user across test
        # client requests, so check the version guard directly. Production
        # requests receive a fresh app context for every request.
        from flask import session

        with self.app.test_request_context("/api/v1/auth/me"):
            session["_user_id"] = str(user.id)
            session["auth_version"] = 0
            self.assertIsNone(load_user(str(user.id)))
            session["auth_version"] = 1
            self.assertEqual(load_user(str(user.id)).id, user.id)

        old_login = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "mysql-phase6@example.com",
                "password": "longpassword1",
            },
        )
        self.assertEqual(old_login.status_code, 401)
        new_login = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "mysql-phase6@example.com",
                "password": "replacementpass2",
            },
        )
        self.assertEqual(new_login.status_code, 200)

    def test_login_rate_limit_over_mysql(self):
        user = User(
            email="mysql-limit@example.com",
            full_name="MySQL Limit",
        )
        user.set_password("longpassword1")
        db.session.add(user)
        db.session.commit()

        for _ in range(5):
            response = self.client.post(
                "/api/v1/auth/login",
                json={
                    "email": "mysql-limit@example.com",
                    "password": "wrongpassword1",
                },
            )
            self.assertEqual(response.status_code, 401)

        blocked = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "mysql-limit@example.com",
                "password": "longpassword1",
            },
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(
            blocked.get_json()["error"]["code"], "RATE_LIMITED"
        )
        self.assertGreaterEqual(int(blocked.headers["Retry-After"]), 1)
        self.assertGreaterEqual(
            db.session.scalar(
                db.select(db.func.count()).select_from(AuthThrottle)
            ),
            1,
        )


    def test_photo_columns_and_constraints_exist(self):
        columns = {
            column["name"]: column
            for column in inspect(db.engine).get_columns("donations")
        }
        for name in (
            "image_key",
            "image_content_type",
            "image_size",
            "image_updated_at",
        ):
            with self.subTest(column=name):
                self.assertIn(name, columns)
        self.assertFalse(
            {"image_blob", "image_data"} & set(columns)
        )
        uniques = {
            item["name"]
            for item in inspect(db.engine).get_unique_constraints("donations")
        }
        self.assertIn("uq_donations_image_key", uniques)
        checks = {
            item["name"]
            for item in inspect(db.engine).get_check_constraints("donations")
        }
        self.assertIn(
            "ck_donations_image_size_nonnegative", checks
        )

        donation = Donation(
            id="FD-9001",
            food_name="MySQL photo",
            donor_name="MySQL donor",
            category="Cooked Meals",
            quantity=2,
            unit="Servings",
            prep_date=utcnow().date(),
            prep_time=utcnow().time().replace(microsecond=0),
            expiry_time=utcnow().time().replace(microsecond=0),
            pickup_location="MySQL hall",
            contact_number="98450 12345",
            image_key="donations/FD-9001/" + "a" * 32 + ".jpg",
            image_content_type="image/jpeg",
            image_size=1200,
            image_updated_at=utcnow(),
        )
        db.session.add(donation)
        db.session.commit()

        duplicate = Donation(
            id="FD-9002",
            food_name="Duplicate photo",
            donor_name="MySQL donor",
            category="Cooked Meals",
            quantity=1,
            unit="Servings",
            prep_date=utcnow().date(),
            prep_time=utcnow().time().replace(microsecond=0),
            expiry_time=utcnow().time().replace(microsecond=0),
            pickup_location="MySQL hall",
            contact_number="98450 12345",
            image_key=donation.image_key,
        )
        db.session.add(duplicate)
        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()

        db.session.delete(db.session.get(Donation, donation.id))
        db.session.commit()

    def test_photo_upload_over_mysql(self):
        registration = self._register(email="mysql-photo@example.com")
        self.assertEqual(registration.status_code, 201)
        token = self._token_from_mail("verify")
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/verify-email", json={"token": token}
            ).status_code,
            200,
        )
        login = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "mysql-photo@example.com",
                "password": "longpassword1",
            },
        )
        self.assertEqual(login.status_code, 200)

        created = self.client.post(
            "/api/v1/donations",
            json={
                "food_name": "MySQL photo meal",
                "donor_name": "MySQL donor",
                "category": "Cooked Meals",
                "quantity": 3,
                "unit": "Servings",
                "prep_date": utcnow().date().isoformat(),
                "prep_time": "12:30",
                "expiry_time": "18:30",
                "pickup_location": "MySQL hall",
                "contact_number": "98450 12345",
            },
        )
        self.assertEqual(created.status_code, 201)
        donation_id = created.get_json()["donation"]["id"]

        buffer = io.BytesIO()
        Image.new("RGB", (320, 240), (170, 120, 60)).save(
            buffer, format="JPEG"
        )
        uploaded = self.client.post(
            f"/api/v1/donations/{donation_id}/image",
            data={
                "image": (
                    io.BytesIO(buffer.getvalue()),
                    "mysql.jpg",
                    "image/jpeg",
                )
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(uploaded.status_code, 200)
        image_url = uploaded.get_json()["donation"]["image_url"]
        self.assertRegex(
            image_url,
            rf"^/media/donations/{donation_id}/[a-f0-9]{{32}}\.jpg$",
        )

        row = db.session.get(Donation, donation_id)
        self.assertTrue(row.image_key)
        self.assertEqual(row.image_content_type, "image/jpeg")
        self.assertGreater(row.image_size, 0)
        self.assertIsNotNone(row.image_updated_at)

        removed = self.client.delete(
            f"/api/v1/donations/{donation_id}/image"
        )
        self.assertEqual(removed.status_code, 200)
        db.session.refresh(row)
        self.assertIsNone(row.image_key)


if __name__ == "__main__":
    unittest.main()
