"""Phase 6 Stage 3 domain-event email notification tests."""

from __future__ import annotations

import unittest
from datetime import date, datetime
from unittest.mock import patch

from app import create_app
from app.extensions import db
from app.mail import MailDeliveryError
from app.models import Donation, FoodRequest, Ngo, User
from app.seed_data import seed_database


class NotificationTestCase(unittest.TestCase):
    """Shared SQLite setup and workflow helpers."""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")

    def setUp(self):
        with self.app.app_context():
            db.drop_all()
            db.create_all()
            seed_database(now=datetime(2026, 12, 5, 12, 0, 0))
        self.app.config["EMAIL_NOTIFICATIONS_ENABLED"] = True
        self.app.extensions["foodbridge_mail_outbox"].clear()
        self.client = self.app.test_client()

    def tearDown(self):
        self.app.config["EMAIL_NOTIFICATIONS_ENABLED"] = True
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def create_user(self, email, role="donor", full_name="Test User"):
        with self.app.app_context():
            user = User(email=email, full_name=full_name, role=role)
            user.set_password("longpassword1")
            user.mark_email_verified()
            db.session.add(user)
            db.session.commit()
            return user.id

    def link_ngo(self, email, ngo_id):
        with self.app.app_context():
            user = db.session.execute(
                db.select(User).where(User.email == email)
            ).scalar_one()
            ngo = db.session.get(Ngo, ngo_id)
            ngo.user_id = user.id
            db.session.commit()

    def login(self, email):
        client = self.app.test_client()
        response = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "longpassword1"},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        return client

    def mail_messages(self):
        return self.app.extensions["foodbridge_mail_outbox"]

    def mail_to(self, email):
        return [
            message
            for message in self.mail_messages()
            if message["to"] == email
        ]

    def donation_payload(self, **overrides):
        payload = {
            "food_name": "Fresh Vegetable Pulao",
            "donor_name": "Test Donor",
            "category": "Cooked Meals",
            "quantity": 12,
            "unit": "Servings",
            "prep_date": date.today().isoformat(),
            "prep_time": "12:30",
            "expiry_time": "18:30",
            "pickup_location": "Indiranagar Community Hall",
            "contact_number": "98450 12345",
            "description": "Packed in individual boxes.",
        }
        payload.update(overrides)
        return payload

    def create_donation(self, client=None, **overrides):
        response = (client or self.client).post(
            "/api/v1/donations",
            json=self.donation_payload(**overrides),
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["donation"]

    def create_request(self, client, donation_id, ngo_id, note=None):
        response = client.post(
            "/api/v1/requests",
            json={
                "donation_id": donation_id,
                "ngo_id": ngo_id,
                "note": note,
            },
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["request"]

    # ------------------------------------------------------------------
    # Workflow notifications
    # ------------------------------------------------------------------
    def test_donation_and_request_lifecycle_sends_notifications(self):
        donor_id = self.create_user(
            "donor@example.com", "donor", "Dana Donor"
        )
        self.create_user("ngo@example.com", "ngo", "Nina NGO")
        self.link_ngo("ngo@example.com", "annapurna")
        self.create_user("other@example.com", "ngo", "Omar NGO")
        self.link_ngo("other@example.com", "midnight")
        admin_id = self.create_user(
            "admin@example.com", "admin", "Avery Admin"
        )
        self.assertIsInstance(donor_id, int)
        self.assertIsInstance(admin_id, int)

        donor_client = self.login("donor@example.com")
        ngo_client = self.login("ngo@example.com")
        admin_client = self.login("admin@example.com")

        donation = self.create_donation(donor_client)
        self.assertEqual(len(self.mail_messages()), 1)
        receipt = self.mail_messages()[0]
        self.assertEqual(receipt["to"], "donor@example.com")
        self.assertIn(donation["id"], receipt["subject"])
        self.assertIn("Fresh Vegetable Pulao", receipt["text"])
        self.assertIn("Indiranagar Community Hall", receipt["text"])

        first_request = self.create_request(
            ngo_client,
            donation["id"],
            "annapurna",
            note="Can collect before 17:00.",
        )
        request_mail = self.mail_to("donor@example.com")[-1]
        self.assertIn(first_request["id"], request_mail["subject"])
        self.assertIn("Annapurna Seva Trust", request_mail["text"])
        self.assertIn("Can collect before 17:00.", request_mail["text"])

        second_request = self.create_request(
            admin_client, donation["id"], "midnight"
        )
        self.assertIn(
            second_request["id"],
            self.mail_to("donor@example.com")[-1]["subject"],
        )

        approval = donor_client.post(
            f"/api/v1/requests/{first_request['id']}/approve"
        )
        self.assertEqual(approval.status_code, 200, approval.get_json())
        self.assertIn(
            first_request["id"],
            self.mail_to("ngo@example.com")[-1]["subject"],
        )
        self.assertIn(
            first_request["id"],
            self.mail_to("donor@example.com")[-1]["subject"],
        )
        self.assertIn(
            second_request["id"],
            self.mail_to("other@example.com")[-1]["subject"],
        )
        self.assertIn(
            "closed",
            self.mail_to("other@example.com")[-1]["subject"].lower(),
        )

        collection = donor_client.post(
            f"/api/v1/requests/{first_request['id']}/collect"
        )
        self.assertEqual(collection.status_code, 200, collection.get_json())
        self.assertIn(
            "collection receipt",
            self.mail_to("ngo@example.com")[-1]["subject"].lower(),
        )
        self.assertIn(
            "collection receipt",
            self.mail_to("donor@example.com")[-1]["subject"].lower(),
        )
        self.assertIn(
            first_request["id"], self.mail_to("donor@example.com")[-1]["text"]
        )
        self.assertIn(
            "Collected", self.mail_to("donor@example.com")[-1]["text"]
        )

    def test_notification_html_escapes_request_note(self):
        self.create_user("donor@example.com", "donor", "Dana Donor")
        self.create_user("ngo@example.com", "ngo", "Nina NGO")
        self.link_ngo("ngo@example.com", "annapurna")

        donor_client = self.login("donor@example.com")
        ngo_client = self.login("ngo@example.com")
        donation = self.create_donation(donor_client)
        self.create_request(
            ngo_client,
            donation["id"],
            "annapurna",
            note='<script>alert("note")</script> & urgent',
        )

        request_mail = self.mail_to("donor@example.com")[-1]
        self.assertIn("&lt;script&gt;", request_mail["html"])
        self.assertIn("&amp; urgent", request_mail["html"])
        self.assertNotIn("<script>", request_mail["html"])
        self.assertIn('<script>alert("note")</script> & urgent', request_mail["text"])

    def test_rejection_notifies_requesting_ngo(self):
        self.create_user("donor@example.com", "donor", "Dana Donor")
        self.create_user("ngo@example.com", "ngo", "Nina NGO")
        self.link_ngo("ngo@example.com", "annapurna")

        donor_client = self.login("donor@example.com")
        ngo_client = self.login("ngo@example.com")
        donation = self.create_donation(donor_client)
        food_request = self.create_request(
            ngo_client, donation["id"], "annapurna"
        )
        self.mail_messages().clear()

        response = donor_client.post(
            f"/api/v1/requests/{food_request['id']}/reject"
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(len(self.mail_messages()), 1)
        message = self.mail_messages()[0]
        self.assertEqual(message["to"], "ngo@example.com")
        self.assertIn("not approved", message["subject"].lower())
        self.assertIn(food_request["id"], message["text"])
        self.assertIn("remains available", message["text"])

    def test_direct_donation_collection_sends_receipt(self):
        self.create_user("donor@example.com", "donor", "Dana Donor")
        self.create_user("ngo@example.com", "ngo", "Nina NGO")
        self.link_ngo("ngo@example.com", "annapurna")

        donor_client = self.login("donor@example.com")
        ngo_client = self.login("ngo@example.com")
        donation = self.create_donation(donor_client)
        food_request = self.create_request(
            ngo_client, donation["id"], "annapurna"
        )
        approval = donor_client.post(
            f"/api/v1/requests/{food_request['id']}/approve"
        )
        self.assertEqual(approval.status_code, 200, approval.get_json())
        self.mail_messages().clear()

        response = donor_client.post(
            f"/api/v1/donations/{donation['id']}/collect"
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(len(self.mail_messages()), 2)
        recipients = {message["to"] for message in self.mail_messages()}
        self.assertEqual(
            recipients, {"donor@example.com", "ngo@example.com"}
        )
        for message in self.mail_messages():
            self.assertIn("collected", message["subject"].lower())
            self.assertIn(donation["id"], message["text"])
            self.assertIn(food_request["id"], message["text"])
            self.assertIn("Annapurna Seva Trust", message["text"])

    # ------------------------------------------------------------------
    # Failure isolation
    # ------------------------------------------------------------------
    def test_delivery_failure_does_not_break_workflow(self):
        donor_id = self.create_user(
            "donor@example.com", "donor", "Dana Donor"
        )
        donor_client = self.login("donor@example.com")

        with patch(
            "app.notifications.send_email",
            side_effect=MailDeliveryError("simulated outage"),
        ):
            with self.assertLogs("app", level="WARNING") as logs:
                donation = self.create_donation(donor_client)

        self.assertEqual(self.mail_messages(), [])
        with self.app.app_context():
            self.assertIsNotNone(db.session.get(Donation, donation["id"]))
        output = "\n".join(logs.output)
        self.assertIn("donation_created", output)
        self.assertIn(f"user_id={donor_id}", output)
        self.assertNotIn("donor@example.com", output)

    def test_notifications_can_be_disabled(self):
        self.create_user("donor@example.com", "donor", "Dana Donor")
        donor_client = self.login("donor@example.com")
        self.app.config["EMAIL_NOTIFICATIONS_ENABLED"] = False
        try:
            self.create_donation(donor_client)
        finally:
            self.app.config["EMAIL_NOTIFICATIONS_ENABLED"] = True
        self.assertEqual(self.mail_messages(), [])

    def test_failed_action_sends_no_notification(self):
        response = self.client.post(
            "/api/v1/donations", json=self.donation_payload()
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.mail_messages(), [])

    def test_seeded_records_without_accounts_are_skipped(self):
        with self.app.app_context():
            self.assertIsNone(db.session.get(Donation, "FD-1042").created_by)
            self.assertIsNone(db.session.get(FoodRequest, "RQ-3001").ngo.user)
        self.assertEqual(self.mail_messages(), [])


if __name__ == "__main__":
    unittest.main()
