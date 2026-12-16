import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from qdrantDb import qdrant_store

class QdrantStoreTests(unittest.TestCase):
    def test_upload_appends_chunks_without_recreating_the_collection(self):
        """A later upload must not delete the documents indexed by an earlier one."""
        chunk = SimpleNamespace(
            page_content="Platinum account minimum balance is ten thousand dollars.",
            metadata={"page": 1},
        )
        mock_embeddings = MagicMock()
        mock_embeddings.embed_documents.return_value = [[0.1] * 768]
        mock_client = MagicMock()
        mock_client.get_collections.return_value.collections = [
            SimpleNamespace(name="knowledge_base")
        ]

        with patch.object(
            qdrant_store,
            "OllamaEmbeddings",
            return_value=mock_embeddings,
        ), patch.object(
            qdrant_store,
            "QdrantClient",
            return_value=mock_client,
        ), patch.dict(os.environ, {"COLLECTION_NAME": "knowledge_base"}):
            result = qdrant_store.add_to_qdrant(
                [chunk],
                document_id="document-1",
                gcs_object_name="documents/document-1.pdf",
                tenant_id="tenant-1",
            )

        mock_client.create_collection.assert_not_called()
        mock_client.upsert.assert_called_once()
        upsert_kwargs = mock_client.upsert.call_args.kwargs
        self.assertEqual(upsert_kwargs["collection_name"], "knowledge_base")
        self.assertEqual(len(upsert_kwargs["points"]), 1)
        point_payload = upsert_kwargs["points"][0].payload
        self.assertEqual(point_payload["metadata"]["document_id"], "document-1")
        self.assertEqual(
            point_payload["metadata"]["gcs_object_name"],
            "documents/document-1.pdf",
        )
        self.assertEqual(result, 1)


if __name__ == "__main__":
    unittest.main()
