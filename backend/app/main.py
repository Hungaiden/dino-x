from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings
from app.infrastructure.queue import ai_job_queue

app = FastAPI(
    title="Lost & Found AI System API",
    description="Backend API for AI-powered Lost & Found object detection, Card OCR, route matching, and multi-modal matching",
    version="1.0.0",
)

# Configure CORS using explicit origin allowlist from settings
_cors_origins = settings.resolved_cors_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials="*" not in _cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "message": "Lost & Found System Backend is running",
        "queue": ai_job_queue.check_health(),
    }


app.include_router(api_router, prefix="/api")
