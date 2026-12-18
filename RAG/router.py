import logging
import shutil
import os
from fastapi import BackgroundTasks, File, UploadFile, HTTPException, APIRouter, Request,Depends
from starlette.concurrency import run_in_threadpool
from agent.agent import get_rag_agent
from rag.load_document import DocumentExtractionError
from rag.source_citations import extract_sources, validate_citations, verify_claims_supported
# from qdrantDb.qdrant_store import add_to_qdrant
# from rag.chunker import chunk_documents
from rag.upload_paths import UploadFilenameError, safe_upload_path
from rag.conversation_store import (get_conversation,list_conversations,register_conversation,)
from rag.model.models import (
    ChatRequest,
    ConversationDetail,
    ConversationSummary,
    DocumentSummary,
)
from database import SessionLocal
from rag.model.document_model import DocumentModel
from gcp.gcs_storage import delete_from_gcs, generate_signed_url
from qdrantDb.qdrant_store import delete_document_from_qdrant
from dotenv import load_dotenv
from slowapi import Limiter
from slowapi.util import get_remote_address
from rag.validations import upload_validation
from rag_evaluation.retrieval_eval import evaluate_retrieval_async
from langchain_core.messages import ToolMessage
from rag_evaluation.generation_eval import evaluate_generation_async
from keycloak.auth import verify_keycloak_token
from rag_security.input_guardrails import validate_user_query
from rag_security.output_guardrails import validate_llm_output
from rag_security.pii_vault import PIITokenVault, PIIVaultError, has_pii_access
from langsmith import traceable

load_dotenv()

logger = logging.getLogger(__name__)
UPLOAD_DIR = os.getenv("UPLOAD_DIR")
os.makedirs(UPLOAD_DIR, exist_ok=True)

router = APIRouter(
    prefix="/RAG",
    tags=["RAG"],
)

limiter = Limiter(key_func=get_remote_address,default_limits=["50/hour"])

@router.post("/upload")
@limiter.limit("15/minute")  # Limit each IP to 5 requests per minute
@traceable(name="document_upload")
async def upload_file(request: Request,file: UploadFile = File(...),token_payload: dict = Depends(verify_keycloak_token)):

    user_id = token_payload.get("sub")
    tenant_id = token_payload.get("tenant_id")

    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=401, detail="Authenticated user ID is missing.")

    if not isinstance(tenant_id, str) or not tenant_id:
        raise HTTPException(status_code=401, detail="Authenticated tenant ID is missing.")

    try:
        file_path = safe_upload_path(UPLOAD_DIR, file.filename)

    except UploadFilenameError as e:
        raise HTTPException(status_code=400, detail=str(e))

    try :
        with open(file_path, 'wb') as buffer:
            shutil.copyfileobj(file.file, buffer)

    except Exception as e:
        raise HTTPException(status_code=500, detail='could not save file')

    try:
        await file.seek(0)
        response = await upload_validation(file, user_id,tenant_id)

        # docs = load_files(file_path)
        # chunks = chunk_documents(docs)
        # add_to_qdrant(
        #     chunks,
        #     document_id=response["document_id"],
        #     gcs_object_name=response["gcs_object_name"],
        # )

        # response.update({
        #     "pages_loaded": len(docs),
        #     "chunks_stored": len(chunks),
        # })
        return response

    except DocumentExtractionError as e:
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=422, detail=str(e))
    except HTTPException:
        if os.path.exists(file_path):
            os.remove(file_path)
        raise
    except Exception as e:

        if os.path.exists(file_path):
            os.remove(file_path)
        logger.exception("Document upload failed")
        raise HTTPException(status_code=500, detail="Document upload failed.")


@router.get("/documents", response_model=list[DocumentSummary])
@limiter.limit("30/minute")
def list_documents(
    request: Request,
    token_payload: dict = Depends(verify_keycloak_token),
):
    user_id = token_payload.get("sub")
    tenant_id = token_payload.get("tenant_id")

    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=401, detail="Authenticated user ID is missing.")

    if not isinstance(tenant_id, str) or not user_id:
        raise HTTPException(status_code=401, detail="Authenticated tenant ID is missing.")

    db = SessionLocal()
    try:
        records = (
            db.query(DocumentModel)
            .filter(DocumentModel.owner_user_id == user_id)
            .filter(DocumentModel.tenant_id == tenant_id)
            .order_by(DocumentModel.uploaded_at.desc())
            .all()
        )
        return [
            DocumentSummary(
                document_id=record.document_id,
                filename=record.filename,
                status=record.status,
                file_size=record.file_size,
                total_pages=record.total_pages,
                gcs_object_name=record.gcs_object_name,
                uploaded_at=record.uploaded_at,
            )
            for record in records
        ]
    finally:
        db.close()


@router.delete("/documents/{document_id}", status_code=204)
@limiter.limit("30/minute")
def delete_document(document_id: str,request: Request,token_payload: dict = Depends(verify_keycloak_token)):

    user_id = token_payload.get("sub")
    tenant_id = token_payload.get("tenant_id")

    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=401, detail="Authenticated user ID is missing.")

    if not isinstance(tenant_id, str) or not user_id:
        raise HTTPException(status_code=401, detail="Authenticated tenant ID is missing.")

    db = SessionLocal()
    try:
        record = (
            db.query(DocumentModel)
            .filter(
                DocumentModel.document_id == document_id,
                DocumentModel.owner_user_id == user_id,
                DocumentModel.tenant_id == tenant_id,
            )
            .first()
        )
        if record is None:
            raise HTTPException(status_code=404, detail="Document not found.")

        try:
            if record.gcs_object_name:
                delete_from_gcs(record.gcs_object_name)

            delete_document_from_qdrant(document_id = document_id, tenant_id=tenant_id,user_id=user_id)
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail="Document could not be removed from storage.",
            ) from exc

        db.delete(record)
        db.commit()
        return None
    finally:
        db.close()


@router.get("/conversations", response_model=list[ConversationSummary])
@limiter.limit("30/minute")
def get_conversations(
    request: Request,
    token_payload: dict = Depends(verify_keycloak_token),
):

    user_id = token_payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=401, detail="Authenticated user ID is missing.")
    return list_conversations(user_id)


@router.get("/conversations/{thread_id}", response_model=ConversationDetail)
@limiter.limit("30/minute")
def get_conversation_history(
    thread_id: str,
    request: Request,
    token_payload: dict = Depends(verify_keycloak_token),
):

    user_id = token_payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=401, detail="Authenticated user ID is missing.")
    return get_conversation(thread_id, user_id)

@router.post("/chat")
@limiter.limit("5/minute")
@traceable(name="document_chat")
async def chat(
    request: Request,
    background_tasks: BackgroundTasks,
    chat_request: ChatRequest,
    token_payload: dict = Depends(verify_keycloak_token)
):
    try:
        # STEP : GET AUTHENTICATED USER
        # ==========================================
        username = token_payload.get("preferred_username")
        user_id = token_payload.get("sub")
        tenant_id = token_payload.get("tenant_id")

        if not isinstance(user_id, str) or not user_id:
            raise HTTPException(
                status_code=401,
                detail="Authenticated user ID is missing.",
            )

        if not isinstance(tenant_id, str) or not tenant_id:
            raise HTTPException(
                status_code=401,
                detail="Authenticated tenant ID is missing.",
            )

        # STEP : INPUT GUARDRAILS
        # ==========================================
        # Basic Validate the incoming query before sending
        # it to the LangGraph agent.
        validated_query = validate_user_query(
            chat_request.query
        )

        vault = PIITokenVault(user_id=user_id, tenant_id=tenant_id, thread_id=chat_request.thread_id)
        masked_query = await vault.mask_text(validated_query)

        await run_in_threadpool(
            register_conversation,
            chat_request.thread_id,
            user_id,
            masked_query,
        )

        # STEP : INITIALIZE RAG AGENT
        # ==========================================
        agent, llm = await get_rag_agent(vault,user_id=user_id, tenant_id=tenant_id)
        inputs = {
            "messages": [("user", masked_query)]
        }

        config = {
            "configurable": {
                "thread_id": chat_request.thread_id,
                "tenant_id": chat_request.tenant_id,
                "user_id": chat_request.user_id,
            }
        }

        # STEP : EXECUTE RAG AGENT
        # ==========================================
        result = await agent.ainvoke(
            inputs,
            config=config
        )
        messages = result["messages"]

        # STEP : CHECK RETRIEVAL ABSTENTION
        # ==========================================

        retrieval_messages = [
            message
            for message in messages
            if isinstance(message, ToolMessage)
               and message.name == "document_retriever"
        ]

        # Check the latest retrieval result.
        retrieval_abstained = False

        if retrieval_messages:
            retrieval_content = retrieval_messages[-1].content

            if isinstance(retrieval_content, str):
                retrieval_abstained = (
                        "RETRIEVAL_STATUS: ABSTAIN" in retrieval_content
                )

        # STEP : HANDLE FINAL ANSWER
        # ==========================================
        if retrieval_abstained:
            print("DETERMINISTIC ABSTENTION: Answer blocked")

            final_answer = (
                "I couldn't find sufficient information "
                "in the uploaded documents."
            )
            retrieved_docs = []
        else:
            final_answer = await vault.mask_text(messages[-1].content)
            # Extract original documents from retrieval artifacts.
            retrieved_docs = [
                doc
                for message in retrieval_messages
                for doc in (message.artifact or [])
            ]

        # STEP : SOURCE AND CLAIM VALIDATION
        # ==========================================

        if retrieval_abstained:
            # No sources are available because retrieval abstained.
            sources = []

        else:
            # Extract source citations.
            sources,documents = extract_sources(retrieved_docs)

            #Checking agent answer contain the citation  which is present in sources
            citations_valid = validate_citations(
                final_answer,
                sources
            )

            if not citations_valid:
                print("Invalid citations detected")

                final_answer = (
                    "I couldn't generate a response with valid document citations. "
                    "Please try asking your question again."
                )

                sources = []
            else:
                # Verify whether factual claims are supported
                # by their corresponding Qdrant chunks.
                claims_supported = await run_in_threadpool(
                    verify_claims_supported,
                    llm,
                    final_answer,
                    sources,
                    retrieved_docs
                )

                if not claims_supported:
                    print("Claim-to-source verification failed")

                    final_answer = (
                        "I couldn't verify the generated answer "
                        "against the retrieved documents."
                    )
                    sources = []

        # STEP 5: OUTPUT GUARDRAILS
        # ==========================================
        # Validate the LLM-generated response.
        # This checks empty responses, PII,
        # sensitive information and unsupported claims.

        final_answer = validate_llm_output(
            final_answer
        )

        # STEP 6: EXTRACT RETRIEVAL CONTEXT
        # ==========================================

        retrieval_context = [
            str(m.content)
            for m in messages
            if isinstance(m, ToolMessage)
        ]

        # STEP 7: BACKGROUND AL EVALUATION
        # ==========================================

        background_tasks.add_task(
            evaluate_retrieval_async,
            chat_request.thread_id,
            masked_query,
            final_answer,
            retrieval_context
        )

        # STEP 8: BACKGROUND GENERATION EVALUATION
        # ==========================================

        background_tasks.add_task(
            evaluate_generation_async,
            chat_request.thread_id,
            masked_query,
            final_answer,
            retrieval_context
        )

        # STEP 9: RETURN VALIDATED RESPONSE
        # ==========================================
        if has_pii_access(token_payload):
            final_answer = await vault.restore_text(final_answer)

        return {
            "message": final_answer,
            "authenticated_user": username,
            "sources": sources,
        }

    except HTTPException:
        raise
    except ValueError as e:

        logger.warning(
            "Input/output validation failed: %s",
            e
        )

        raise HTTPException(
            status_code=400,
            detail=str(e)
        )

    except PIIVaultError:
        logger.exception("PII token vault is unavailable; refusing to send unmasked text.")
        raise HTTPException(
            status_code=503,
            detail="Sensitive text could not be protected. Please retry later.",
        )
    except Exception:

        logger.exception("RAG chat endpoint failed")
        raise HTTPException(
            status_code=500,
            detail="Internal server error"
        )

@router.get("/documents/{document_id}/download")
@limiter.limit("10/minute")
def download_document(request: Request,document_id: str,token_payload: dict = Depends(verify_keycloak_token)):
    user_id = token_payload.get("sub")
    tenant_id = token_payload.get("tenant_id")

    db = SessionLocal()

    try:
        record = (
            db.query(DocumentModel)
            .filter(
                DocumentModel.document_id == document_id,
                DocumentModel.owner_user_id == user_id,
                DocumentModel.tenant_id == tenant_id,
            )
            .first()
        )

        if not record:
            raise HTTPException(
                status_code=404,
                detail="Document not found",
            )

        if not record.gcs_object_name:
            raise HTTPException(
                status_code=404,
                detail="Document is not available in cloud storage",
            )

        # Generate a short-lived GCS signed URL here.
        signed_url = generate_signed_url(
            record.gcs_object_name
        )

        return {
            "download_url": signed_url,
            "filename": record.filename,
        }

    finally:
        db.close()