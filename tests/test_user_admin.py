import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from keycloak.auth import verify_keycloak_token
from keycloak.user_admin import CreateUserRequest, _managed_user
from main import app


class UserAdminTests(unittest.TestCase):
    def setUp(self):
        self.original_overrides = app.dependency_overrides.copy()
        self.claims = {"sub": "user-1", "realm_access": {"roles": []}}
        app.dependency_overrides[verify_keycloak_token] = lambda: self.claims
        self.client = TestClient(app)
        self.addCleanup(self.restore_overrides)

    def restore_overrides(self):
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self.original_overrides)

    def test_non_admin_cannot_list_users(self):
        response = self.client.get("/admin/users")

        self.assertEqual(response.status_code, 403)

    def test_admin_role_is_required_before_service_account_configuration(self):
        self.claims["realm_access"]["roles"].append("openrag-admin")
        with patch("keycloak.user_admin.ADMIN_CLIENT_ID", ""), patch(
            "keycloak.user_admin.ADMIN_CLIENT_SECRET",
            "",
        ):
            response = self.client.get("/admin/users")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "Keycloak user management is not configured.")

    def test_user_response_excludes_unmanaged_credentials(self):
        user = _managed_user(
            {
                "id": "user-1",
                "username": "alex",
                "email": "alex@example.com",
                "firstName": "Alex",
                "lastName": "Rivera",
                "enabled": True,
                "credentials": [{"type": "password", "value": "should-not-return"}],
            }
        )

        self.assertEqual(user.username, "alex")
        self.assertFalse(hasattr(user, "credentials"))

    def test_create_user_rejects_blank_username_and_trims_valid_username(self):
        with self.assertRaises(ValidationError):
            CreateUserRequest(username="   ", temporary_password="temporary")

        request = CreateUserRequest(username="  alex  ", temporary_password="temporary")

        self.assertEqual(request.username, "alex")


if __name__ == "__main__":
    unittest.main()
