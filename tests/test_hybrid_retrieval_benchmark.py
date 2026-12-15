import unittest

from rag_evaluation.hybrid_retrieval_benchmark import (
    BM25,
    calculate_metrics,
    reciprocal_rank_fusion,
)


class HybridRetrievalBenchmarkTests(unittest.TestCase):
    def test_bm25_ranks_exact_keyword_match_first(self):
        bm25 = BM25(
            [
                "The account balance is ten thousand dollars.",
                "Platinum members receive airport lounge access.",
            ]
        )

        ranking = bm25.rank("airport lounge")

        self.assertEqual(ranking[0], 1)

    def test_reciprocal_rank_fusion_combines_rankings(self):
        ranking = reciprocal_rank_fusion(
            [
                [0, 1, 2],
                [1, 0, 2],
            ],
            document_count=3,
        )

        self.assertEqual(ranking[:2], [0, 1])

    def test_metrics_include_recall_precision_mrr_and_ndcg(self):
        metrics = calculate_metrics([2, 1, 0], {0, 2}, k=2)

        self.assertEqual(metrics["recall@2"], 0.5)
        self.assertEqual(metrics["precision@2"], 0.5)
        self.assertEqual(metrics["mrr"], 1.0)
        self.assertGreater(metrics["ndcg@2"], 0.0)


if __name__ == "__main__":
    unittest.main()
