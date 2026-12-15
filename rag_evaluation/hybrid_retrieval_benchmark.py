import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Iterable, Sequence
from langchain_ollama import OllamaEmbeddings
from rag_security.provider_policy import get_local_ollama_url

TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]+")

def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_PATTERN.findall(text)]


class BM25:
    def __init__(self, documents: Sequence[str], k1: float = 1.5, b: float = 0.75):
        self.documents = documents
        self.k1 = k1
        self.b = b
        self.term_frequencies = [Counter(tokenize(document)) for document in documents]
        self.document_lengths = [sum(frequencies.values()) for frequencies in self.term_frequencies]
        self.average_document_length = (
            sum(self.document_lengths) / len(self.document_lengths)
            if self.document_lengths
            else 0.0
        )
        document_frequency: Counter[str] = Counter()
        for frequencies in self.term_frequencies:
            document_frequency.update(frequencies.keys())
        self.document_frequency = document_frequency

    def rank(self, query: str) -> list[int]:
        if not self.documents:
            return []

        query_terms = tokenize(query)
        document_count = len(self.documents)
        scores: list[float] = []
        for index, frequencies in enumerate(self.term_frequencies):
            score = 0.0
            length = self.document_lengths[index]
            length_normalization = 1.0 - self.b + (
                self.b * length / self.average_document_length
            ) if self.average_document_length else 1.0
            for term in set(query_terms):
                frequency = frequencies.get(term, 0)
                if frequency == 0:
                    continue
                document_frequency = self.document_frequency[term]
                inverse_document_frequency = math.log(
                    1.0
                    + (
                        (document_count - document_frequency + 0.5)
                        / (document_frequency + 0.5)
                    )
                )
                score += inverse_document_frequency * (
                    frequency * (self.k1 + 1)
                    / (frequency + self.k1 * length_normalization)
                )
            scores.append(score)
        return sorted(range(document_count), key=lambda index: (-scores[index], index))


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot_product = sum(left_value * right_value for left_value, right_value in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return dot_product / (left_norm * right_norm)


def reciprocal_rank_fusion(
    rankings: Iterable[Sequence[int]],
    document_count: int,
    rrf_k: int = 60,
) -> list[int]:
    scores = [0.0] * document_count
    for ranking in rankings:
        for rank, document_index in enumerate(ranking, start=1):
            scores[document_index] += 1.0 / (rrf_k + rank)
    return sorted(range(document_count), key=lambda index: (-scores[index], index))


def calculate_metrics(
    ranked_indices: Sequence[int],
    relevant_indices: set[int],
    k: int,
) -> dict[str, float]:
    top_k = ranked_indices[:k]
    relevant_retrieved = sum(index in relevant_indices for index in top_k)
    recall = relevant_retrieved / len(relevant_indices) if relevant_indices else 0.0
    precision = relevant_retrieved / k if k else 0.0

    reciprocal_rank = 0.0
    discounted_gain = 0.0
    ideal_gain = 0.0
    for rank, document_index in enumerate(ranked_indices[:k], start=1):
        if document_index in relevant_indices:
            reciprocal_rank = reciprocal_rank or 1.0 / rank
            discounted_gain += 1.0 / math.log2(rank + 1)
    for rank in range(1, min(k, len(relevant_indices)) + 1):
        ideal_gain += 1.0 / math.log2(rank + 1)

    return {
        f"recall@{k}": recall,
        f"precision@{k}": precision,
        "mrr": reciprocal_rank,
        f"ndcg@{k}": discounted_gain / ideal_gain if ideal_gain else 0.0,
    }


def average_metrics(rows: Sequence[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    keys = rows[0].keys()
    return {key: sum(row[key] for row in rows) / len(rows) for key in keys}


def load_benchmark(path: Path) -> dict:
    benchmark = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(benchmark.get("chunks"), list):
        raise ValueError("Benchmark JSON must contain a 'chunks' array.")
    if not isinstance(benchmark.get("queries"), list):
        raise ValueError("Benchmark JSON must contain a 'queries' array.")
    return benchmark


def run_benchmark(
    benchmark: dict,
    *,
    ollama_url: str,
    embedding_model: str,
    k: int,
) -> dict:
    chunks = benchmark["chunks"]
    queries = benchmark["queries"]
    chunk_text = [
        chunk["text"] if isinstance(chunk, dict) else str(chunk)
        for chunk in chunks
    ]

    embeddings = OllamaEmbeddings(model=embedding_model, base_url=ollama_url)
    chunk_vectors = embeddings.embed_documents(chunk_text)

    bm25 = BM25(chunk_text)
    dense_only_rows: list[dict[str, float]] = []
    hybrid_rows: list[dict[str, float]] = []

    for query in queries:
        query_text = query["query"]
        relevant_indices = {int(index) for index in query["relevant_chunk_indices"]}
        query_vector = embeddings.embed_query(query_text)

        dense_scores = [
            cosine_similarity(query_vector, chunk_vector)
            for chunk_vector in chunk_vectors
        ]
        dense_ranking = sorted(
            range(len(chunk_text)),
            key=lambda index: (-dense_scores[index], index),
        )
        bm25_ranking = bm25.rank(query_text)
        hybrid_ranking = reciprocal_rank_fusion(
            [dense_ranking, bm25_ranking],
            len(chunk_text),
        )

        dense_only_rows.append(calculate_metrics(dense_ranking, relevant_indices, k))
        hybrid_rows.append(calculate_metrics(hybrid_ranking, relevant_indices, k))

    return {
        "configuration": {
            "chunk_count": len(chunks),
            "query_count": len(queries),
            "k": k,
            "embedding_model": embedding_model,
            "reranker": "none",
            "fusion": "reciprocal_rank_fusion",
        },
        "dense_only": average_metrics(dense_only_rows),
        "bm25_plus_dense": average_metrics(hybrid_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare dense-only retrieval against BM25+dense retrieval."
    )
    parser.add_argument("benchmark", type=Path, help="JSON benchmark dataset")
    parser.add_argument("--k", type=int, default=4)
    parser.add_argument("--embedding-model", default="nomic-embed-text")
    args = parser.parse_args()

    benchmark = load_benchmark(args.benchmark)
    result = run_benchmark(
        benchmark,
        ollama_url=get_local_ollama_url(),
        embedding_model=args.embedding_model,
        k=args.k,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
