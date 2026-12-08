"""Phase 6 Stage 2 frontend contracts for food-photo uploads."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

PHOTO_TRANSLATION_KEYS = (
    "photo_label",
    "photo_hint",
    "photo_choose",
    "photo_browse",
    "photo_change",
    "photo_remove",
    "err_photo_type",
    "err_photo_size",
    "toast_photo_create_failed",
    "toast_photo_update_failed",
    "toast_photo_remove_failed",
)


class Phase6MediaFrontendContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.html = (cls.root / "index.html").read_text(encoding="utf-8")
        cls.script = (cls.root / "script.js").read_text(encoding="utf-8")
        cls.api = (cls.root / "api.js").read_text(encoding="utf-8")
        cls.styles = (cls.root / "style.css").read_text(encoding="utf-8")

    def translation_row(self, key):
        marker = f'"{key}": ['
        start = self.script.index(marker)
        array_start = start + len(marker) - 1
        depth = 0
        in_string = False
        escaped = False

        for index in range(array_start, len(self.script)):
            character = self.script[index]
            if in_string:
                if escaped:
                    escaped = False
                elif character == "\\":
                    escaped = True
                elif character == '"':
                    in_string = False
            else:
                if character == '"':
                    in_string = True
                elif character == "[":
                    depth += 1
                elif character == "]":
                    depth -= 1
                    if depth == 0:
                        return json.loads(
                            self.script[array_start : index + 1]
                        )

        self.fail(f"Translation row {key!r} is not a closed array.")

    def test_photo_translations_cover_all_five_languages(self):
        for key in PHOTO_TRANSLATION_KEYS:
            with self.subTest(key=key):
                row = self.translation_row(key)
                self.assertEqual(len(row), 5)
                self.assertTrue(all(value.strip() for value in row))
                self.assertNotIn(key, row[0])

    def test_form_has_accessible_photo_picker_and_preview(self):
        for identifier in (
            'id="food-photo"',
            'id="food-photo-label"',
            'id="food-photo-hint"',
            'id="photo-drop"',
            'id="photo-preview"',
            'id="photo-placeholder"',
            'id="photo-remove-btn"',
            'id="photo-change-label"',
        ):
            with self.subTest(identifier=identifier):
                self.assertIn(identifier, self.html)

        self.assertIn('type="file"', self.html)
        self.assertIn("accept=\".jpg,.jpeg,.png,.webp", self.html)
        self.assertIn('aria-labelledby="food-photo-label"', self.html)
        self.assertIn('aria-describedby="food-photo-hint"', self.html)
        self.assertIn("JPG, PNG or WebP", self.html)
        self.assertIn("5 MB", self.html)

    def test_client_validates_type_size_and_cleans_preview_urls(self):
        self.assertIn("const PHOTO_MAX_BYTES = 5 * 1024 * 1024;", self.script)
        for content_type in (
            "image/jpeg",
            "image/jpg",
            "image/png",
            "image/webp",
        ):
            with self.subTest(content_type=content_type):
                self.assertIn(f"'{content_type}'", self.script)
        self.assertIn("URL.createObjectURL(file)", self.script)
        self.assertIn("URL.revokeObjectURL(state.photoPreviewUrl)", self.script)
        self.assertIn("function photoFileError(file)", self.script)
        self.assertIn("function handlePhotoChange(event)", self.script)
        self.assertIn("function removeSelectedPhoto()", self.script)
        self.assertIn("function resetPhotoField()", self.script)
        self.assertIn("function syncPhotoFieldUi()", self.script)
        self.assertIn("photoRemoveExisting", self.script)
        self.assertIn("showExistingPhoto(donation.imageUrl)", self.script)

    def test_api_client_uploads_multipart_without_manual_content_type(self):
        self.assertIn("uploadImage(id, file)", self.api)
        self.assertIn("removeImage(id)", self.api)
        self.assertIn("const form = new FormData();", self.api)
        self.assertIn("form.append('image', file);", self.api)
        self.assertIn("config.formData", self.api)
        self.assertIn("/image`", self.api)
        self.assertIn("method: 'DELETE'", self.api)
        # The browser must be allowed to set the multipart boundary.
        self.assertNotIn(
            "headers['Content-Type'] = 'multipart/form-data'", self.api
        )

    def test_cards_render_uploaded_photos_with_category_fallback(self):
        self.assertIn("const photoUrl = donation.imageUrl || meta.image;", self.script)
        self.assertIn("imageUrl: row.image_url || ''", self.script)
        self.assertIn("imageUpdatedAt: row.image_updated_at || null", self.script)
        self.assertIn("this.onerror=null;this.src='${meta.image}';", self.script)
        self.assertIn("escapeHtml(photoUrl)", self.script)
        self.assertIn("donation-photo${donation.imageUrl ? ' is-uploaded' : ''}", self.script)
        self.assertIn("is-uploaded", self.styles)
        self.assertIn(".photo-drop", self.styles)
        self.assertIn(".photo-preview", self.styles)
        self.assertIn(".photo-change", self.styles)
        self.assertIn(".photo-remove", self.styles)

    def test_photo_actions_run_only_after_listing_save(self):
        start = self.script.index("async function handleDonationSubmit")
        end = self.script.index("function startEditDonation", start)
        submit = self.script[start:end]

        create_index = submit.index(
            "await window.FoodBridgeAPI.donations.create(payload)"
        )
        create_branch = submit[
            create_index : submit.index("state.donations.unshift", create_index)
        ]
        upload_index = create_branch.index(
            "await window.FoodBridgeAPI.donations.uploadImage("
        )
        self.assertLess(0, upload_index)

        self.assertIn("photoActionForSubmit()", submit)
        self.assertIn("photoFailureToast(", submit)
        self.assertIn("toast_photo_create_failed", self.script)
        self.assertIn("toast_photo_update_failed", self.script)
        self.assertIn("toast_photo_remove_failed", self.script)

    def test_photos_are_not_persisted_in_browser_storage_or_data_urls(self):
        for store in ("localStorage", "sessionStorage", "indexedDB"):
            with self.subTest(store=store):
                self.assertNotIn(f"{store}.setItem('photo", self.script)
        self.assertNotIn("FileReader", self.script)
        self.assertNotIn("readAsDataURL", self.script)
        self.assertNotIn("base64", self.script.lower())

    def test_photo_endpoint_and_permission_contracts_exist(self):
        self.assertIn('"manage_photo": can_manage', (
            self.root / "app" / "api" / "domain" / "common.py"
        ).read_text(encoding="utf-8"))
        donations = (
            self.root / "app" / "api" / "domain" / "donations.py"
        ).read_text(encoding="utf-8")
        self.assertIn('"/donations/<donation_id>/image"', donations)
        self.assertIn("def upload_donation_image", donations)
        self.assertIn("def delete_donation_image", donations)
        self.assertIn("process_image(", donations)
        self.assertIn("_media_quota_total(", donations)


if __name__ == "__main__":
    unittest.main()
