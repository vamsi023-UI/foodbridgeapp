"""Phase 6 Stage 2 food-photo validation, storage, and API tests."""

from __future__ import annotations

import io
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from app import create_app
from app.api.domain import donations as donations_module
from app.extensions import db
from app.media import (
    MediaValidationError,
    StorageError,
    build_media_url,
    content_type_for_key,
    get_storage,
    new_storage_key,
    process_image,
    reset_storage,
    storage_key_is_safe,
)
from app.media.storage import LocalMediaStorage, R2MediaStorage
from app.models import Donation
from app.seed_data import seed_database


def image_bytes(
    image_format="JPEG",
    size=(800, 600),
    color=(178, 122, 58),
    mode="RGB",
    **save_options,
):
    buffer = io.BytesIO()
    image = Image.new(mode, size, color)
    try:
        image.save(buffer, format=image_format, **save_options)
    finally:
        image.close()
    return buffer.getvalue()


class MediaTestCase(unittest.TestCase):
    """SQLite app, temporary local media root, and authenticated clients."""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.media_root = Path(self.temp_dir.name) / "uploads"
        self.app.config.update(
            MEDIA_STORAGE_BACKEND="local",
            MEDIA_LOCAL_ROOT=str(self.media_root),
            MEDIA_MAX_BYTES=5 * 1024 * 1024,
            MEDIA_MAX_DIMENSION=2400,
            MEDIA_MAX_PIXELS=40_000_000,
            MEDIA_USER_QUOTA_BYTES=50 * 1024 * 1024,
            MEDIA_TOTAL_QUOTA_BYTES=1024 * 1024 * 1024,
            MAX_CONTENT_LENGTH=6 * 1024 * 1024,
        )
        with self.app.app_context():
            reset_storage()
            db.drop_all()
            db.create_all()
            seed_database(now=datetime(2026, 12, 5, 12, 0, 0))
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            reset_storage()
            db.session.remove()
            db.drop_all()
        self.temp_dir.cleanup()

    # ---- helpers -----------------------------------------------------
    def create_user(
        self,
        email="user@example.com",
        password="longpassword1",
        full_name="Test User",
        role="donor",
    ):
        from app.models import User

        with self.app.app_context():
            user = User(email=email, full_name=full_name, role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            return user.id

    def login_as(self, email, role="donor", password="longpassword1"):
        self.create_user(email=email, password=password, role=role)
        client = self.app.test_client()
        response = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        self.assertEqual(response.status_code, 200)
        return client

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

    def create_donation(self, client):
        response = client.post(
            "/api/v1/donations", json=self.donation_payload()
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()["donation"]

    def upload(
        self,
        client,
        donation_id,
        data,
        filename="meal.jpg",
        content_type="image/jpeg",
        field="image",
    ):
        return client.post(
            f"/api/v1/donations/{donation_id}/image",
            data={field: (io.BytesIO(data), filename, content_type)},
            content_type="multipart/form-data",
        )

    def stored_files(self):
        if not self.media_root.exists():
            return []
        return sorted(
            path.relative_to(self.media_root).as_posix()
            for path in self.media_root.rglob("*")
            if path.is_file()
        )

    def donation_row(self, donation_id):
        with self.app.app_context():
            return db.session.get(Donation, donation_id)


class DonationPhotoApiTest(MediaTestCase):
    def test_owner_uploads_photo_and_public_url_is_served(self):
        owner = self.login_as("owner@example.com")
        donation = self.create_donation(owner)

        response = self.upload(owner, donation["id"], image_bytes())

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()["donation"]
        self.assertEqual(len(self.stored_files()), 1)
        key = self.stored_files()[0]
        self.assertRegex(
            key,
            rf"^donations/{donation['id']}/[a-f0-9]{{32}}\.jpg$",
        )
        self.assertEqual(payload["image_url"], f"/media/{key}")
        self.assertTrue(payload["permissions"]["manage_photo"])
        self.assertNotIn("image_key", payload)

        row = self.donation_row(donation["id"])
        self.assertEqual(row.image_key, key)
        self.assertEqual(row.image_content_type, "image/jpeg")
        self.assertGreater(row.image_size, 0)
        self.assertIsNotNone(row.image_updated_at)
        # Images live in object storage, never in a database BLOB column.
        self.assertNotIn("image_data", Donation.__table__.columns)
        self.assertNotIn("image_blob", Donation.__table__.columns)

        served = owner.get(payload["image_url"])
        self.assertEqual(served.status_code, 200)
        self.assertEqual(served.mimetype, "image/jpeg")
        self.assertIn("immutable", served.headers["Cache-Control"])
        self.assertEqual(served.data[:2], b"\xff\xd8")
        served.close()

        public = self.client.get(
            f"/api/v1/donations/{donation['id']}"
        ).get_json()["donation"]
        self.assertEqual(public["image_url"], payload["image_url"])
        self.assertFalse(public["permissions"]["manage_photo"])

    def test_replacing_and_removing_photo_cleans_up_objects(self):
        owner = self.login_as("owner@example.com")
        donation = self.create_donation(owner)

        first = self.upload(owner, donation["id"], image_bytes())
        first_url = first.get_json()["donation"]["image_url"]
        first_key = first_url.removeprefix("/media/")

        second_data = image_bytes(image_format="PNG")
        second = self.upload(
            owner,
            donation["id"],
            second_data,
            filename="replacement.png",
            content_type="image/png",
        )
        self.assertEqual(second.status_code, 200)
        second_url = second.get_json()["donation"]["image_url"]
        second_key = second_url.removeprefix("/media/")

        self.assertNotEqual(first_key, second_key)
        self.assertFalse((self.media_root / first_key).exists())
        self.assertTrue((self.media_root / second_key).exists())
        self.assertEqual(self.stored_files(), [second_key])

        removed = owner.delete(f"/api/v1/donations/{donation['id']}/image")
        self.assertEqual(removed.status_code, 200)
        removed_donation = removed.get_json()["donation"]
        self.assertIsNone(removed_donation["image_url"])
        self.assertEqual(self.stored_files(), [])
        row = self.donation_row(donation["id"])
        self.assertIsNone(row.image_key)
        self.assertIsNone(row.image_content_type)
        self.assertIsNone(row.image_size)
        self.assertIsNone(row.image_updated_at)

        again = owner.delete(f"/api/v1/donations/{donation['id']}/image")
        self.assertEqual(again.status_code, 404)
        self.assertEqual(again.get_json()["error"]["code"], "NOT_FOUND")

    def test_only_owner_or_admin_can_change_photo(self):
        owner = self.login_as("owner@example.com")
        other = self.login_as("other@example.com")
        admin = self.login_as("admin@example.com", role="admin")
        donation = self.create_donation(owner)

        anonymous = self.upload(
            self.client, donation["id"], image_bytes()
        )
        self.assertEqual(anonymous.status_code, 401)
        self.assertEqual(
            anonymous.get_json()["error"]["code"], "UNAUTHORIZED"
        )

        forbidden = self.upload(other, donation["id"], image_bytes())
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(forbidden.get_json()["error"]["code"], "FORBIDDEN")
        self.assertEqual(self.stored_files(), [])

        uploaded = self.upload(admin, donation["id"], image_bytes())
        self.assertEqual(uploaded.status_code, 200)
        self.assertTrue(
            uploaded.get_json()["donation"]["permissions"]["manage_photo"]
        )

        forbidden_remove = other.delete(
            f"/api/v1/donations/{donation['id']}/image"
        )
        self.assertEqual(forbidden_remove.status_code, 403)
        self.assertEqual(len(self.stored_files()), 1)

    def test_invalid_uploads_are_rejected_without_writing(self):
        owner = self.login_as("owner@example.com")
        donation = self.create_donation(owner)
        endpoint = f"/api/v1/donations/{donation['id']}/image"

        cases = [
            (
                "fake jpeg",
                b"this is not an image",
                "fake.jpg",
                "image/jpeg",
                422,
                "INVALID_IMAGE",
            ),
            (
                "extension mismatch",
                image_bytes(image_format="PNG"),
                "mismatch.jpg",
                "image/jpeg",
                415,
                "IMAGE_TYPE_MISMATCH",
            ),
            (
                "unsupported extension",
                image_bytes(image_format="GIF"),
                "animation.gif",
                "image/gif",
                415,
                "UNSUPPORTED_IMAGE_TYPE",
            ),
            (
                "oversized bytes",
                b"\x00" * (5 * 1024 * 1024 + 1),
                "large.jpg",
                "image/jpeg",
                413,
                "IMAGE_TOO_LARGE",
            ),
        ]
        for label, data, filename, content_type, status, code in cases:
            with self.subTest(case=label):
                response = self.upload(
                    owner,
                    donation["id"],
                    data,
                    filename=filename,
                    content_type=content_type,
                )
                self.assertEqual(response.status_code, status)
                self.assertEqual(
                    response.get_json()["error"]["code"], code
                )
                self.assertIn(
                    "image", response.get_json()["error"]["fields"]
                )

        missing = owner.post(endpoint, data={}, content_type="multipart/form-data")
        self.assertEqual(missing.status_code, 422)
        self.assertEqual(
            missing.get_json()["error"]["code"], "IMAGE_REQUIRED"
        )

        json_upload = owner.post(endpoint, json={"image": "nope"})
        self.assertEqual(json_upload.status_code, 415)
        self.assertEqual(
            json_upload.get_json()["error"]["code"],
            "UNSUPPORTED_MEDIA_TYPE",
        )

        self.assertEqual(self.stored_files(), [])
        self.assertIsNone(self.donation_row(donation["id"]).image_key)

    def test_animated_photos_are_rejected(self):
        owner = self.login_as("owner@example.com")
        donation = self.create_donation(owner)

        first = Image.new("RGB", (64, 64), (200, 150, 80))
        second = Image.new("RGB", (64, 64), (80, 150, 200))
        buffer = io.BytesIO()
        try:
            first.save(
                buffer,
                format="WEBP",
                save_all=True,
                append_images=[second],
                duration=100,
                loop=0,
            )
        finally:
            first.close()
            second.close()

        response = self.upload(
            owner,
            donation["id"],
            buffer.getvalue(),
            filename="wiggle.webp",
            content_type="image/webp",
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.get_json()["error"]["code"], "ANIMATED_IMAGE"
        )

    def test_untrusted_filename_is_never_used_for_storage(self):
        owner = self.login_as("owner@example.com")
        donation = self.create_donation(owner)

        response = self.upload(
            owner,
            donation["id"],
            image_bytes(),
            filename="../../evil name.jpg",
        )
        self.assertEqual(response.status_code, 200)
        key = self.stored_files()[0]
        self.assertNotIn("evil", key)
        self.assertNotIn("..", key)
        self.assertNotIn(" ", key)
        self.assertRegex(
            key, rf"^donations/{donation['id']}/[a-f0-9]{{32}}\.jpg$"
        )

    def test_metadata_is_stripped_and_orientation_is_applied(self):
        owner = self.login_as("owner@example.com")
        donation = self.create_donation(owner)

        exif = Image.Exif()
        exif[274] = 6  # Rotate 90 degrees clockwise when displayed.
        exif[315] = "Test Artist"
        data = image_bytes(
            size=(800, 400), exif=exif.tobytes(), quality=90
        )

        response = self.upload(owner, donation["id"], data)
        self.assertEqual(response.status_code, 200)
        url = response.get_json()["donation"]["image_url"]
        served_response = owner.get(url)
        served = served_response.data
        served_response.close()

        with Image.open(io.BytesIO(served)) as stored:
            self.assertEqual(stored.size, (400, 800))
            self.assertEqual(dict(stored.getexif()), {})
            self.assertEqual(stored.format, "JPEG")

    def test_quota_limits_are_enforced(self):
        owner = self.login_as("owner@example.com")
        donation = self.create_donation(owner)

        self.app.config["MEDIA_USER_QUOTA_BYTES"] = 1
        user_limited = self.upload(owner, donation["id"], image_bytes())
        self.assertEqual(user_limited.status_code, 409)
        self.assertEqual(
            user_limited.get_json()["error"]["code"],
            "MEDIA_QUOTA_EXCEEDED",
        )

        self.app.config["MEDIA_USER_QUOTA_BYTES"] = 50 * 1024 * 1024
        self.app.config["MEDIA_TOTAL_QUOTA_BYTES"] = 1
        total_limited = self.upload(owner, donation["id"], image_bytes())
        self.assertEqual(total_limited.status_code, 409)
        self.assertEqual(
            total_limited.get_json()["error"]["code"],
            "MEDIA_STORAGE_FULL",
        )
        self.assertEqual(self.stored_files(), [])

    def test_quota_excludes_the_photo_being_replaced(self):
        owner = self.login_as("owner@example.com")
        donation = self.create_donation(owner)
        first = self.upload(owner, donation["id"], image_bytes())
        self.assertEqual(first.status_code, 200)

        row = self.donation_row(donation["id"])
        self.app.config["MEDIA_USER_QUOTA_BYTES"] = row.image_size
        replacement = self.upload(
            owner,
            donation["id"],
            image_bytes(size=(100, 100), color=(10, 120, 60)),
        )
        self.assertEqual(replacement.status_code, 200)
        self.assertEqual(len(self.stored_files()), 1)

    def test_deleting_a_donation_removes_its_photo(self):
        owner = self.login_as("owner@example.com")
        donation = self.create_donation(owner)
        uploaded = self.upload(owner, donation["id"], image_bytes())
        self.assertEqual(uploaded.status_code, 200)
        self.assertEqual(len(self.stored_files()), 1)

        deleted = owner.delete(f"/api/v1/donations/{donation['id']}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.stored_files(), [])

    def test_storage_failures_return_a_service_error(self):
        owner = self.login_as("owner@example.com")
        donation = self.create_donation(owner)

        with patch.object(
            donations_module,
            "get_storage",
            side_effect=StorageError("not configured"),
        ):
            unavailable = self.upload(
                owner, donation["id"], image_bytes()
            )
        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(
            unavailable.get_json()["error"]["code"],
            "MEDIA_STORAGE_UNAVAILABLE",
        )

        with self.app.app_context():
            storage = get_storage()
        with patch.object(
            storage, "save", side_effect=StorageError("write failed")
        ):
            failed = self.upload(owner, donation["id"], image_bytes())
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(self.stored_files(), [])
        self.assertIsNone(self.donation_row(donation["id"]).image_key)

    def test_local_media_route_requires_a_safe_key(self):
        for path in (
            "/media/donations/FD-1041/not-a-key.jpg",
            "/media/donations/FD-1041/../secret.jpg",
            "/media/other/FD-1041/" + "a" * 32 + ".jpg",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)

        missing = self.client.get(
            f"/media/donations/FD-1041/{'a' * 32}.jpg"
        )
        self.assertEqual(missing.status_code, 404)

    def test_media_route_is_disabled_for_r2(self):
        self.app.config["MEDIA_STORAGE_BACKEND"] = "r2"
        try:
            response = self.client.get(
                f"/media/donations/FD-1041/{'a' * 32}.jpg"
            )
        finally:
            self.app.config["MEDIA_STORAGE_BACKEND"] = "local"
        self.assertEqual(response.status_code, 404)


class MediaProcessingTest(MediaTestCase):
    def test_process_image_normalizes_formats(self):
        cases = [
            ("JPEG", "jpg", "image/jpeg"),
            ("PNG", "png", "image/png"),
            ("WEBP", "webp", "image/webp"),
        ]
        for image_format, extension, content_type in cases:
            with self.subTest(format=image_format):
                processed = process_image(
                    image_bytes(image_format=image_format, size=(300, 200)),
                    f"meal.{extension}",
                    max_bytes=5 * 1024 * 1024,
                    max_dimension=2400,
                    max_pixels=40_000_000,
                )
                self.assertEqual(processed.extension, extension)
                self.assertEqual(processed.content_type, content_type)
                self.assertEqual((processed.width, processed.height), (300, 200))
                self.assertGreater(len(processed.data), 0)

    def test_process_image_rejects_bad_input(self):
        with self.assertRaises(MediaValidationError) as caught:
            process_image(
                b"",
                "meal.jpg",
                max_bytes=5 * 1024 * 1024,
                max_dimension=2400,
                max_pixels=40_000_000,
            )
        self.assertEqual(caught.exception.code, "IMAGE_REQUIRED")

        with self.assertRaises(MediaValidationError) as caught:
            process_image(
                b"x" * (5 * 1024 * 1024 + 1),
                "meal.jpg",
                max_bytes=5 * 1024 * 1024,
                max_dimension=2400,
                max_pixels=40_000_000,
            )
        self.assertEqual(caught.exception.status, 413)

    def test_dimension_and_pixel_limits_are_enforced(self):
        processed = process_image(
            image_bytes(size=(1200, 800)),
            "large.jpg",
            max_bytes=5 * 1024 * 1024,
            max_dimension=400,
            max_pixels=40_000_000,
        )
        self.assertEqual(max(processed.width, processed.height), 400)

        with self.assertRaises(MediaValidationError) as caught:
            process_image(
                image_bytes(size=(800, 600)),
                "dense.jpg",
                max_bytes=5 * 1024 * 1024,
                max_dimension=2400,
                max_pixels=100_000,
            )
        self.assertEqual(
            caught.exception.code, "IMAGE_DIMENSIONS_TOO_LARGE"
        )

    def test_transparent_images_are_flattened_safely(self):
        data = image_bytes(
            image_format="PNG",
            size=(200, 200),
            color=(0, 0, 0, 0),
            mode="RGBA",
        )
        png = process_image(
            data,
            "transparent.png",
            max_bytes=5 * 1024 * 1024,
            max_dimension=2400,
            max_pixels=40_000_000,
        )
        self.assertEqual(png.extension, "png")
        self.assertEqual(png.content_type, "image/png")

        buffer = io.BytesIO()
        with Image.open(io.BytesIO(png.data)) as flattened:
            self.assertEqual(flattened.mode, "RGBA")
            flattened.convert("RGB").save(buffer, format="JPEG")
        jpeg = process_image(
            buffer.getvalue(),
            "flattened.jpg",
            max_bytes=5 * 1024 * 1024,
            max_dimension=2400,
            max_pixels=40_000_000,
        )
        self.assertEqual(jpeg.extension, "jpg")


class MediaStorageTest(MediaTestCase):
    def test_storage_keys_are_generated_and_validated(self):
        key = new_storage_key("FD-1041", "jpg")
        self.assertTrue(storage_key_is_safe(key))
        self.assertEqual(content_type_for_key(key), "image/jpeg")

        for bad_id in ("", "../FD-1041", "FD 1041", "x" * 41):
            with self.subTest(donation_id=bad_id):
                with self.assertRaises(StorageError):
                    new_storage_key(bad_id, "jpg")

        for bad_extension in ("gif", "exe", ""):
            with self.subTest(extension=bad_extension):
                with self.assertRaises(StorageError):
                    new_storage_key("FD-1041", bad_extension)

        for bad_key in (
            None,
            "",
            "donations/FD-1041/nothex.jpg",
            "donations/FD-1041/" + "a" * 32 + ".gif",
            "../donations/FD-1041/" + "a" * 32 + ".jpg",
            "donations/FD-1041/" + "a" * 32 + ".jpg.exe",
        ):
            with self.subTest(key=bad_key):
                self.assertFalse(storage_key_is_safe(bad_key))

    def test_local_storage_round_trip_and_traversal_protection(self):
        with self.app.app_context():
            storage = LocalMediaStorage(self.media_root)
            key = new_storage_key("FD-1041", "png")
            stored = storage.save(key, b"image-bytes", "image/png")
            self.assertEqual(stored.key, key)
            self.assertTrue(storage.exists(key))
            self.assertEqual((self.media_root / key).read_bytes(), b"image-bytes")
            self.assertEqual(storage.url_for(key), f"/media/{key}")
            storage.delete(key)
            self.assertFalse(storage.exists(key))
            storage.delete(key)  # Deleting a missing object is idempotent.

            for bad_key in ("../escape.jpg", "/absolute.jpg"):
                with self.subTest(key=bad_key):
                    with self.assertRaises(StorageError):
                        storage.save(bad_key, b"x", "image/jpeg")

    def test_build_media_url_ignores_invalid_keys(self):
        with self.app.app_context():
            self.assertIsNone(build_media_url(None))
            self.assertIsNone(build_media_url("not/a/key.jpg"))
            key = new_storage_key("FD-1041", "webp")
            self.assertEqual(build_media_url(key), f"/media/{key}")

    def test_r2_adapter_uses_expected_object_operations(self):
        calls = {}

        class FakeClient:
            def put_object(self, **kwargs):
                calls["put"] = kwargs

            def delete_object(self, **kwargs):
                calls["delete"] = kwargs

            def head_object(self, **kwargs):
                calls["head"] = kwargs

        storage = R2MediaStorage(
            account_id="account",
            access_key_id="key",
            secret_access_key="secret",
            bucket="foodbridge-media",
            public_base_url="https://media.example/",
            client=FakeClient(),
        )
        key = "donations/FD-1041/" + "a" * 32 + ".jpg"
        stored = storage.save(key, b"jpeg-bytes", "image/jpeg")

        self.assertEqual(
            stored.url, f"https://media.example/{key}"
        )
        self.assertEqual(calls["put"]["Bucket"], "foodbridge-media")
        self.assertEqual(calls["put"]["Key"], key)
        self.assertEqual(calls["put"]["ContentType"], "image/jpeg")
        self.assertIn("immutable", calls["put"]["CacheControl"])

        self.assertTrue(storage.exists(key))
        self.assertEqual(calls["head"]["Key"], key)
        storage.delete(key)
        self.assertEqual(calls["delete"]["Key"], key)

        with self.assertRaises(StorageError):
            storage.save("../bad.jpg", b"x", "image/jpeg")

    def test_r2_exists_hides_provider_errors(self):
        class FailingClient:
            def head_object(self, **kwargs):
                raise RuntimeError("denied")

        storage = R2MediaStorage(
            account_id="account",
            access_key_id="key",
            secret_access_key="secret",
            bucket="bucket",
            public_base_url="https://media.example",
            client=FailingClient(),
        )
        self.assertFalse(
            storage.exists("donations/FD-1041/" + "b" * 32 + ".webp")
        )

    def test_storage_errors_surface_as_storage_error(self):
        class FailingClient:
            def put_object(self, **kwargs):
                raise RuntimeError("offline")

        storage = R2MediaStorage(
            account_id="account",
            access_key_id="key",
            secret_access_key="secret",
            bucket="bucket",
            public_base_url="https://media.example",
            client=FailingClient(),
        )
        with self.assertRaises(StorageError):
            storage.save(
                "donations/FD-1041/" + "c" * 32 + ".jpg", b"x", "image/jpeg"
            )


class MediaConfigTest(unittest.TestCase):
    def test_production_rejects_local_media_without_opt_in(self):
        from contextlib import ExitStack
        from unittest.mock import patch

        from app.config import ProductionConfig

        overrides = {
            "SECRET_KEY": "s" * 64,
            "SQLALCHEMY_DATABASE_URI": (
                "mysql+pymysql://user:pass@127.0.0.1:3306/foodbridge"
            ),
            "APP_BASE_URL": "https://foodbridge.example",
            "MAIL_SUPPRESS_SEND": True,
            "MEDIA_STORAGE_BACKEND": "local",
            "MEDIA_ALLOW_LOCAL": False,
        }
        with ExitStack() as stack:
            for name, value in overrides.items():
                stack.enter_context(patch.object(ProductionConfig, name, value))
            with self.assertRaisesRegex(RuntimeError, "MEDIA_STORAGE_BACKEND"):
                create_app("production")

    def test_production_requires_complete_r2_settings(self):
        from contextlib import ExitStack
        from unittest.mock import patch

        from app.config import ProductionConfig

        overrides = {
            "SECRET_KEY": "s" * 64,
            "SQLALCHEMY_DATABASE_URI": (
                "mysql+pymysql://user:pass@127.0.0.1:3306/foodbridge"
            ),
            "APP_BASE_URL": "https://foodbridge.example",
            "MAIL_SUPPRESS_SEND": True,
            "MEDIA_STORAGE_BACKEND": "r2",
            "R2_ACCOUNT_ID": "account",
            "R2_ACCESS_KEY_ID": "key",
            "R2_SECRET_ACCESS_KEY": "secret",
            "R2_BUCKET": "bucket",
            "R2_PUBLIC_BASE_URL": None,
            "R2_ENDPOINT_URL": None,
        }
        with ExitStack() as stack:
            for name, value in overrides.items():
                stack.enter_context(patch.object(ProductionConfig, name, value))
            with self.assertRaisesRegex(RuntimeError, "R2_PUBLIC_BASE_URL"):
                create_app("production")

    def test_media_limits_are_validated(self):
        from contextlib import ExitStack
        from unittest.mock import patch

        from app.config import ProductionConfig

        overrides = {
            "SECRET_KEY": "s" * 64,
            "SQLALCHEMY_DATABASE_URI": (
                "mysql+pymysql://user:pass@127.0.0.1:3306/foodbridge"
            ),
            "APP_BASE_URL": "https://foodbridge.example",
            "MAIL_SUPPRESS_SEND": True,
            "MEDIA_STORAGE_BACKEND": "r2",
            "R2_ACCOUNT_ID": "account",
            "R2_ACCESS_KEY_ID": "key",
            "R2_SECRET_ACCESS_KEY": "secret",
            "R2_BUCKET": "bucket",
            "R2_PUBLIC_BASE_URL": "https://media.example",
            "R2_ENDPOINT_URL": None,
            "MEDIA_MAX_BYTES": 6 * 1024 * 1024,
        }
        with ExitStack() as stack:
            for name, value in overrides.items():
                stack.enter_context(patch.object(ProductionConfig, name, value))
            with self.assertRaisesRegex(RuntimeError, "MEDIA_MAX_BYTES"):
                create_app("production")


if __name__ == "__main__":
    unittest.main()
