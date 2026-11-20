from fastapi import BackgroundTasks, File, UploadFile, HTTPException, APIRouter, Request,Depends
from agent.agent import get_banking_agent
from RAG.load_document import load_files
from qdrantDb.qdrant_store import add_to_qdrant
from RAG.chunker import chunk_documents
from RAG.models import ChatRequest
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

    # 2. Create the physical file path
    file_path = os.path.join(UPLOAD_DIR, file.filename)

    try :
        with open(file_path, 'wb') as buffer:
            shutil.copyfileobj(file.file, buffer)

    except Exception as e:
        raise HTTPException(status_code=500, detail='could not save file')

    finally:
        file.file.close()

    # 4. Pass the string path to your loader (e.g., "./temp_docs/policy.pdf")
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
    except Exception as e:

        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=str(e))



@router.post("/chat")
@limiter.limit("5/minute")
@traceable(name="banking_chat")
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

        # ==========================================
        # STEP 2: INPUT GUARDRAILS
        # ==========================================

        # Validate the incoming query before sending
        # it to the LangGraph agent.
        validated_query = validate_user_query(
            chat_request.query
        )

        # ==========================================
        # STEP 3: INITIALIZE BANKING AGENT
        # ==========================================

        agent = await get_banking_agent()

        inputs = {
            "messages": [("user", validated_query)]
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
        final_answer = messages[-1].content

        # ==========================================
        # STEP 5: OUTPUT GUARDRAILS
        # ==========================================

        # Validate the LLM-generated response.
        # This checks empty responses, PII,
        # sensitive banking data and unsafe claims.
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
            validated_query,
            final_answer,
            retrieval_context
        )

        # ==========================================
        # STEP 8: BACKGROUND GENERATION EVALUATION
        # ==========================================

        background_tasks.add_task(
            evaluate_generation_async,
            chat_request.thread_id,
            validated_query,
            final_answer,
            retrieval_context
        )

        # ==========================================
        # STEP 9: RETURN VALIDATED RESPONSE
        # ==========================================

        return {
            "message": final_answer,
            "authenticated_user": username
        }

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

    # Unexpected application or agent errors
    except Exception:

        logger.exception("BankingRAG chat endpoint failed")

        raise HTTPException(
            status_code=500,
            detail="Internal server error"
        )
