
import logging
import shutil
import os

from fastapi import (
    BackgroundTasks,
    File,
    UploadFile,
    HTTPException,
    APIRouter,
    Request,
    Depends,
)
from starlette.concurrency import run_in_threadpool

from agent.agent import get_rag_agent
from rag.load_document import DocumentExtractionError
from rag.source_citations import (
    extract_sources,
    validate_citations,
    verify_claims_supported,
)
from rag.upload_paths import UploadFilenameError, safe_upload_path
from rag.conversation_store import (
    get_conversation,
    list_conversations,
    register_conversation,
)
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
from rag_security.pii_vault import (
    PIITokenVault,
    PIIVaultError,
    has_pii_access,
)
from langsmith import traceable


load_dotenv()

logger = logging.getLogger(__name__)

UPLOAD_DIR = os.getenv("UPLOAD_DIR", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


router = APIRouter(
    prefix="/RAG",
    tags=["RAG"],
)

limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["50/hour"],
)


# ==========================================================
# UPLOAD DOCUMENT
# ==========================================================

@router.post("/upload")
@limiter.limit("15/minute")
@traceable(name="document_upload")
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    token_payload: dict = Depends(verify_keycloak_token),
):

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

    try:
        file_path = safe_upload_path(
            UPLOAD_DIR,
            file.filename,
        )

    except UploadFilenameError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )

    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

    except Exception:
        logger.exception("Could not save uploaded file")

        raise HTTPException(
            status_code=500,
            detail="Could not save file.",
        )

    try:
        await file.seek(0)

        response = await upload_validation(
            file,
            user_id,
            tenant_id,
        )

        return response

    except DocumentExtractionError as e:

        if os.path.exists(file_path):
            os.remove(file_path)

        raise HTTPException(
            status_code=422,
            detail=str(e),
        )

    except HTTPException:

        if os.path.exists(file_path):
            os.remove(file_path)

        raise

    except Exception:

        if os.path.exists(file_path):
            os.remove(file_path)

        logger.exception("Document upload failed")

        raise HTTPException(
            status_code=500,
            detail="Document upload failed.",
        )


# ==========================================================
# LIST DOCUMENTS
# ==========================================================

@router.get(
    "/documents",
    response_model=list[DocumentSummary],
)
@limiter.limit("30/minute")
def list_documents(
    request: Request,
    token_payload: dict = Depends(verify_keycloak_token),
):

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


# ==========================================================
# DELETE DOCUMENT
# ==========================================================

@router.delete(
    "/documents/{document_id}",
    status_code=204,
)
@limiter.limit("30/minute")
def delete_document(
    document_id: str,
    request: Request,
    token_payload: dict = Depends(verify_keycloak_token),
):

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
            raise HTTPException(
                status_code=404,
                detail="Document not found.",
            )

        try:
            if record.gcs_object_name:
                delete_from_gcs(record.gcs_object_name)

            delete_document_from_qdrant(
                document_id=document_id,
                tenant_id=tenant_id,
                user_id=user_id,
            )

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


# ==========================================================
# LIST CONVERSATIONS
# ==========================================================

@router.get(
    "/conversations",
    response_model=list[ConversationSummary],
)
@limiter.limit("30/minute")
def get_conversations(
    request: Request,
    token_payload: dict = Depends(verify_keycloak_token),
):

    user_id = token_payload.get("sub")

    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(
            status_code=401,
            detail="Authenticated user ID is missing.",
        )

    return list_conversations(user_id)


# ==========================================================
# GET CONVERSATION HISTORY
# ==========================================================

@router.get(
    "/conversations/{thread_id}",
    response_model=ConversationDetail,
)
@limiter.limit("30/minute")
def get_conversation_history(
    thread_id: str,
    request: Request,
    token_payload: dict = Depends(verify_keycloak_token),
):

    user_id = token_payload.get("sub")

    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(
            status_code=401,
            detail="Authenticated user ID is missing.",
        )

    return get_conversation(
        thread_id,
        user_id,
    )


# ==========================================================
# RAG CHAT
# ==========================================================

@router.post("/chat")
@limiter.limit("5/minute")
@traceable(name="document_chat")
async def chat(
    request: Request,
    background_tasks: BackgroundTasks,
    chat_request: ChatRequest,
    token_payload: dict = Depends(verify_keycloak_token),
):

    try:

        # STEP 1: GET AUTHENTICATED USER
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

        # STEP 2: INPUT GUARDRAILS
        # ==========================================

        validated_query = validate_user_query(
            chat_request.query
        )

        vault = PIITokenVault(
            user_id=user_id,
            tenant_id=tenant_id,
            thread_id=chat_request.thread_id,
        )

        masked_query = await vault.mask_text(
            validated_query
        )

        await run_in_threadpool(
            register_conversation,
            chat_request.thread_id,
            user_id,
            masked_query,
        )

        # STEP 3: INITIALIZE RAG AGENT
        # ==========================================

        agent, llm = await get_rag_agent(
            vault,
            user_id=user_id,
            tenant_id=tenant_id,
        )

        inputs = {
            "messages": [
                ("user", masked_query)
            ]
        }

        config = {
            "configurable": {
                "thread_id": chat_request.thread_id,
                "tenant_id": tenant_id,
                "user_id": user_id,
            }
        }

        # STEP 4: EXECUTE RAG AGENT
        # ==========================================

        result = await agent.ainvoke(
            inputs,
            config=config,
        )
        messages = result["messages"]

        # STEP 5: CHECK RETRIEVAL ABSTENTION
        # ==========================================

        retrieval_messages = [
            message
            for message in messages
            if isinstance(message, ToolMessage)
            and message.name == "document_retriever"
        ]

        retrieval_abstained = False
        if retrieval_messages:

            retrieval_content = retrieval_messages[-1].content

            if isinstance(retrieval_content, str):
                retrieval_abstained = (
                    "RETRIEVAL_STATUS: ABSTAIN"
                    in retrieval_content
                )

        # STEP 6: HANDLE FINAL ANSWER
        # ==========================================

        if retrieval_abstained:

            logger.info(
                "Deterministic retrieval abstention: answer blocked"
            )

            final_answer = (
                "I couldn't find sufficient information "
                "in the uploaded documents."
            )
            retrieved_docs = []

        else:

            if not messages:
                raise ValueError(
                    "The agent returned no messages."
                )

            final_answer = await vault.mask_text(
                messages[-1].content
            )

            # Use the latest retrieval artifact.
            # This preserves the source numbering used by the
            # latest retrieval result.
            if retrieval_messages:

                latest_retrieval = retrieval_messages[-1]

                retrieved_docs = (
                    latest_retrieval.artifact or []
                )

            else:
                retrieved_docs = []

        # STEP 7: SOURCE AND CLAIM VALIDATION
        # ==========================================

        if retrieval_abstained:
            sources = []
        else:

            # Extract source metadata.
            sources = extract_sources(
                retrieved_docs
            )

            # Validate citation IDs in the answer.
            citations_valid = validate_citations(
                final_answer,
                sources,
            )

            if not citations_valid:

                logger.warning(
                    "Invalid citations detected"
                )
                final_answer = (
                    "I couldn't generate a response with valid "
                    "document citations. Please try asking "
                    "your question again."
                )

                sources = []

            else:

                # Verify individual claims against their
                # corresponding retrieved document chunks.
                claims_supported = await run_in_threadpool(
                    verify_claims_supported,
                    llm,
                    final_answer,
                    sources,
                    retrieved_docs,
                )

                if not claims_supported:

                    logger.warning(
                        "Claim-to-source verification failed"
                    )

                    final_answer = (
                        "I couldn't verify the generated answer "
                        "against the retrieved documents."
                    )

                    sources = []

        # STEP 8: OUTPUT GUARDRAILS
        # ==========================================

        final_answer = validate_llm_output(
            final_answer
        )

        # STEP 9: EXTRACT MASKED RETRIEVAL CONTEXT
        # ==========================================

        retrieval_context = []

        for message in retrieval_messages:

            content = message.content

            if isinstance(content, str):
                masked_context = await vault.mask_text(content)
            else:
                masked_context = await vault.mask_text(
                    str(content)
                )

            retrieval_context.append(masked_context)

        # STEP 10: BACKGROUND RETRIEVAL EVALUATION
        # ==========================================

        background_tasks.add_task(
            evaluate_retrieval_async,
            chat_request.thread_id,
            masked_query,
            final_answer,
            retrieval_context,
        )

        # STEP 11: BACKGROUND GENERATION EVALUATION
        # ==========================================

        background_tasks.add_task(
            evaluate_generation_async,
            chat_request.thread_id,
            masked_query,
            final_answer,
            retrieval_context,
        )

        # STEP 12: RESTORE PII IF AUTHORIZED
        # ==========================================

        if has_pii_access(token_payload):

            final_answer = await vault.restore_text(
                final_answer
            )

        # STEP 13: RETURN RESPONSE
        # ==========================================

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
            e,
        )

        raise HTTPException(
            status_code=400,
            detail=str(e),
        )

    except PIIVaultError:

        logger.exception(
            "PII token vault is unavailable; "
            "refusing to send unmasked text."
        )

        raise HTTPException(
            status_code=503,
            detail=(
                "Sensitive text could not be protected. "
                "Please retry later."
            ),
        )

    except Exception:

        logger.exception(
            "RAG chat endpoint failed"
        )

        raise HTTPException(
            status_code=500,
            detail="Internal server error",
        )


# ==========================================================
# DOWNLOAD DOCUMENT
# ==========================================================

@router.get(
    "/documents/{document_id}/download"
)
@limiter.limit("10/minute")
def download_document(
    request: Request,
    document_id: str,
    token_payload: dict = Depends(verify_keycloak_token),
):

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
                detail="Document not found.",
            )

        if not record.gcs_object_name:

            raise HTTPException(
                status_code=404,
                detail=(
                    "Document is not available "
                    "in cloud storage."
                ),
            )

        signed_url = generate_signed_url(
            record.gcs_object_name
        )

        return {
            "download_url": signed_url,
            "filename": record.filename,
        }

    finally:
        db.close()
