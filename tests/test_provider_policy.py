import os
import unittest
from unittest.mock import patch

from rag_security.provider_policy import (
    ProviderPolicyError,
    get_local_ollama_url,
    get_local_qdrant_url,
)


class ProviderPolicyTests(unittest.TestCase):
    def test_allows_loopback_and_docker_host_endpoints(self):
        for url in (
            "http://localhost:11434",
            "http://127.0.0.1:11434",
            "http://[::1]:11434",
            "http://host.docker.internal:11434",
        ):
            with self.subTest(url=url), patch.dict(os.environ, {"OLLAMA_URL": url}):
                self.assertEqual(get_local_ollama_url(), url)

    def test_rejects_remote_or_credential_bearing_endpoints(self):
        for url in (
            "https://api.example.com",
            "http://192.168.1.20:11434",
            "http://user:password@localhost:11434",
            "http://localhost:11434?token=secret",
        ):
            with self.subTest(url=url), patch.dict(os.environ, {"OLLAMA_URL": url}):
                with self.assertRaises(ProviderPolicyError):
                    get_local_ollama_url()

    def test_allows_compose_qdrant_service(self):
        with patch.dict(os.environ, {"QDRANT_URL": "http://qdrant:6333"}):
            self.assertEqual(get_local_qdrant_url(), "http://qdrant:6333")

    def test_rejects_remote_qdrant_endpoints(self):
        for url in (
            "https://vectors.example.com",
            "http://192.168.1.20:6333",
        ):
            with self.subTest(url=url), patch.dict(os.environ, {"QDRANT_URL": url}):
                with self.assertRaises(ProviderPolicyError):
                    get_local_qdrant_url()


if __name__ == "__main__":
    unittest.main()
