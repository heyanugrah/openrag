import os
import uuid
from dotenv import load_dotenv
from langchain_ollama import OllamaEmbeddings
from qdrant_client import QdrantClient, models
from rag_security.provider_policy import get_local_ollama_url, get_local_qdrant_url

load_dotenv()

def add_to_qdrant(chunks,document_id=None,gcs_object_name=None,tenant_id=None,user_id=None):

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

    # Initialize embedding model
    embeddings = OllamaEmbeddings(
        # model="nomic-embed-text",
        model="bge-m3",
        base_url=get_local_ollama_url(),
    )

    # Initialize Qdrant
    collection_name = os.getenv(
        "COLLECTION_NAME",
        "knowledge_base",
    )

    client = QdrantClient(
        url=get_local_qdrant_url(),
        check_compatibility=True,
    )

    # Create collection if it does not exist
    collections = client.get_collections().collections

    if not any(
        collection.name == collection_name
        for collection in collections
    ):
        client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=1024,
                distance=models.Distance.COSINE,
            ),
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

    # Generate embeddings
    vectors = embeddings.embed_documents(
        [chunk.page_content for chunk in chunks]
    )

    if len(chunks) != len(vectors):
        raise RuntimeError(
            "Chunks and embeddings count mismatch."
        )

    if not vectors or any(len(vector) != 1024 for vector in vectors):
        raise RuntimeError(
            "Embedding model returned vectors with an invalid dimension."
        )

    # Prepare Qdrant points
    points = []

    for index, (chunk, vector) in enumerate(
        zip(chunks, vectors)
    ):
        metadata = dict(chunk.metadata)

        metadata.update({
            "document_id": document_id,
            "gcs_object_name": gcs_object_name,
            "tenant_id": tenant_id,
            "user_id": user_id,
        })

        # Generate deterministic point ID
        point_id = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"{tenant_id}:{user_id}:{document_id}:{index}",
            )
        )

        points.append(
            models.PointStruct(
                id=point_id,
                vector=vector,
                payload={
                    "page_content": chunk.page_content,
                    "metadata": metadata,
                },
            )
        )

    # Store points in Qdrant
    client.upsert(
        collection_name=collection_name,
        points=points,
        wait=True,
    )

    return len(points)


def delete_document_from_qdrant(document_id: str,tenant_id=str,user_id=str) -> None:

    if not document_id:
        raise ValueError("document_id is required")
    if not tenant_id:
        raise ValueError("tenant_id is required")

    collection_name = os.getenv(
        "COLLECTION_NAME",
        "knowledge_base",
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
