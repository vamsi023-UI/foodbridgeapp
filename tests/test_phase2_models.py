"""Phase 2 model, seed, and CLI tests (SQLite in-memory)."""

from __future__ import annotations

import unittest
from datetime import date, datetime, time

from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.extensions import db
from app.models import Donation, FoodRequest, Ngo, NgoConnection, Volunteer
from app.seed_data import SEED_COUNTS, seed_database


class Phase2ModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")
        cls.context = cls.app.app_context()
        cls.context.push()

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

    def test_expected_tables_are_registered(self):
        tables = set(inspect(db.engine).get_table_names())
        self.assertEqual(
            tables,
            {
                "ngos",
                "donations",
                "food_requests",
                "volunteers",
                "ngo_connections",
                "users",
                "auth_tokens",
                "auth_throttles",
            },
        )

    def test_seed_is_idempotent_and_matches_frontend_counts(self):
        first = seed_database(now=datetime(2026, 12, 5, 12, 0, 0))
        for table, expected in SEED_COUNTS.items():
            with self.subTest(table=table):
                self.assertEqual(first[table]["inserted"], expected)
                self.assertEqual(first[table]["existing"], 0)

        second = seed_database(now=datetime(2026, 12, 5, 12, 0, 0))
        for table, expected in SEED_COUNTS.items():
            with self.subTest(table=table):
                self.assertEqual(second[table]["inserted"], 0)
                self.assertEqual(second[table]["existing"], expected)

        self.assertEqual(db.session.query(Ngo).count(), 6)
        self.assertEqual(db.session.query(Donation).count(), 12)
        self.assertEqual(db.session.query(FoodRequest).count(), 5)
        self.assertEqual(db.session.query(Volunteer).count(), 6)
        self.assertEqual(db.session.query(NgoConnection).count(), 1)

    def test_seed_does_not_overwrite_existing_edits(self):
        seed_database()
        volunteer = db.session.get(Volunteer, "VOL-101")
        volunteer.name = "Meera K. (edited)"
        db.session.commit()

        seed_database()
        db.session.expire_all()

        self.assertEqual(
            db.session.get(Volunteer, "VOL-101").name,
            "Meera K. (edited)",
        )

    def test_seeded_relationships_are_connected(self):
        seed_database()

        donation = db.session.get(Donation, "FD-1041")
        self.assertEqual([request.id for request in donation.requests], ["RQ-3001"])
        self.assertEqual(donation.requests[0].ngo_id, "greenplate")

        reserved = db.session.get(Donation, "FD-1047")
        self.assertEqual(reserved.ngo_id, "sunrise")
        self.assertEqual(reserved.requests[0].status, "Approved")

        connection = db.session.scalar(
            db.select(NgoConnection).where(
                NgoConnection.ngo_id == "greenplate"
            )
        )
        self.assertIsNotNone(connection)
        self.assertEqual(connection.ngo.name, "GreenPlate Collective")

    def test_deleting_a_donation_cascades_to_requests(self):
        seed_database()
        donation = db.session.get(Donation, "FD-1041")
        self.assertEqual(len(donation.requests), 1)

        db.session.delete(donation)
        db.session.commit()

        self.assertIsNone(db.session.get(FoodRequest, "RQ-3001"))

    def test_invalid_donation_status_is_rejected(self):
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

        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    def test_ngo_connection_is_unique(self):
        seed_database()
        db.session.add(NgoConnection(ngo_id="greenplate"))

        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    def test_seed_and_db_check_commands(self):
        runner = self.app.test_cli_runner()

        seeded = runner.invoke(args=["seed"])
        self.assertEqual(seeded.exit_code, 0, seeded.output)
        self.assertIn("Seed complete", seeded.output)
        self.assertIn("6 inserted", seeded.output)

        checked = runner.invoke(args=["db-check"])
        self.assertEqual(checked.exit_code, 0, checked.output)
        self.assertIn("Server: SQLite", checked.output)
        self.assertIn("Current migration: none", checked.output)
        self.assertIn("donations", checked.output)


class NoAutoCreateTest(unittest.TestCase):
    def test_app_factory_does_not_create_tables(self):
        app = create_app("testing")
        with app.app_context():
            self.assertEqual(inspect(db.engine).get_table_names(), [])


if __name__ == "__main__":
    unittest.main()
