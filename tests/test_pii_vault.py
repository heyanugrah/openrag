import os
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from cryptography.fernet import Fernet
from rag_security import pii_vault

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
        self.client.ttls[key] = ttl
        return self

    async def execute(self):
        for (key, field), value in self.pending.items():
            self.client.values.setdefault(key, {})[field] = value


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.ttls = {}

    def pipeline(self, transaction=True):
        return FakePipeline(self)

    async def hgetall(self, key):
        return self.values.get(key, {})


class FakeAnalyzer:
    def analyze(self, text, language, score_threshold):
        findings = []
        for value, entity in (
            ("John Smith", "PERSON"),
            ("42", "EMPLOYEE_ID"),
            ("27ABCDE1234F1Z5", "GSTIN"),
        ):
            start = text.find(value)
            if start >= 0:
                findings.append(
                    SimpleNamespace(
                        start=start,
                        end=start + len(value),
                        entity_type=entity,
                    )
                )
        return findings


class PIITokenVaultTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.redis = FakeRedis()
        self.vault = pii_vault.PIITokenVault(
            "user-1",
             "tenant_1",
            "thread-1",
            client=self.redis,
            ttl_seconds=300,
        )
        self.encryption_key_patch = patch.dict(
            os.environ,
            {"PII_VAULT_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii")},
        )
        self.encryption_key_patch.start()
        self.addCleanup(self.encryption_key_patch.stop)
        self.original_analyzer = pii_vault._analyzer
        pii_vault._analyzer = lambda: FakeAnalyzer()
        self.addCleanup(setattr, pii_vault, "_analyzer", self.original_analyzer)

    async def test_masks_and_restores_identifiers_for_the_scoped_request(self):
        text = "John Smith has Employee ID is 42."

        masked = await self.vault.mask_text(text)

        self.assertNotIn("John Smith", masked)
        self.assertNotIn("42.", masked)
        self.assertEqual(await self.vault.restore_text(masked), text)
        self.assertEqual(self.redis.ttls[self.vault.key], 300)
        self.assertTrue(self.vault.key.startswith("openrag:pii:"))
        stored_values = self.redis.values[self.vault.key].values()
        self.assertNotIn("John Smith", stored_values)
        another_request = pii_vault.PIITokenVault(
            "user-1",
            "tenant_1",
            "thread-1",
            client=FakeRedis(),
        )
        self.assertNotEqual(await another_request.mask_text(text), masked)

    async def test_preserves_retrieval_context_without_detected_pii(self):
        text = "The Platinum account requires a minimum balance of $10,000."

        self.assertEqual(await self.vault.mask_text(text), text)
        self.assertEqual(self.redis.values, {})

    async def test_keeps_identifier_labels_visible_to_the_model(self):
        text = "Look up Employee ID is 42."

        masked = await self.vault.mask_text(text)

        self.assertRegex(
            masked,
            r"Employee ID is \[PII_EMPLOYEE_ID_[A-F0-9]{32}_1\]",
        )
        self.assertEqual(await self.vault.restore_text(masked), text)

    async def test_masks_and_restores_gstin(self):
        text = "GSTIN 27ABCDE1234F1Z5 belongs to the customer."

        masked = await self.vault.mask_text(text)

        self.assertNotIn("27ABCDE1234F1Z5", masked)
        self.assertRegex(
            masked,
            r"GSTIN \[PII_GSTIN_[A-F0-9]{32}_1\]",
        )
        self.assertEqual(await self.vault.restore_text(masked), text)

    async def test_distinguishes_repeated_and_different_people_in_relationships(self):
        class RelationshipAnalyzer:
            def analyze(self, text, language, score_threshold):
                findings = []
                for value in ("Alice", "Bob", "Carol"):
                    cursor = 0
                    while True:
                        start = text.find(value, cursor)
                        if start < 0:
                            break
                        findings.append(
                            SimpleNamespace(
                                start=start,
                                end=start + len(value),
                                entity_type="PERSON",
                            )
                        )
                        cursor = start + len(value)
                return findings

        original_analyzer = pii_vault._analyzer
        pii_vault._analyzer = lambda: RelationshipAnalyzer()
        try:
            text = "Alice reports to Bob. Bob manages Carol."
            masked = await self.vault.mask_text(text)
        finally:
            pii_vault._analyzer = original_analyzer

        person_tokens = re.findall(
            r"\[PII_PERSON_[A-F0-9]{32}_\d+\]",
            masked,
        )
        self.assertEqual(len(person_tokens), 4)
        self.assertEqual(len(set(person_tokens)), 3)
        self.assertEqual(await self.vault.restore_text(masked), text)

    async def test_local_recognizer_masks_people_but_not_organization_names(self):
        test_analyzer = self.original_analyzer
        pii_vault._analyzer = test_analyzer
        try:
            answer = await self.vault.mask_text(
                "John Smith asked about the Platinum account. Employee ID is 42. "
                "GSTIN 27ABCDE1234F1Z5 belongs to the customer."
            )
            tool_result = await self.vault.mask_text(
                '{"employee": {"id": 42, "name": "John Smith"}}'
            )
            history = pii_vault.redact_pii_for_history(
                "John Smith asked about the Platinum account."
            )
        finally:
            pii_vault._analyzer = lambda: FakeAnalyzer()

        self.assertRegex(answer, r"\[PII_PERSON_[A-F0-9]{32}_1\]")
        self.assertIn("Platinum account", answer)
        self.assertRegex(
            answer,
            r"Employee ID is \[PII_EMPLOYEE_ID_[A-F0-9]{32}_1\]",
        )
        self.assertNotIn("27ABCDE1234F1Z5", answer)
        self.assertRegex(tool_result, r'"id": \[PII_[A-Z0-9_]+_1\]')
        self.assertNotIn('"id": 42', tool_result)
        self.assertIn("[REDACTED_PERSON]", history)
        self.assertIn("Platinum account", history)

    async def test_unknown_or_expired_tokens_remain_masked(self):
        token = "[PII_PERSON_99]"

        self.assertEqual(await self.vault.restore_text(token), token)

    async def test_role_gate_requires_the_configured_realm_role(self):
        self.assertTrue(
            pii_vault.has_pii_access(
                {"realm_access": {"roles": ["openrag-pii-access"]}}
            )
        )
        self.assertFalse(
            pii_vault.has_pii_access(
                {"realm_access": {"roles": ["openrag-admin"]}}
            )
        )


if __name__ == "__main__":
    unittest.main()
