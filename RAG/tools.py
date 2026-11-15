from dotenv import load_dotenv
from langchain_classic.retrievers import ContextualCompressionRetriever
from langchain_ollama import OllamaEmbeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient
from langchain_core.tools import create_retriever_tool, tool
import os
from langchain_community.document_compressors import FlashrankRerank
from MCP.mcp_client import load_mcp_tools

load_dotenv()


def _get_retriever_tool():
    print("retriever tool called")
    """Internal function to build the Qdrant retriever tool."""
    embeddings = OllamaEmbeddings(
        model="nomic-embed-text",
        base_url="http://localhost:11434"
    )

    client = QdrantClient(url=os.getenv("QDRANT_URL"))
    vector_db = QdrantVectorStore(
        client=client,
        collection_name="banking_knowledge_base",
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
        name="banking_policy_retriever",
        description="Searches and returns information regarding banking policies, account rules, and FAQs. Always use this tool when the user asks about bank documentation or rules."
    )

@tool
def calculate_emi(principal: float, annual_interest_rate: float, years: int) -> float:
    """Calculates the Equated Monthly Installment (EMI) for a home or auto loan."""
    print("emi tool called")
    r = annual_interest_rate / (12 * 100)
    n = years * 12
    emi = (principal * r * (1 + r) ** n) / ((1 + r) ** n - 1)
    return round(emi, 2)


# --- Master Tool List ---
async def get_all_tools():
    """Returns a list of all active tools to pass to the LangGraph agent."""

    return [
        _get_retriever_tool(),
        calculate_emi,
        *(await load_mcp_tools()),
    ]