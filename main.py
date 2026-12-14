import uvicorn
import os
from dotenv import load_dotenv

load_dotenv()
os.environ["LANGSMITH_HIDE_INPUTS"] = "true"
os.environ["LANGSMITH_HIDE_OUTPUTS"] = "true"

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from rag.router import router
from keycloak.user_admin import router as user_admin_router
from prometheus_fastapi_instrumentator import Instrumentator
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

app = FastAPI(title="OpenRAG API")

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
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.include_router(router)
app.include_router(user_admin_router)


@app.get("/")
def health_check():
    return {"status": "ok"}


# if __name__ == "__main__":
#     uvicorn.run(
#         app,
#         host=os.getenv("HOST", "127.0.0.1"),
#         port=int(os.getenv("PORT", "8000")),
#     )


