from fastapi import BackgroundTasks, File, UploadFile, HTTPException, APIRouter, Request
from RAG.agent import get_banking_agent
from RAG.load_document import load_files
from RAG.qdrant_store import add_to_qdrant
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
@limiter.limit("5/minute")  # Limit each IP to 5 requests per minute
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
@limiter.limit("5/minute")  # Limit each IP to 5 requests per minute
async def chat(
    request: Request,
    background_tasks: BackgroundTasks,
    chat_request: ChatRequest,
):
    try:
        agent = await get_banking_agent()
        inputs = {"messages":[("user",chat_request.query)]}

        # 2. Define the exact configuration dictionary LangGraph expects
        config = {"configurable": {"thread_id": chat_request.thread_id}}

        result = await agent.ainvoke(inputs,config=config)
        messages = result["messages"]
        final_answer = messages[-1].content

        # Dynamically extract all tool/retriever outputs from this turn
        retrieval_context = [
            str(m.content) for m in messages if isinstance(m, ToolMessage)
        ]

        # Schedule Step 1 (Retrieval Eval) in the background
        background_tasks.add_task(
            evaluate_retrieval_async,
            chat_request.thread_id,
            chat_request.query,
            final_answer,
            retrieval_context
        )

        # Schedule Step 2 (Generation Eval) in the background
        background_tasks.add_task(
            evaluate_generation_async,
            chat_request.thread_id,
            chat_request.query,
            final_answer,
            retrieval_context
        )

        return {"message":final_answer}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


