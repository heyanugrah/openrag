from fastapi import BackgroundTasks, File, UploadFile, HTTPException, APIRouter, Request,Depends
from starlette.concurrency import run_in_threadpool
from agent.agent import get_rag_agent
from RAG.load_document import DocumentExtractionError, load_files
from qdrantDb.qdrant_store import add_to_qdrant
from RAG.chunker import chunk_documents
from RAG.upload_paths import UploadFilenameError, safe_upload_path
from RAG.conversation_store import (
    get_conversation,
    list_conversations,
    register_conversation,
)
from RAG.models import ChatRequest, ConversationDetail, ConversationSummary
from dotenv import load_dotenv
from slowapi import Limiter
from slowapi.util import get_remote_address
import shutil
import os
from RAGEvaluation.retrieval_eval import evaluate_retrieval_async
from langchain_core.messages import ToolMessage
from RAGEvaluation.generation_eval import evaluate_generation_async
from keycloak.auth import verify_keycloak_token
from rag_security.input_guardrails import validate_user_query
from rag_security.output_guardrails import validate_llm_output
from rag_security.pii_vault import PIITokenVault, PIIVaultError, has_pii_access
import logging
from langsmith import traceable

logger = logging.getLogger(__name__)
load_dotenv()

UPLOAD_DIR = os.getenv("UPLOAD_DIR")
os.makedirs(UPLOAD_DIR, exist_ok=True)

router = APIRouter(
    prefix="/RAG",
    tags=["RAG"],
)

# Initialize limiter using client IP address as the key
limiter = Limiter(key_func=get_remote_address)

@router.post("/upload")
@limiter.limit("15/minute")  # Limit each IP to 5 requests per minute
@traceable(name="document_upload")
async def upload_file(request: Request, file : UploadFile = File(...)):

    # 2. Create the physical file path. The multipart filename is supplied by
    # the client, so it is reduced to a name inside UPLOAD_DIR before use.
    try:
        file_path = safe_upload_path(UPLOAD_DIR, file.filename)
    except UploadFilenameError as e:
        raise HTTPException(status_code=400, detail=str(e))

    try :
        with open(file_path, 'wb') as buffer:
            shutil.copyfileobj(file.file, buffer)

    except Exception as e:
        raise HTTPException(status_code=500, detail='could not save file')

    finally:
        file.file.close()

    # 4. Pass the string path to your loader (e.g., "./temp_docs/handbook.pdf")
    try:
        # 1. Load the document
        docs = load_files(file_path)

        # 2. Split into chunks
        chunks = chunk_documents(docs)

        # 3. Store in Qdrant
        add_to_qdrant(chunks)

        return {
            "message":f"Successfully uploaded {file.filename} to {file_path}",
            "pages_loaded":len(docs),
            "chunks_stored":len(chunks),
        }
    except DocumentExtractionError as e:
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:

        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=str(e))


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
        # ==========================================
        # STEP 1: GET AUTHENTICATED USER
        # ==========================================

        username = token_payload.get("preferred_username")
        user_id = token_payload.get("sub")
        if not isinstance(user_id, str) or not user_id:
            raise HTTPException(
                status_code=401,
                detail="Authenticated user ID is missing.",
            )

        # ==========================================
        # STEP 2: INPUT GUARDRAILS
        # ==========================================

        # Validate the incoming query before sending
        # it to the LangGraph agent.
        validated_query = validate_user_query(
            chat_request.query
        )
        vault = PIITokenVault(user_id, chat_request.thread_id)
        masked_query = await vault.mask_text(validated_query)

        await run_in_threadpool(
            register_conversation,
            chat_request.thread_id,
            user_id,
            masked_query,
        )

        # ==========================================
        # STEP 3: INITIALIZE RAG AGENT
        # ==========================================

        agent = await get_rag_agent(vault)

        inputs = {
            "messages": [("user", masked_query)]
        }

        config = {
            "configurable": {
                "thread_id": chat_request.thread_id
            }
        }

        # ==========================================
        # STEP 4: EXECUTE RAG AGENT
        # ==========================================

        result = await agent.ainvoke(
            inputs,
            config=config
        )

        messages = result["messages"]

        # Extract the generated answer.
        final_answer = await vault.mask_text(messages[-1].content)

        # ==========================================
        # STEP 5: OUTPUT GUARDRAILS
        # ==========================================

        # Validate the LLM-generated response.
        # This checks empty responses, PII,
        # sensitive information and unsupported claims.
        final_answer = validate_llm_output(
            final_answer
        )

        # ==========================================
        # STEP 6: EXTRACT RETRIEVAL CONTEXT
        # ==========================================

        retrieval_context = [
            str(m.content)
            for m in messages
            if isinstance(m, ToolMessage)
        ]

        # ==========================================
        # STEP 7: BACKGROUND RETRIEVAL EVALUATION
        # ==========================================

        background_tasks.add_task(
            evaluate_retrieval_async,
            chat_request.thread_id,
            masked_query,
            final_answer,
            retrieval_context
        )

        # ==========================================
        # STEP 8: BACKGROUND GENERATION EVALUATION
        # ==========================================

        background_tasks.add_task(
            evaluate_generation_async,
            chat_request.thread_id,
            masked_query,
            final_answer,
            retrieval_context
        )

        # ==========================================
        # STEP 9: RETURN VALIDATED RESPONSE
        # ==========================================
        if has_pii_access(token_payload):
            final_answer = await vault.restore_text(final_answer)

        return {
            "message": final_answer,
            "authenticated_user": username
        }

    except HTTPException:
        raise

    # Input validation failures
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

    # Unexpected application or agent errors
    except Exception:

        logger.exception("RAG chat endpoint failed")

        raise HTTPException(
            status_code=500,
            detail="Internal server error"
        )
