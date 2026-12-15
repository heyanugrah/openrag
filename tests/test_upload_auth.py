import unittest

from fastapi.testclient import TestClient

from keycloak.auth import verify_keycloak_token
from main import app


class UploadAuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.original_overrides = app.dependency_overrides.copy()
        app.dependency_overrides.clear()
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self.original_overrides)

    def test_upload_requires_authentication(self):
        response = self.client.post(
            "/RAG/upload",
            files={"file": ("document.pdf", b"%PDF-1.4", "application/pdf")},
        )

        self.assertIn(response.status_code, (401, 403))

    def test_upload_requires_authenticated_user_subject(self):
        app.dependency_overrides[verify_keycloak_token] = lambda: {"sub": ""}

        response = self.client.post(
            "/RAG/upload",
            files={"file": ("document.pdf", b"%PDF-1.4", "application/pdf")},
        )

        self.assertEqual(response.status_code, 401)
        self.assertIn("Authenticated user ID", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
