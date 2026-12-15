import unittest

from rag_evaluation.pii_quality import pii_quality_threshold


class PIIQualityThresholdTests(unittest.TestCase):
    def test_person_threshold_is_entity_specific(self):
        threshold = pii_quality_threshold(
            "John Smith",
            "[PII_PERSON_A1234567890ABCDEF1234567890ABCDE_1]",
        )

        self.assertEqual(threshold, 0.75)

    def test_account_number_threshold_is_stricter(self):
        threshold = pii_quality_threshold(
            "[PII_ACCOUNT_NUMBER_A1234567890ABCDEF1234567890ABCDE_1]",
        )

        self.assertEqual(threshold, 0.90)

    def test_relationship_query_uses_relationship_threshold(self):
        threshold = pii_quality_threshold(
            "Who reports to [PII_PERSON_A1234567890ABCDEF1234567890ABCDE_1]?",
        )

        self.assertEqual(threshold, 0.85)

    def test_default_threshold_without_pii(self):
        threshold = pii_quality_threshold(
            "What is the minimum balance?",
        )

        self.assertEqual(threshold, 0.70)


if __name__ == "__main__":
    unittest.main()
