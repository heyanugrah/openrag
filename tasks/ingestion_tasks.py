import os
from gcp.gcs_storage import download_from_gcs
from qdrantDb.qdrant_store import add_to_qdrant
from rag.chunker import chunk_documents
from rag.load_document import  load_files
from rabbit.celery_app import celery_app

@celery_app.task(name="tasks.ingestion_tasks.chunking_task")
def chunking_task(document_id, gcs_object_name):

    print("CELERY TASK RECEIVED!")
    print("Document ID:", document_id)
    print("GCS Object:", gcs_object_name)

    file_path = download_from_gcs(
        gcs_object_name,
        f"temp/{document_id}.pdf"
    )

    try:
        docs = load_files(file_path)
        chunks = chunk_documents(docs)

        add_to_qdrant(
            chunks,
            document_id=document_id,
            gcs_object_name=gcs_object_name,
        )
        return "BRINE LAKES Celery is working!"

    finally:
        if os.path.exists(file_path):
            os.remove(file_path)
