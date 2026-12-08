"""Phase 4 domain API, authorization, workflow, and CLI tests."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta

from app import create_app
from app.extensions import db
from app.models import Donation, FoodRequest, Ngo, User, Volunteer
from app.seed_data import seed_database


class DomainTestCase(unittest.TestCase):
    """Shared SQLite setup and helpers for Phase 4 tests."""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")

    def setUp(self):
        with self.app.app_context():
            db.drop_all()
            db.create_all()
            seed_database(now=datetime(2026, 12, 5, 12, 0, 0))
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def create_user(
        self,
        email="user@example.com",
        password="longpassword1",
        full_name="Test User",
        role="donor",
    ):
        with self.app.app_context():
            user = User(email=email, full_name=full_name, role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            return user.id

    def login(
        self,
        client=None,
        email="user@example.com",
        password="longpassword1",
    ):
        client = client or self.client
        return client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )

    def login_as(self, email, role="donor", password="longpassword1"):
        self.create_user(
            email=email, password=password, role=role
        )
        client = self.app.test_client()
        response = self.login(
            client=client, email=email, password=password
        )
        self.assertEqual(response.status_code, 200)
        return client

    def link_ngo(self, email, ngo_id):
        with self.app.app_context():
            user = db.session.execute(
                db.select(User).where(User.email == email)
            ).scalar_one()
            ngo = db.session.get(Ngo, ngo_id)
            ngo.user_id = user.id
            db.session.commit()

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


class PublicReadTest(DomainTestCase):
    def test_public_donations_are_redacted(self):
        response = self.client.get("/api/v1/donations")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertEqual(len(payload["donations"]), 12)
        for donation in payload["donations"]:
            self.assertNotIn("contact_number", donation)
            self.assertFalse(donation["permissions"]["edit"])
            self.assertFalse(donation["permissions"]["delete"])

    def test_public_volunteers_are_redacted(self):
        response = self.client.get("/api/v1/volunteers")

        self.assertEqual(response.status_code, 200)
        volunteers = response.get_json()["volunteers"]
        self.assertEqual(len(volunteers), 6)
        for volunteer in volunteers:
            self.assertNotIn("phone", volunteer)
            self.assertFalse(volunteer["permissions"]["manage"])

    def test_public_partner_data_is_available(self):
        ngos = self.client.get("/api/v1/ngos")
        connections = self.client.get("/api/v1/connections")
        requests = self.client.get("/api/v1/requests")

        self.assertEqual(ngos.status_code, 200)
        self.assertEqual(len(ngos.get_json()["ngos"]), 6)
        self.assertEqual(connections.status_code, 200)
        self.assertEqual(
            [item["ngo_id"] for item in connections.get_json()["connections"]],
            ["greenplate"],
        )
        self.assertEqual(requests.status_code, 200)
        self.assertEqual(len(requests.get_json()["requests"]), 5)

    def test_unknown_records_return_json_404(self):
        for path in (
            "/api/v1/donations/FD-9999",
            "/api/v1/ngos/missing",
            "/api/v1/requests/RQ-9999",
            "/api/v1/volunteers/VOL-999",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(
                    response.get_json()["error"]["code"], "NOT_FOUND"
                )


class DonationApiTest(DomainTestCase):
    def test_create_requires_authentication(self):
        response = self.client.post(
            "/api/v1/donations", json=self.donation_payload()
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.get_json()["error"]["code"], "UNAUTHORIZED"
        )

    def test_owner_can_create_update_and_delete_with_redaction(self):
        owner = self.login_as("owner@example.com")
        created = owner.post(
            "/api/v1/donations", json=self.donation_payload()
        )

        self.assertEqual(created.status_code, 201)
        donation = created.get_json()["donation"]
        self.assertTrue(donation["id"].startswith("FD-"))
        self.assertEqual(donation["status"], "Available")
        self.assertEqual(donation["contact_number"], "98450 12345")
        self.assertTrue(donation["permissions"]["edit"])
        self.assertIsNotNone(donation["latitude"])
        self.assertIsNotNone(donation["longitude"])

        public = self.app.test_client()
        public_view = public.get(
            f"/api/v1/donations/{donation['id']}"
        ).get_json()["donation"]
        self.assertNotIn("contact_number", public_view)

        updated = owner.patch(
            f"/api/v1/donations/{donation['id']}",
            json={
                "food_name": "Updated Pulao",
                "pickup_location": "Koramangala 5th Block",
            },
        )
        self.assertEqual(updated.status_code, 200)
        updated_donation = updated.get_json()["donation"]
        self.assertEqual(updated_donation["food_name"], "Updated Pulao")
        self.assertEqual(
            updated_donation["pickup_location"], "Koramangala 5th Block"
        )

        other = self.login_as("other@example.com")
        forbidden_update = other.patch(
            f"/api/v1/donations/{donation['id']}",
            json={"food_name": "Not allowed"},
        )
        self.assertEqual(forbidden_update.status_code, 403)
        forbidden_delete = other.delete(
            f"/api/v1/donations/{donation['id']}"
        )
        self.assertEqual(forbidden_delete.status_code, 403)

        deleted = owner.delete(f"/api/v1/donations/{donation['id']}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(
            public.get(
                f"/api/v1/donations/{donation['id']}"
            ).status_code,
            404,
        )

    def test_admin_can_manage_any_donation(self):
        admin = self.login_as("admin@example.com", role="admin")

        response = admin.patch(
            "/api/v1/donations/FD-1041",
            json={"food_name": "Steward edit"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["donation"]["food_name"],
            "Steward edit",
        )

    def test_donation_validation_errors(self):
        owner = self.login_as("owner@example.com")
        future = (date.today() + timedelta(days=1)).isoformat()
        cases = (
            ({"food_name": None}, "food_name"),
            ({"food_name": "A"}, "food_name"),
            ({"food_name": "A" * 161}, "food_name"),
            ({"donor_name": " "}, "donor_name"),
            ({"category": "Snacks"}, "category"),
            ({"unit": "Sacks"}, "unit"),
            ({"quantity": 0}, "quantity"),
            ({"quantity": -1}, "quantity"),
            ({"quantity": "many"}, "quantity"),
            ({"quantity": True}, "quantity"),
            ({"quantity": 1000000}, "quantity"),
            ({"prep_date": "not-a-date"}, "prep_date"),
            ({"prep_date": future}, "prep_date"),
            ({"prep_time": "25:00"}, "prep_time"),
            ({"expiry_time": "noon"}, "expiry_time"),
            ({"contact_number": "123"}, "contact_number"),
            ({"contact_number": "1" * 14}, "contact_number"),
            ({"description": "x" * 2001}, "description"),
        )

        for overrides, field in cases:
            with self.subTest(overrides=overrides):
                response = owner.post(
                    "/api/v1/donations",
                    json=self.donation_payload(**overrides),
                )
                self.assertEqual(response.status_code, 422)
                error = response.get_json()["error"]
                self.assertEqual(error["code"], "VALIDATION_ERROR")
                self.assertIn(field, error["fields"])

    def test_donation_request_requires_json_and_fields(self):
        owner = self.login_as("admin@example.com", role="admin")

        wrong_type = owner.post(
            "/api/v1/donations",
            data="food_name=test",
            content_type="application/x-www-form-urlencoded",
        )
        self.assertEqual(wrong_type.status_code, 415)

        empty_update = owner.patch(
            "/api/v1/donations/FD-1041", json={}
        )
        self.assertEqual(empty_update.status_code, 400)
        self.assertEqual(
            empty_update.get_json()["error"]["code"], "NO_FIELDS"
        )

        unknown_update = owner.patch(
            "/api/v1/donations/FD-1041", json={"status": "Collected"}
        )
        self.assertEqual(unknown_update.status_code, 400)

    def test_collect_reserved_donation_marks_request_collected(self):
        admin = self.login_as("admin@example.com", role="admin")

        response = admin.post("/api/v1/donations/FD-1047/collect")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["donation"]["status"], "Collected")
        self.assertTrue(payload["donation"]["completed_at"])
        self.assertEqual(
            [item["status"] for item in payload["requests"]], ["Collected"]
        )

        again = admin.post("/api/v1/donations/FD-1047/collect")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(
            again.get_json()["error"]["code"], "INVALID_STATE"
        )

        available = admin.post("/api/v1/donations/FD-1041/collect")
        self.assertEqual(available.status_code, 409)

    def test_collect_requires_permission(self):
        donor = self.login_as("donor@example.com")

        response = donor.post("/api/v1/donations/FD-1047/collect")

        self.assertEqual(response.status_code, 403)

    def test_created_donation_persists_for_new_clients(self):
        owner = self.login_as("owner@example.com")
        created = owner.post(
            "/api/v1/donations", json=self.donation_payload()
        ).get_json()["donation"]

        fresh_client = self.app.test_client()
        response = fresh_client.get(
            f"/api/v1/donations/{created['id']}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["donation"]["food_name"],
            "Fresh Vegetable Pulao",
        )


class RequestApiTest(DomainTestCase):
    def test_create_requires_authentication(self):
        response = self.client.post(
            "/api/v1/requests",
            json={"donation_id": "FD-1041", "ngo_id": "annapurna"},
        )

        self.assertEqual(response.status_code, 401)

    def test_linked_ngo_request_approve_and_collect_flow(self):
        owner = self.login_as("owner@example.com")
        donation = owner.post(
            "/api/v1/donations", json=self.donation_payload()
        ).get_json()["donation"]

        self.create_user(
            email="ngo@example.com", role="ngo", full_name="NGO User"
        )
        self.link_ngo("ngo@example.com", "annapurna")
        ngo = self.app.test_client()
        self.assertEqual(
            self.login(client=ngo, email="ngo@example.com").status_code,
            200,
        )

        created = ngo.post(
            "/api/v1/requests",
            json={
                "donation_id": donation["id"],
                "ngo_id": "annapurna",
                "note": "We can collect this evening.",
            },
        )
        self.assertEqual(created.status_code, 201)
        food_request = created.get_json()["request"]
        self.assertEqual(food_request["status"], "Pending")
        self.assertTrue(food_request["permissions"]["approve"] is False)

        duplicate = ngo.post(
            "/api/v1/requests",
            json={
                "donation_id": donation["id"],
                "ngo_id": "annapurna",
            },
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(
            duplicate.get_json()["error"]["code"], "REQUEST_EXISTS"
        )

        approved = owner.post(
            f"/api/v1/requests/{food_request['id']}/approve"
        )
        self.assertEqual(approved.status_code, 200)
        approved_payload = approved.get_json()
        self.assertEqual(approved_payload["request"]["status"], "Approved")
        self.assertEqual(
            approved_payload["donation"]["status"], "Reserved"
        )
        self.assertEqual(
            approved_payload["donation"]["ngo_id"], "annapurna"
        )

        collected = ngo.post(
            f"/api/v1/requests/{food_request['id']}/collect"
        )
        self.assertEqual(collected.status_code, 200)
        collected_payload = collected.get_json()
        self.assertEqual(
            collected_payload["request"]["status"], "Collected"
        )
        self.assertEqual(
            collected_payload["donation"]["status"], "Collected"
        )
        self.assertTrue(collected_payload["donation"]["completed_at"])

    def test_request_authorization_rules(self):
        donor = self.login_as("donor@example.com")
        donor_request = donor.post(
            "/api/v1/requests",
            json={"donation_id": "FD-1042", "ngo_id": "annapurna"},
        )
        self.assertEqual(donor_request.status_code, 403)

        self.create_user(
            email="unlinked@example.com", role="ngo", full_name="Unlinked"
        )
        unlinked = self.app.test_client()
        self.login(client=unlinked, email="unlinked@example.com")
        unlinked_request = unlinked.post(
            "/api/v1/requests",
            json={"donation_id": "FD-1042", "ngo_id": "annapurna"},
        )
        self.assertEqual(unlinked_request.status_code, 403)
        self.assertEqual(
            unlinked_request.get_json()["error"]["code"],
            "NGO_NOT_LINKED",
        )

        self.create_user(
            email="linked@example.com", role="ngo", full_name="Linked"
        )
        self.link_ngo("linked@example.com", "annapurna")
        linked = self.app.test_client()
        self.login(client=linked, email="linked@example.com")
        wrong_ngo = linked.post(
            "/api/v1/requests",
            json={"donation_id": "FD-1042", "ngo_id": "midnight"},
        )
        self.assertEqual(wrong_ngo.status_code, 403)

        created = linked.post(
            "/api/v1/requests",
            json={"donation_id": "FD-1042", "ngo_id": "annapurna"},
        )
        self.assertEqual(created.status_code, 201)
        request_id = created.get_json()["request"]["id"]

        other = self.login_as("other@example.com")
        forbidden = other.post(
            f"/api/v1/requests/{request_id}/approve"
        )
        self.assertEqual(forbidden.status_code, 403)
        forbidden_collect = other.post(
            f"/api/v1/requests/{request_id}/collect"
        )
        self.assertEqual(forbidden_collect.status_code, 403)

    def test_admin_approval_rejects_other_pending_requests(self):
        admin = self.login_as("admin@example.com", role="admin")
        extra = admin.post(
            "/api/v1/requests",
            json={
                "donation_id": "FD-1041",
                "ngo_id": "midnight",
                "note": "Second request",
            },
        )
        self.assertEqual(extra.status_code, 201)
        extra_id = extra.get_json()["request"]["id"]

        approved = admin.post("/api/v1/requests/RQ-3001/approve")

        self.assertEqual(approved.status_code, 200)
        payload = approved.get_json()
        self.assertEqual(payload["request"]["status"], "Approved")
        self.assertEqual(payload["donation"]["status"], "Reserved")
        self.assertEqual(
            [item["id"] for item in payload["rejected_requests"]],
            [extra_id],
        )

        with self.app.app_context():
            self.assertEqual(
                db.session.get(FoodRequest, extra_id).status, "Rejected"
            )

        invalid = admin.post("/api/v1/requests/RQ-3001/reject")
        self.assertEqual(invalid.status_code, 409)

    def test_reject_pending_request_leaves_donation_available(self):
        admin = self.login_as("admin@example.com", role="admin")

        response = admin.post("/api/v1/requests/RQ-3001/reject")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["request"]["status"], "Rejected"
        )
        with self.app.app_context():
            self.assertEqual(
                db.session.get(Donation, "FD-1041").status, "Available"
            )

    def test_request_validation_and_unavailable_donation(self):
        admin = self.login_as("admin@example.com", role="admin")

        missing = admin.post("/api/v1/requests", json={})
        self.assertEqual(missing.status_code, 422)
        self.assertIn("donation_id", missing.get_json()["error"]["fields"])
        self.assertIn("ngo_id", missing.get_json()["error"]["fields"])

        missing_donation = admin.post(
            "/api/v1/requests",
            json={"donation_id": "FD-9999", "ngo_id": "annapurna"},
        )
        self.assertEqual(missing_donation.status_code, 422)

        missing_ngo = admin.post(
            "/api/v1/requests",
            json={"donation_id": "FD-1041", "ngo_id": "missing"},
        )
        self.assertEqual(missing_ngo.status_code, 422)

        long_note = admin.post(
            "/api/v1/requests",
            json={
                "donation_id": "FD-1041",
                "ngo_id": "annapurna",
                "note": "x" * 181,
            },
        )
        self.assertEqual(long_note.status_code, 422)
        self.assertIn("note", long_note.get_json()["error"]["fields"])

        unavailable = admin.post(
            "/api/v1/requests",
            json={"donation_id": "FD-1047", "ngo_id": "annapurna"},
        )
        self.assertEqual(unavailable.status_code, 409)
        self.assertEqual(
            unavailable.get_json()["error"]["code"],
            "DONATION_UNAVAILABLE",
        )


class NgoConnectionTest(DomainTestCase):
    def test_admin_connection_lifecycle(self):
        admin = self.login_as("admin@example.com", role="admin")

        existing = admin.post(
            "/api/v1/connections", json={"ngo_id": "greenplate"}
        )
        self.assertEqual(existing.status_code, 200)

        created = admin.post(
            "/api/v1/connections", json={"ngo_id": "annapurna"}
        )
        self.assertEqual(created.status_code, 201)
        duplicate = admin.post(
            "/api/v1/connections", json={"ngo_id": "annapurna"}
        )
        self.assertEqual(duplicate.status_code, 200)

        public = self.app.test_client()
        connections = public.get("/api/v1/connections").get_json()
        self.assertEqual(
            {item["ngo_id"] for item in connections["connections"]},
            {"greenplate", "annapurna"},
        )

        removed = admin.delete("/api/v1/connections/annapurna")
        self.assertEqual(removed.status_code, 200)
        connections = public.get("/api/v1/connections").get_json()
        self.assertEqual(
            [item["ngo_id"] for item in connections["connections"]],
            ["greenplate"],
        )

    def test_connection_requires_admin(self):
        anonymous = self.client.post(
            "/api/v1/connections", json={"ngo_id": "annapurna"}
        )
        self.assertEqual(anonymous.status_code, 401)

        donor = self.login_as("donor@example.com")
        forbidden = donor.post(
            "/api/v1/connections", json={"ngo_id": "annapurna"}
        )
        self.assertEqual(forbidden.status_code, 403)
        forbidden_delete = donor.delete(
            "/api/v1/connections/greenplate"
        )
        self.assertEqual(forbidden_delete.status_code, 403)

    def test_connection_validation(self):
        admin = self.login_as("admin@example.com", role="admin")

        missing = admin.post("/api/v1/connections", json={})
        self.assertEqual(missing.status_code, 422)
        self.assertIn("ngo_id", missing.get_json()["error"]["fields"])

        unknown = admin.post(
            "/api/v1/connections", json={"ngo_id": "missing"}
        )
        self.assertEqual(unknown.status_code, 422)


class VolunteerApiTest(DomainTestCase):
    def volunteer_payload(self, **overrides):
        payload = {
            "name": "Test Volunteer",
            "phone": "9845012345",
            "area": "Indiranagar",
            "role": "Delivery rider",
            "availability": "Weekends",
        }
        payload.update(overrides)
        return payload

    def test_create_requires_authentication(self):
        response = self.client.post(
            "/api/v1/volunteers", json=self.volunteer_payload()
        )

        self.assertEqual(response.status_code, 401)

    def test_volunteer_manages_own_profile(self):
        volunteer = self.login_as("vol@example.com", role="volunteer")

        created = volunteer.post(
            "/api/v1/volunteers", json=self.volunteer_payload()
        )
        self.assertEqual(created.status_code, 201)
        profile = created.get_json()["volunteer"]
        self.assertTrue(profile["id"].startswith("VOL-"))
        self.assertEqual(profile["phone"], "9845012345")
        self.assertTrue(profile["active"])
        self.assertTrue(profile["permissions"]["manage"])

        public = self.app.test_client()
        listing = public.get("/api/v1/volunteers").get_json()["volunteers"]
        public_row = next(
            item for item in listing if item["id"] == profile["id"]
        )
        self.assertNotIn("phone", public_row)
        self.assertFalse(public_row["permissions"]["manage"])

        toggled = volunteer.patch(
            f"/api/v1/volunteers/{profile['id']}",
            json={"active": False},
        )
        self.assertEqual(toggled.status_code, 200)
        self.assertFalse(toggled.get_json()["volunteer"]["active"])

        duplicate = volunteer.post(
            "/api/v1/volunteers", json=self.volunteer_payload()
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(
            duplicate.get_json()["error"]["code"],
            "VOLUNTEER_PROFILE_EXISTS",
        )

    def test_other_users_cannot_toggle_seeded_volunteers(self):
        donor = self.login_as("donor@example.com")

        response = donor.patch(
            "/api/v1/volunteers/VOL-101", json={"active": False}
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_multiple_and_toggle_any(self):
        admin = self.login_as("admin@example.com", role="admin")

        first = admin.post(
            "/api/v1/volunteers", json=self.volunteer_payload()
        )
        second = admin.post(
            "/api/v1/volunteers",
            json=self.volunteer_payload(name="Second Volunteer"),
        )
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)

        toggled = admin.patch(
            "/api/v1/volunteers/VOL-101", json={"active": False}
        )
        self.assertEqual(toggled.status_code, 200)

    def test_volunteer_validation_errors(self):
        volunteer = self.login_as("vol@example.com", role="volunteer")
        cases = (
            ({"name": None}, "name"),
            ({"name": "A"}, "name"),
            ({"phone": "123"}, "phone"),
            ({"area": ""}, "area"),
            ({"role": "Astronaut"}, "role"),
            ({"availability": "Someday"}, "availability"),
        )

        for overrides, field in cases:
            with self.subTest(overrides=overrides):
                response = volunteer.post(
                    "/api/v1/volunteers",
                    json=self.volunteer_payload(**overrides),
                )
                self.assertEqual(response.status_code, 422)
                self.assertIn(field, response.get_json()["error"]["fields"])

        created = volunteer.post(
            "/api/v1/volunteers", json=self.volunteer_payload()
        ).get_json()["volunteer"]
        invalid_toggle = volunteer.patch(
            f"/api/v1/volunteers/{created['id']}", json={"active": "yes"}
        )
        self.assertEqual(invalid_toggle.status_code, 422)


class DomainCsrfTest(DomainTestCase):
    def setUp(self):
        super().setUp()
        self.app.config["WTF_CSRF_ENABLED"] = True
        self.addCleanup(
            self.app.config.__setitem__,
            "WTF_CSRF_ENABLED",
            False,
        )

    def _token(self, client=None):
        response = (client or self.client).get("/api/v1/auth/csrf")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def test_domain_write_requires_csrf_token(self):
        self.create_user(email="owner@example.com")
        token = self._token()
        login_response = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "owner@example.com",
                "password": "longpassword1",
            },
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(login_response.status_code, 200)
        fresh_token = login_response.get_json()["csrf_token"]

        missing = self.client.post(
            "/api/v1/donations", json=self.donation_payload()
        )
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(
            missing.get_json()["error"]["code"], "CSRF_TOKEN_INVALID"
        )

        created = self.client.post(
            "/api/v1/donations",
            json=self.donation_payload(),
            headers={"X-CSRFToken": fresh_token},
        )
        self.assertEqual(created.status_code, 201)

    def test_admin_connection_requires_csrf_token(self):
        self.create_user(
            email="admin@example.com", role="admin", full_name="Admin"
        )
        token = self._token()
        login_response = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "admin@example.com",
                "password": "longpassword1",
            },
            headers={"X-CSRFToken": token},
        )
        fresh_token = login_response.get_json()["csrf_token"]

        missing = self.client.post(
            "/api/v1/connections", json={"ngo_id": "annapurna"}
        )
        self.assertEqual(missing.status_code, 400)

        created = self.client.post(
            "/api/v1/connections",
            json={"ngo_id": "annapurna"},
            headers={"X-CSRFToken": fresh_token},
        )
        self.assertEqual(created.status_code, 201)


class LinkNgoCommandTest(DomainTestCase):
    def invoke(self, email, ngo_id):
        return self.app.test_cli_runner().invoke(
            args=[
                "link-ngo",
                "--email",
                email,
                "--ngo-id",
                ngo_id,
            ]
        )

    def test_link_ngo_account(self):
        user_id = self.create_user(
            email="ngo@example.com", role="ngo", full_name="NGO User"
        )

        result = self.invoke("ngo@example.com", "annapurna")

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Linked account", result.output)
        with self.app.app_context():
            self.assertEqual(
                db.session.get(Ngo, "annapurna").user_id, user_id
            )

        again = self.invoke("ngo@example.com", "annapurna")
        self.assertEqual(again.exit_code, 0, again.output)

    def test_link_ngo_rejects_invalid_requests(self):
        self.create_user(
            email="donor@example.com", role="donor", full_name="Donor"
        )
        self.create_user(
            email="ngo@example.com", role="ngo", full_name="NGO"
        )
        self.create_user(
            email="other@example.com", role="ngo", full_name="Other NGO"
        )
        self.link_ngo("other@example.com", "midnight")

        cases = (
            ("donor@example.com", "annapurna"),
            ("missing@example.com", "annapurna"),
            ("ngo@example.com", "missing"),
            ("ngo@example.com", "midnight"),
        )
        for email, ngo_id in cases:
            with self.subTest(email=email, ngo_id=ngo_id):
                result = self.invoke(email, ngo_id)
                self.assertNotEqual(result.exit_code, 0)

    def test_link_ngo_rejects_account_already_linked_elsewhere(self):
        self.create_user(
            email="first@example.com", role="ngo", full_name="First NGO"
        )
        self.create_user(
            email="second@example.com", role="ngo", full_name="Second NGO"
        )
        self.assertEqual(
            self.invoke("first@example.com", "annapurna").exit_code, 0
        )

        result = self.invoke("second@example.com", "annapurna")

        self.assertNotEqual(result.exit_code, 0)


class OwnershipModelTest(DomainTestCase):
    def test_ownership_columns_and_relationships(self):
        user_id = self.create_user(
            email="vol@example.com", role="volunteer"
        )
        with self.app.app_context():
            donation = db.session.get(Donation, "FD-1041")
            donation.created_by_id = user_id
            ngo = db.session.get(Ngo, "annapurna")
            ngo.user_id = user_id
            volunteer = Volunteer(
                id="VOL-999",
                name="Owned Volunteer",
                phone="9845099999",
                area="Indiranagar",
                role="Delivery rider",
                availability="Anytime",
                user_id=user_id,
            )
            db.session.add(volunteer)
            db.session.commit()
            db.session.expire_all()

            user = db.session.get(User, user_id)
            self.assertEqual(user.donations[0].id, "FD-1041")
            self.assertEqual(user.ngo.id, "annapurna")
            self.assertEqual(user.volunteer.id, "VOL-999")
