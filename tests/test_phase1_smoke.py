"""Phase 1 smoke tests for the FoodBridge Flask backend."""

import unittest
from pathlib import Path

from app import create_app


class Phase1SmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")
        cls.client = cls.app.test_client()
        cls.root = Path(__file__).resolve().parents[1]

    def test_health_endpoint(self):
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {"ok": True, "message": "FoodBridge backend is running"},
        )
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertEqual(
            response.headers.get("X-Content-Type-Options"), "nosniff"
        )

    def test_frontend_assets_are_served_unchanged(self):
        assets = {
            "/": ("index.html", "text/html"),
            "/style.css": ("style.css", "text/css"),
            "/script.js": ("script.js", "application/javascript"),
            "/api.js": ("api.js", "application/javascript"),
        }

        for url, (filename, mimetype) in assets.items():
            with self.subTest(url=url):
                with self.client.get(url) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.mimetype, mimetype)
                    self.assertEqual(
                        response.data, (self.root / filename).read_bytes()
                    )

        with self.client.get("/") as response:
            html = response.data.decode("utf-8")
            self.assertEqual(response.headers.get("X-Frame-Options"), "SAMEORIGIN")
            self.assertEqual(
                response.headers.get("X-Content-Type-Options"), "nosniff"
            )
        self.assertIn('href="style.css"', html)
        self.assertIn('src="script.js"', html)

    def test_existing_images_are_served(self):
        image_dir = self.root / "images"
        images = [path for path in sorted(image_dir.iterdir()) if path.is_file()]
        self.assertTrue(images, "Expected existing FoodBridge images.")

        for image in images:
            with self.subTest(image=image.name):
                with self.client.get(f"/images/{image.name}") as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertTrue(response.mimetype.startswith("image/"))
                    self.assertEqual(response.data, image.read_bytes())

    def test_backend_files_are_not_exposed(self):
        paths = (
            "/app/config.py",
            "/app/__init__.py",
            "/.env",
            "/.env.example",
            "/requirements.txt",
            "/run.py",
            "/wsgi.py",
            "/migrations/",
            "/static/app/config.py",
            "/images/not-an-image.txt",
            "/images/../app/config.py",
        )
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_unknown_api_route_returns_json_404(self):
        response = self.client.get("/api/v1/does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertTrue(response.is_json)
        payload = response.get_json()
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "NOT_FOUND")

    def test_health_rejects_wrong_method_with_json(self):
        response = self.client.post("/api/v1/health")
        self.assertEqual(response.status_code, 405)
        self.assertTrue(response.is_json)
        self.assertEqual(
            response.get_json()["error"]["code"], "METHOD_NOT_ALLOWED"
        )

    def test_unknown_configuration_is_rejected(self):
        with self.assertRaises(ValueError):
            create_app("not-a-real-configuration")


if __name__ == "__main__":
    unittest.main()
