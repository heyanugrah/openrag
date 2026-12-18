from typing import Any
from collections.abc import Sequence
from langchain_core.callbacks import Callbacks
from langchain_core.documents import Document
from langchain_core.documents.compressor import BaseDocumentCompressor


class ScoreAwareCrossEncoderReranker(BaseDocumentCompressor):

    """
    Score and filter documents using cross-encoder relevance scores
    - Sorts the documents.
    - Takes the first four.
    - Rejects scores below zero.
    - Returns A, B and C.
    """

    model: Any
    top_n: int = 4
    score_threshold: float = 0.0

    def compress_documents(
        self,
        documents: Sequence[Document],
        query: str,
        callbacks: Callbacks = None,
    ) -> Sequence[Document]:

        if not documents:
            return []

        scores = self.model.score([
            (query, doc.page_content)
            for doc in documents
        ])

        docs_with_scores = list(zip(documents, scores))

        docs_with_scores.sort(
            key=lambda item: float(item[1]),
            reverse=True,
        )

        # Debug: inspect relevance scores
        for index, (doc, score) in enumerate(docs_with_scores, start=1):
            print(
                f"Rank: {index} | "
                f"Score: {float(score):.4f} | "
                f"Document: {doc.metadata.get('filename', 'Unknown')}"
            )

        selected_docs = []

        for doc, score in docs_with_scores[:self.top_n]:

            score = float(score)
            # Reject chunks below the relevance threshold
            '''
                Reranker score	Action
                4.2	Keep
                3.8	Keep
                0.6	Keep if threshold is 0.0
                -1.2 Reject
            '''
            #Score-based retrieval abstention
            if score < self.score_threshold:
                continue

            selected_doc = Document(
                page_content=doc.page_content,
                metadata={
                    **doc.metadata,
                    "reranker_score": score,
                },
            )
            selected_docs.append(selected_doc)
        return selected_docs