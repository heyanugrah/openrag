import uvicorn
import os
from dotenv import load_dotenv

load_dotenv()
os.environ["LANGSMITH_HIDE_INPUTS"] = "true"
os.environ["LANGSMITH_HIDE_OUTPUTS"] = "true"

from fastapi import FastAPI,Response
from fastapi.middleware.cors import CORSMiddleware
from RAG.router import router
from h11 import Response
from langsmith import traceable
from prometheus_fastapi_instrumentator import Instrumentator
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from prometheus_fastapi_instrumentator import Instrumentator
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

app = FastAPI(title="Banking RAG API")

# Automatically tracks HTTP requests, latency, and exposes GET /metrics
Instrumentator().instrument(app).expose(app)

cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "BACKEND_CORS_ORIGINS",
        "http://localhost:5173,http://localhost:4173,"
        "http://127.0.0.1:5173,http://127.0.0.1:4173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.include_router(router)


@app.get("/")
def health_check():
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

# if __name__ == "__main__":
#     uvicorn.run(
#         app,
#         host=os.getenv("HOST", "127.0.0.1"),
#         port=int(os.getenv("PORT", "8000")),
#     )


