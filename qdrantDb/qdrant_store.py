
import os
import uuid
from dotenv import load_dotenv
from langchain_ollama import OllamaEmbeddings
from langchain_core.documents import Document
from langchain_qdrant import (
    QdrantVectorStore,
    FastEmbedSparse,
    RetrievalMode,
)
from qdrant_client import QdrantClient, models
from rag_security.provider_policy import (
    get_local_ollama_url,
    get_local_qdrant_url,
)
from langchain_community.cross_encoders import HuggingFaceCrossEncoder
from langchain_classic.retrievers.document_compressors import CrossEncoderReranker

load_dotenv()


def add_to_qdrant(chunks,document_id=None,gcs_object_name=None,tenant_id=None, user_id=None):

    # Validate required inputs
    if not tenant_id:
        raise ValueError("tenant_id is required")

    if not document_id:
        raise ValueError("document_id is required")

    if not gcs_object_name:
        raise ValueError("gcs_object_name is required")

    if not user_id:
        raise ValueError("user_id is required")

    if not chunks:
        raise ValueError("No chunks provided for indexing.")

    # Initialize dense embedding model
    embeddings = OllamaEmbeddings(
        model="bge-m3",
        base_url=get_local_ollama_url(),
    )

    # Initialize sparse embedding model
    sparse_embeddings = FastEmbedSparse(
        model_name="Qdrant/bm25"
    )

    # Initialize Qdrant collection name
    collection_name = os.getenv(
        "COLLECTION_NAME",
        "knowledge_base",
    )

    # Initialize Qdrant client
    client = QdrantClient(
        url=get_local_qdrant_url(),
        check_compatibility=True,
    )

    # Create collection if it does not exist
    collections = client.get_collections().collections

    if not any(collection.name == collection_name  for collection in collections):

        client.create_collection(
            collection_name=collection_name,
            vectors_config={
                "dense": models.VectorParams(
                    size=1024,
                    distance=models.Distance.COSINE,
                )
            },
            sparse_vectors_config={
                "sparse": models.SparseVectorParams(
                    modifier=models.Modifier.IDF
                )
            },
        )

    # Create payload indexes
    for field in [
        "metadata.tenant_id",
        "metadata.document_id",
        "metadata.user_id",
    ]:
        client.create_payload_index(
            collection_name=collection_name,
            field_name=field,
            field_schema=models.PayloadSchemaType.KEYWORD,
        )

    # Initialize hybrid vector store
    vector_db = QdrantVectorStore(
        client=client,
        collection_name=collection_name,
        embedding=embeddings,
        sparse_embedding=sparse_embeddings,
        retrieval_mode=RetrievalMode.HYBRID,
        vector_name="dense",
        sparse_vector_name="sparse",
    )

    # Prepare documents and deterministic IDs
    documents = []
    point_ids = []

    for index, chunk in enumerate(chunks):

        metadata = dict(chunk.metadata)

        metadata.update({
            "document_id": document_id,
            "gcs_object_name": gcs_object_name,
            "tenant_id": tenant_id,
            "user_id": user_id,
        })

        documents.append(
            Document(
                page_content=chunk.page_content,
                metadata=metadata,
            )
        )

        #point ids
        point_id = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"{tenant_id}:{user_id}:{document_id}:{index}",
            )
        )

        point_ids.append(point_id)

    # Generate and store dense + sparse vectors
    vector_db.add_documents(
        documents=documents,
        ids=point_ids,
    )

    return len(documents)


def delete_document_from_qdrant(
    document_id: str,
    tenant_id: str,
    user_id: str | None = None,
) -> None:

    if not document_id:
        raise ValueError("document_id is required")

    if not tenant_id:
        raise ValueError("tenant_id is required")

    collection_name = os.getenv(
        "HYBRID_COLLECTION_NAME",
        "knowledge_base_hybrid",
    )

    client = QdrantClient(
        url=get_local_qdrant_url(),
        check_compatibility=False,
    )

    # Build tenant-aware deletion filter
    conditions = [
        models.FieldCondition(
            key="metadata.document_id",
            match=models.MatchValue(value=document_id),
        ),
        models.FieldCondition(
            key="metadata.tenant_id",
            match=models.MatchValue(value=tenant_id),
        ),
    ]

    # Optional user-level deletion filter
    if user_id is not None:
        conditions.append(
            models.FieldCondition(
                key="metadata.user_id",
                match=models.MatchValue(value=user_id),
            )
        )

    client.delete(
        collection_name=collection_name,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=conditions,
            )
        ),
        wait=True,
    )
