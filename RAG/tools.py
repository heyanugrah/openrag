import os
from dotenv import load_dotenv
from langchain_classic.retrievers import ContextualCompressionRetriever
from langchain_ollama import OllamaEmbeddings
from langchain_qdrant import QdrantVectorStore, FastEmbedSparse, RetrievalMode
from qdrant_client import QdrantClient
from langchain_core.tools import create_retriever_tool
#from langchain_community.document_compressors import FlashrankRerank
from mcp_tools.mcp_client import load_mcp_tools
from rag.score_aware_reranker import ScoreAwareCrossEncoderReranker
from rag_security.provider_policy import get_local_ollama_url, get_local_qdrant_url
from langchain_community.cross_encoders import HuggingFaceCrossEncoder
# from langchain_classic.retrievers.document_compressors import CrossEncoderReranker
from qdrant_client.http import models
# from typing import Any
# from langchain_core.documents import Document
# from langchain_core.documents.compressor import BaseDocumentCompressor

load_dotenv()

# Initialize BGE reranker
reranker_model = HuggingFaceCrossEncoder(
    model_name="BAAI/bge-reranker-v2-m3",
    model_kwargs={"device": "cpu"}
)

def _get_retriever_tool(tenant_id:str,user_id:str):

    print("retriever tool called")
    """Internal function to build the Qdrant retriever tool."""

    if not tenant_id:
        raise ValueError("tenant_id is required")
    if not user_id:
        raise ValueError("user_id is required")

    # Initialize Dense embedding model
    embeddings = OllamaEmbeddings(
        model="bge-m3",
        base_url=get_local_ollama_url()
    )

    # Initialize sparse embedding model
    sparse_embeddings = FastEmbedSparse(
        model_name="Qdrant/bm25"
    )

    client = QdrantClient(url=get_local_qdrant_url())

    # Get collection name
    collection_name = os.getenv(
        "COLLECTION_NAME",
        "knowledge_base",
    )

    #Storing in Qdrant database
    vector_db = QdrantVectorStore(
        client=client,
        collection_name=collection_name,
        embedding=embeddings,
        sparse_embedding=sparse_embeddings,
        retrieval_mode=RetrievalMode.HYBRID,
        vector_name="dense",
        sparse_vector_name="sparse",
    )

    access_filter = models.Filter(
        must=
        [
            models.FieldCondition(
                key="tenant_id",
                match=models.MatchValue(value=tenant_id)
            ),
            models.FieldCondition(
                key="user_id",
                match=models.MatchValue(value=user_id)
            )
        ]
    )

    # Retrieve top 20 candidates ( chunks and metadata)
    base_retriever = vector_db.as_retriever(
        search_kwargs={
            "k": 20,
            "filter": access_filter}
    )

    # # Initialize FlashRank reranker
    # compressor = FlashrankRerank(
    #     model="ms-marco-MiniLM-L-12-v2",
    #     top_n=4,
    # )

    # # Apply reranking
    # compression_retriever = ContextualCompressionRetriever(
    #     base_compressor=compressor,
    #     base_retriever=retriever,
    # )

    # Apply reranking
    # compressor = CrossEncoderReranker(
    #     model=reranker_model,
    #     top_n=4
    # )

    # BGE Cross-Encoder Reranker with score tracking
    compressor = ScoreAwareCrossEncoderReranker(
        model=reranker_model,
        top_n=4,
        score_threshold=0.0
    )

    #ContextualCompressionRetriever connects your Qdrant retriever and BGE reranker into one retrieval pipeline.
    #Its purpose is to retrieve documents first and then filter/reorder them using the reranker.
    compression_retriever = ContextualCompressionRetriever(
        base_retriever=base_retriever,
        base_compressor=compressor
    )

    return create_retriever_tool(
        compression_retriever,
        name="document_retriever",
        description=(
            "Searches uploaded documents for information relevant to the user's "
            "question. Use this tool to ground answers in the knowledge base; "
            "if the documents do not contain the answer, say you don't know."
        ),
        response_format="content_and_artifact" #Original retrieved Document objects, including metadata.
    )

# --- Master Tool List ---
async def get_all_tools(tenant_id:str,user_id:str):
    """Returns a list of all active tools to pass to the LangGraph agent."""
    return [
        _get_retriever_tool(tenant_id=tenant_id ,user_id=user_id),
        *(await load_mcp_tools()),
    ]