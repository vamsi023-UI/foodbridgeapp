"""Optional MySQL integration tests for the Phase 2 schema.

These tests are skipped unless TEST_MYSQL_URL is set and the dedicated
foodbridge_test database is reachable. The normal suite never needs MySQL.
"""

from __future__ import annotations

import os
import unittest
from datetime import date, time

from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DatabaseError, OperationalError

from app import create_app
from app.extensions import db
from app.models import Donation, FoodRequest, Ngo, Volunteer
from app.seed_data import SEED_COUNTS, seed_database

MYSQL_TEST_URL = os.getenv("TEST_MYSQL_URL")


@unittest.skipUnless(
    MYSQL_TEST_URL,
    "TEST_MYSQL_URL is not configured; skipping MySQL integration tests.",
)
class Phase2MySQLTest(unittest.TestCase):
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

    def test_server_and_database_charset(self):
        with db.engine.connect() as connection:
            version = connection.execute(text("SELECT VERSION()")).scalar_one()
            charset = connection.execute(
                text("SELECT @@character_set_database")
            ).scalar_one()
            collation = connection.execute(
                text("SELECT @@collation_database")
            ).scalar_one()
            table_collation = connection.execute(
                text(
                    "SELECT TABLE_COLLATION FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA = DATABASE() "
                    "AND TABLE_NAME = 'donations'"
                )
            ).scalar_one()

        self.assertTrue(version)
        self.assertEqual(charset, "utf8mb4")
        # The database default may be MariaDB's or MySQL's utf8mb4 variant;
        # the application tables declare the portable utf8mb4_unicode_ci.
        self.assertTrue(collation.startswith("utf8mb4"))
        self.assertEqual(table_collation, "utf8mb4_unicode_ci")

    def test_schema_and_seed(self):
        tables = set(inspect(db.engine).get_table_names())
        self.assertTrue(
            {
                "ngos",
                "donations",
                "food_requests",
                "volunteers",
                "ngo_connections",
            }.issubset(tables)
        )

        summary = seed_database()
        for table, expected in SEED_COUNTS.items():
            with self.subTest(table=table):
                self.assertEqual(summary[table]["inserted"], expected)

        self.assertEqual(db.session.query(Ngo).count(), 6)
        self.assertEqual(db.session.query(Donation).count(), 12)
        self.assertEqual(db.session.query(FoodRequest).count(), 5)
        self.assertEqual(db.session.query(Volunteer).count(), 6)

    def test_mysql_check_constraint_and_foreign_key_cascade(self):
        invalid = Donation(
            id="FD-9999",
            food_name="Invalid status test",
            donor_name="Test donor",
            category="Other",
            quantity=1,
            unit="kg",
            prep_date=date.today(),
            prep_time=time(12, 0),
            expiry_time=time(13, 0),
            pickup_location="Test location",
            contact_number="0000000000",
            status="Not a real status",
        )
        db.session.add(invalid)
        with self.assertRaises(DatabaseError):
            db.session.commit()
        db.session.rollback()

        seed_database()
        donation = db.session.get(Donation, "FD-1041")
        self.assertIsNotNone(donation)
        db.session.delete(donation)
        db.session.commit()
        self.assertIsNone(db.session.get(FoodRequest, "RQ-3001"))

    def test_utf8mb4_unicode_round_trip(self):
        ngo = Ngo(
            id="unicode-test",
            name="పరీక్ష ఫౌండేషన్",
            short_name="పరీ",
            area="బెంగళూరు",
            focus="ఆహారం మరియు సేవ",
            needs=["అన్నం", "కూరగాయలు"],
            latitude=12.9716,
            longitude=77.5946,
            response_time="త్వరగా స్పందిస్తుంది",
        )
        db.session.add(ngo)
        db.session.commit()
        db.session.expire_all()

        stored = db.session.get(Ngo, "unicode-test")
        self.assertEqual(stored.name, "పరీక్ష ఫౌండేషన్")
        self.assertEqual(stored.needs, ["అన్నం", "కూరగాయలు"])


if __name__ == "__main__":
    unittest.main()
