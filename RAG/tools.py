from dotenv import load_dotenv
from langchain_classic.retrievers import ContextualCompressionRetriever
from langchain_ollama import OllamaEmbeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient
from langchain_core.tools import create_retriever_tool
import os
from langchain_community.document_compressors import FlashrankRerank
from mcp_tools.mcp_client import load_mcp_tools
from rag_security.provider_policy import get_local_ollama_url, get_local_qdrant_url

load_dotenv()


def _get_retriever_tool():
    print("retriever tool called")
    """Internal function to build the Qdrant retriever tool."""
    embeddings = OllamaEmbeddings(
        model="nomic-embed-text",
        base_url=get_local_ollama_url()
    )

    client = QdrantClient(url=get_local_qdrant_url())
    vector_db = QdrantVectorStore(
        client=client,
        collection_name=os.getenv("COLLECTION_NAME", "knowledge_base"),
        embedding=embeddings
    )

    # 3. Base retriever fetches a broad set of 15 chunks
    retriever = vector_db.as_retriever(search_kwargs={"k": 15})

    # 4. Initialize FlashRank compressor to select the best 4
    compressor = FlashrankRerank(
        model="ms-marco-MiniLM-L-12-v2",
        top_n=4
    )

    # 5. Wrap them in a ContextualCompressionRetriever
    compression_retriever = ContextualCompressionRetriever(
        base_compressor=compressor,
        base_retriever=retriever
    )

    # 5. Wrap them in a ContextualCompressionRetriever
    compression_retriever = ContextualCompressionRetriever(
        base_compressor=compressor,
        base_retriever=retriever
    )

    return create_retriever_tool(
        compression_retriever,
        name="document_retriever",
        description=(
            "Searches uploaded documents for information relevant to the user's "
            "question. Use this tool to ground answers in the knowledge base; "
            "if the documents do not contain the answer, say you don't know."
        )
    )

# --- Master Tool List ---
async def get_all_tools():
    """Returns a list of all active tools to pass to the LangGraph agent."""

    return [
        _get_retriever_tool(),
        *(await load_mcp_tools()),
    ]