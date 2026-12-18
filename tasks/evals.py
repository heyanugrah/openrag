import os
from gcp.gcs_storage import download_from_gcs
from qdrantDb.qdrant_store import add_to_qdrant
from rag.chunker import chunk_documents
from rag.load_document import  load_files
from rabbit.celery_app import celery_app
from database import SessionLocal
from rag.model.document_model import DocumentModel

def _update_document_status(document_id: str, status: str) -> None:
    db = SessionLocal()
    try:
        document = db.get(DocumentModel, document_id)
        if document is not None:
            document.status = status
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# #retry 1,2,4 seconds
# @celery_app.task(
#     name="tasks.evals.retrieval_eval_task",
#     bind=True,
#     autoretry_for=(Exception,),
#     retry_backoff=True,
#     retry_backoff_max=300, #300 seconds (5 mins)
#     max_retries=3,
#     retry_jitter=True, # recommended: add a small random time to your retry delay
# )
# def retrieval_eval_task(self, document_id, gcs_object_name,tenant_id,user_id):
#
#     print("CELERY TASK RECEIVED FOR RETRIEVE EVAL TASK!")
#     print("Document ID:", document_id)
#     print("GCS Object:", gcs_object_name)
#     file_path = None
#
#     try:
#         _update_document_status(document_id, "PROCESSING")
#         file_path = download_from_gcs(
#             gcs_object_name,
#             f"temp/{document_id}.pdf"
#         )
#         docs = load_files(file_path)
#         chunks = chunk_documents(docs)
#
#         add_to_qdrant(
#             chunks,
#             document_id=document_id,
#             gcs_object_name=gcs_object_name,
#             tenant_id=tenant_id,
#             user_id=user_id
#         )
#         _update_document_status(document_id, "INDEXED")
#         return "BRINE LAKES Celery is working!"
#
#     except Exception:
#         _update_document_status(document_id, "FAILED")
#         raise
#
#     finally:
#         if file_path and os.path.exists(file_path):
#             os.remove(file_path)
