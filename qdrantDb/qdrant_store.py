import os
from dotenv import load_dotenv
from langchain_community.vectorstores import Chroma
# from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_qdrant import QdrantVectorStore
from langchain_ollama import OllamaEmbeddings
from rag_security.provider_policy import get_local_ollama_url, get_local_qdrant_url

load_dotenv()

def add_to_qdrant(chunks):

    # if "GOOGLE_GENAI_API_KEY" in os.environ:
    #     raise ValueError("GOOGLE_API_KEY is missing from environment variables.")

    # Ensure it is exactly "models/embedding-001"
    #embeddings = GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001")

    embeddings = (OllamaEmbeddings
    (
        model="nomic-embed-text",
        base_url=get_local_ollama_url()
    ))

    # Connect to Qdrant and insert the chunks
    # force_recreate=False ensures new uploads are added to the existing collection.
    # Recreating it deletes every document indexed by earlier uploads.
    vector_db = QdrantVectorStore.from_documents(
        chunks,
        embeddings,
        url=get_local_qdrant_url(),
        collection_name = os.getenv("COLLECTION_NAME"),
        force_recreate=False,
    )
    #
    # vector_db = Chroma.from_documents(
    #     documents=chunks,
    #     embedding=embeddings,
    #     collection_name=os.getenv("COLLECTION_NAME"),
    #     persist_directory="./chroma_db"  # This creates a local folder to save the vectors
    # )
    return vector_db
