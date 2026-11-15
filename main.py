import uvicorn
from fastapi import FastAPI
from RAG.router import router

app = FastAPI(title="Banking RAG API")

app.include_router(router)


@app.get("/")
def health_check():
    return {"status": "ok"}


