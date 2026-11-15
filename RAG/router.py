import shutil

from fastapi import FastAPI, File, UploadFile, HTTPException,APIRouter
import os
from RAG.agent import get_banking_agent
from RAG.load_document import load_files
from RAG.qdrant_store import add_to_qdrant
from RAG.chunker import chunk_documents
from RAG.models import ChatRequest
from dotenv import load_dotenv
import os

load_dotenv()

UPLOAD_DIR = os.getenv("UPLOAD_DIR")

os.makedirs(UPLOAD_DIR, exist_ok=True)

router = APIRouter(
    prefix="/RAG",
    tags=["RAG"],
)

@router.post("/upload")
async def upload_file(file : UploadFile = File(...)):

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
async def chat(request:ChatRequest):
    try:
        agent = await get_banking_agent()

        inputs = {"messages":[("user",request.query)]}

        # 2. Define the exact configuration dictionary LangGraph expects
        config = {"configurable": {"thread_id": request.thread_id}}

        result = await agent.ainvoke(inputs,config=config)

        final_answer = result["messages"][-1].content
        return {"message":final_answer}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


