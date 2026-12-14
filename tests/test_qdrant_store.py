import os
import unittest
from unittest.mock import patch

from qdrantDb import qdrant_store


class QdrantStoreTests(unittest.TestCase):
    def test_upload_appends_chunks_without_recreating_the_collection(self):
        """A later upload must not delete the documents indexed by an earlier one."""
        chunks = ["Platinum account minimum balance is ten thousand dollars."]

        with patch.object(
            qdrant_store.QdrantVectorStore, "from_documents"
        ) as from_documents, patch.object(
            qdrant_store, "OllamaEmbeddings"
        ), patch.dict(os.environ, {"COLLECTION_NAME": "knowledge_base"}):
            result = qdrant_store.add_to_qdrant(chunks)

        self.assertIs(result, from_documents.return_value)
        self.assertEqual(from_documents.call_args.args[0], chunks)
        options = from_documents.call_args.kwargs
        self.assertFalse(options["force_recreate"])
        self.assertEqual(options["collection_name"], "knowledge_base")


if __name__ == "__main__":
    unittest.main()
