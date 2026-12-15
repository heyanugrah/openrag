import os
import tempfile
import unittest
from unittest.mock import patch
from rabbit.celery_app import celery_app
from tasks.ingestion_tasks import chunking_task

class CeleryIngestionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.downloaded_file = os.path.join(self.temp_dir.name, "downloaded.pdf")
        with open(self.downloaded_file, "wb") as file:
            file.write(b"%PDF-1.4")

    def test_celery_task_is_registered_by_name(self):
        registered_task = celery_app.tasks.get(
            "tasks.ingestion_tasks.chunking_task"
        )

        self.assertIsNotNone(registered_task)

    def test_successful_task_downloads_extracts_chunks_and_indexes(self):
        fake_documents = [object()]
        fake_chunks = [object(), object()]

        with (
            patch(
                "tasks.ingestion_tasks.download_from_gcs",
                return_value=self.downloaded_file,
            ) as download,
            patch(
                "tasks.ingestion_tasks.load_files",
                return_value=fake_documents,
            ) as load_files,
            patch(
                "tasks.ingestion_tasks.chunk_documents",
                return_value=fake_chunks,
            ) as chunk_documents,
            patch(
                "tasks.ingestion_tasks.add_to_qdrant"
            ) as add_to_qdrant,
            patch(
                "tasks.ingestion_tasks._update_document_status"
            ) as update_status,
        ):
            result = chunking_task.run(
                document_id="document-123",
                gcs_object_name="documents/document-123.pdf",
            )

        download.assert_called_once_with(
            "documents/document-123.pdf",
            "temp/document-123.pdf",
        )
        load_files.assert_called_once_with(self.downloaded_file)
        chunk_documents.assert_called_once_with(fake_documents)
        add_to_qdrant.assert_called_once_with(
            fake_chunks,
            document_id="document-123",
            gcs_object_name="documents/document-123.pdf",
        )
        self.assertEqual(
            [call.args[1] for call in update_status.call_args_list],
            ["PROCESSING", "INDEXED"],
        )
        self.assertIsInstance(result, str)
        self.assertFalse(os.path.exists(self.downloaded_file))

    def test_task_removes_download_when_extraction_fails(self):
        with (
            patch(
                "tasks.ingestion_tasks.download_from_gcs",
                return_value=self.downloaded_file,
            ),
            patch(
                "tasks.ingestion_tasks.load_files",
                side_effect=RuntimeError("OCR failed"),
            ),
            patch(
                "tasks.ingestion_tasks.chunk_documents"
            ) as chunk_documents,
            patch(
                "tasks.ingestion_tasks.add_to_qdrant"
            ) as add_to_qdrant,
            patch(
                "tasks.ingestion_tasks._update_document_status"
            ) as update_status,
        ):
            with self.assertRaisesRegex(RuntimeError, "OCR failed"):
                chunking_task.run(
                    document_id="document-456",
                    gcs_object_name="documents/document-456.pdf",
                )

        chunk_documents.assert_not_called()
        add_to_qdrant.assert_not_called()
        self.assertIn("FAILED", [call.args[1] for call in update_status.call_args_list])
        self.assertFalse(os.path.exists(self.downloaded_file))

    def test_task_removes_download_when_qdrant_indexing_fails(self):
        fake_documents = [object()]
        fake_chunks = [object()]

        with (
            patch(
                "tasks.ingestion_tasks.download_from_gcs",
                return_value=self.downloaded_file,
            ),
            patch(
                "tasks.ingestion_tasks.load_files",
                return_value=fake_documents,
            ),
            patch(
                "tasks.ingestion_tasks.chunk_documents",
                return_value=fake_chunks,
            ),
            patch(
                "tasks.ingestion_tasks.add_to_qdrant",
                side_effect=RuntimeError("Qdrant unavailable"),
            ),
            patch(
                "tasks.ingestion_tasks._update_document_status"
            ) as update_status,
        ):
            with self.assertRaisesRegex(RuntimeError, "Qdrant unavailable"):
                chunking_task.run(
                    document_id="document-789",
                    gcs_object_name="documents/document-789.pdf",
                )

        self.assertFalse(os.path.exists(self.downloaded_file))
        self.assertIn("FAILED", [call.args[1] for call in update_status.call_args_list])

    def test_task_failure_is_propagated_to_celery(self):
        with (
            patch(
                "tasks.ingestion_tasks.download_from_gcs",
                side_effect=RuntimeError("GCS download failed"),
            ),
            patch(
                "tasks.ingestion_tasks.load_files"
            ) as load_files,
            patch(
                "tasks.ingestion_tasks._update_document_status"
            ) as update_status,
        ):
            with self.assertRaisesRegex(RuntimeError, "GCS download failed"):
                chunking_task.run(
                    document_id="document-001",
                    gcs_object_name="documents/document-001.pdf",
                )

        load_files.assert_not_called()
        self.assertIn("FAILED", [call.args[1] for call in update_status.call_args_list])


if __name__ == "__main__":
    unittest.main()
