import os
import uuid
from dotenv import load_dotenv
from langchain_ollama import OllamaEmbeddings
from qdrant_client import QdrantClient, models
from rag_security.provider_policy import get_local_ollama_url, get_local_qdrant_url

load_dotenv()

def add_to_qdrant(chunks, document_id=None, gcs_object_name=None):
    embeddings = OllamaEmbeddings(
        model="nomic-embed-text",
        base_url=get_local_ollama_url(),
    )

    collection_name = os.getenv("COLLECTION_NAME", "knowledge_base")
    client = QdrantClient(
        url=get_local_qdrant_url(),
        check_compatibility=False,
    )

    collections = client.get_collections().collections
    if not any(collection.name == collection_name for collection in collections):
        client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=768,
                distance=models.Distance.COSINE,
            ),
        )

    vectors = embeddings.embed_documents(
        [chunk.page_content for chunk in chunks]
    )
    if not vectors or any(len(vector) != 768 for vector in vectors):
        raise RuntimeError("Embedding model returned vectors with an invalid dimension.")

    points = []
    for index, (chunk, vector) in enumerate(zip(chunks, vectors)):
        metadata = dict(chunk.metadata)
        if document_id:
            metadata["document_id"] = document_id
        if gcs_object_name:
            metadata["gcs_object_name"] = gcs_object_name

        point_id = str(uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"{document_id or 'document'}:{index}",
        ))
        points.append(models.PointStruct(
            id=point_id,
            vector=vector,
            payload={
                "page_content": chunk.page_content,
                "metadata": metadata,
            },
        ))

    client.upsert(
        collection_name=collection_name,
        points=points,
    )
    return len(points)


def delete_document_from_qdrant(document_id: str) -> None:
    collection_name = os.getenv("COLLECTION_NAME", "knowledge_base")
    client = QdrantClient(
        url=get_local_qdrant_url(),
        check_compatibility=False,
    )
    client.delete(
        collection_name=collection_name,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="metadata.document_id",
                        match=models.MatchValue(value=document_id),
                    )
                ]
            )
        ),
    )
