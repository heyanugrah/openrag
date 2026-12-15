import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from keycloak.auth import verify_keycloak_token
from main import app


class DocumentApiTests(unittest.TestCase):
    def setUp(self):
        self.original_overrides = app.dependency_overrides.copy()
        app.dependency_overrides.clear()
        app.dependency_overrides[verify_keycloak_token] = lambda: {
            "sub": "user-1",
            "preferred_username": "test",
        }
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self.original_overrides)

    def test_list_documents_is_scoped_to_authenticated_owner(self):
        record = SimpleNamespace(
            document_id="document-1",
            filename="guide.pdf",
            status="INDEXED",
            file_size=100,
            total_pages=2,
            gcs_object_name="documents/document-1.pdf",
            uploaded_at=datetime.now(timezone.utc),
        )
        query = MagicMock()
        query.filter.return_value = query
        query.order_by.return_value = query
        query.all.return_value = [record]
        db = MagicMock()
        db.query.return_value = query

        with patch("rag.router.SessionLocal", return_value=db):
            response = self.client.get("/RAG/documents")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["document_id"], "document-1")
        filter_expression = str(query.filter.call_args.args[0])
        self.assertIn("owner_user_id", filter_expression)

    def test_delete_document_requires_owner_match(self):
        query = MagicMock()
        query.filter.return_value = query
        query.first.return_value = None
        db = MagicMock()
        db.query.return_value = query

        with patch("rag.router.SessionLocal", return_value=db):
            response = self.client.delete("/RAG/documents/missing")

        self.assertEqual(response.status_code, 404)
        db.delete.assert_not_called()

    def test_delete_document_removes_storage_and_database_record(self):
        record = SimpleNamespace(
            document_id="document-1",
            gcs_object_name="documents/document-1.pdf",
        )
        query = MagicMock()
        query.filter.return_value = query
        query.first.return_value = record
        db = MagicMock()
        db.query.return_value = query

        with (
            patch("rag.router.SessionLocal", return_value=db),
            patch("rag.router.delete_from_gcs") as delete_gcs,
            patch("rag.router.delete_document_from_qdrant") as delete_qdrant,
        ):
            response = self.client.delete("/RAG/documents/document-1")

        self.assertEqual(response.status_code, 204)
        delete_gcs.assert_called_once_with("documents/document-1.pdf")
        delete_qdrant.assert_called_once_with("document-1")
        db.delete.assert_called_once_with(record)
        db.commit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
