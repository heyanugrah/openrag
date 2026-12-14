import os
import tempfile
import unittest

from RAG.upload_paths import UploadFilenameError, safe_upload_path


class SafeUploadPathTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.upload_dir = os.path.join(self.temp_dir.name, "uploads")
        os.makedirs(self.upload_dir)
        self.upload_root = os.path.realpath(self.upload_dir)

    def test_plain_filename_stays_in_upload_dir(self):
        path = safe_upload_path(self.upload_dir, "handbook.pdf")

        self.assertEqual(path, os.path.join(self.upload_root, "handbook.pdf"))

    def test_parent_directory_components_are_stripped(self):
        path = safe_upload_path(self.upload_dir, "../../etc/handbook.pdf")

        self.assertEqual(path, os.path.join(self.upload_root, "handbook.pdf"))
        self.assertEqual(os.path.dirname(path), self.upload_root)

    def test_absolute_path_is_reduced_to_a_file_in_upload_dir(self):
        path = safe_upload_path(self.upload_dir, "/etc/handbook.pdf")

        self.assertEqual(os.path.dirname(path), self.upload_root)

    def test_windows_style_components_are_stripped(self):
        path = safe_upload_path(self.upload_dir, r"..\..\windows\handbook.docx")

        self.assertEqual(path, os.path.join(self.upload_root, "handbook.docx"))

    def test_missing_or_blank_filename_is_rejected(self):
        for filename in (None, "", "   "):
            with self.subTest(filename=filename):
                with self.assertRaises(UploadFilenameError):
                    safe_upload_path(self.upload_dir, filename)

    def test_directory_only_names_are_rejected(self):
        for filename in (".", "..", "../", "/"):
            with self.subTest(filename=filename):
                with self.assertRaises(UploadFilenameError):
                    safe_upload_path(self.upload_dir, filename)

    def test_null_byte_is_rejected(self):
        with self.assertRaises(UploadFilenameError):
            safe_upload_path(self.upload_dir, "handbook\x00.pdf")


if __name__ == "__main__":
    unittest.main()
