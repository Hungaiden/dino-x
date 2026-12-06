from fastapi import APIRouter

from app.api.routes import (
    admin,
    auth,
    categories,
    detection,
    embeddings,
    matching,
    notifications,
    ocr,
    posts,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(categories.router, prefix="/categories", tags=["Categories"])
api_router.include_router(posts.router, prefix="/posts", tags=["Posts"])
api_router.include_router(detection.router, prefix="/detection", tags=["AI Detection"])
api_router.include_router(embeddings.router, prefix="/embeddings", tags=["AI Embedding"])
api_router.include_router(ocr.router, prefix="/ocr", tags=["AI Card OCR"])
api_router.include_router(matching.router, prefix="/matching", tags=["AI Matching"])
api_router.include_router(notifications.router, prefix="/notifications", tags=["Notifications"])
api_router.include_router(admin.router, prefix="/admin", tags=["Admin & Moderation"])
