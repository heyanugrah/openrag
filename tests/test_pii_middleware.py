import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from cryptography.fernet import Fernet
from langchain.agents.middleware import ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest
from rag_security import pii_vault
from rag_security.pii_middleware import create_pii_middleware


class FakeAnalyzer:
    def analyze(self, text, language, score_threshold):
        start = text.find("John Smith")
        if start < 0:
            return []
        return [
            SimpleNamespace(
                start=start,
                end=start + len("John Smith"),
                entity_type="PERSON",
            )
        ]


class FakePipeline:
    def __init__(self, client):
        self.client = client
        self.pending = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    def hset(self, key, field, value):
        self.pending[(key, field)] = value
        return self

    def expire(self, key, ttl):
        return self

    async def execute(self):
        for (key, field), value in self.pending.items():
            self.client.values.setdefault(key, {})[field] = value


class FakeRedis:
    def __init__(self):
        self.values = {}

    def pipeline(self, transaction=True):
        return FakePipeline(self)

    async def hgetall(self, key):
        return self.values.get(key, {})


class PIIMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.encryption_key_patch = patch.dict(
            os.environ,
            {"PII_VAULT_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii")},
        )
        self.encryption_key_patch.start()
        self.addCleanup(self.encryption_key_patch.stop)
        self.original_analyzer = pii_vault._analyzer
        pii_vault._analyzer = lambda: FakeAnalyzer()
        self.addCleanup(setattr, pii_vault, "_analyzer", self.original_analyzer)
        self.vault = pii_vault.PIITokenVault(
            "user-1",
            "tenant-1",
            "thread_1",
            client=FakeRedis(),
        )
        self.model_middleware, self.tool_middleware = create_pii_middleware(self.vault)

    async def test_model_boundary_masks_request_and_response(self):
        request = ModelRequest(
            model=None,
            messages=[HumanMessage(content="Find John Smith's record.")],
        )

        async def handler(safe_request):
            self.assertNotIn("John Smith", safe_request.messages[0].content)
            return ModelResponse(result=[AIMessage(content="John Smith")])

        response = await self.model_middleware.awrap_model_call(request, handler)

        self.assertNotIn("John Smith", response.result[0].content)

    async def test_tool_boundary_restores_only_for_tool_and_masks_its_result(self):
        masked_query = await self.vault.mask_text("John Smith")
        request = ToolCallRequest(
            tool_call={
                "name": "document_retriever",
                "args": {"query": masked_query},
                "id": "tool-call-1",
            },
            tool=None,
            state={},
            runtime=None,
        )

        async def handler(restored_request):
            self.assertEqual(restored_request.tool_call["args"]["query"], "John Smith")
            return ToolMessage(content="Record for John Smith", tool_call_id="tool-call-1")

        response = await self.tool_middleware.awrap_tool_call(request, handler)

        self.assertNotIn("John Smith", response.content)
        self.assertRegex(
            response.content,
            r"\[PII_PERSON_[A-F0-9]{32}_1\]",
        )


if __name__ == "__main__":
    unittest.main()
