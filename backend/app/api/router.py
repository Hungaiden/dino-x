from fastapi import APIRouter

from app.api.routes import categories, detection, embeddings, posts

api_router = APIRouter()
api_router.include_router(categories.router, prefix="/categories", tags=["Categories"])
api_router.include_router(posts.router, prefix="/posts", tags=["Posts"])
api_router.include_router(detection.router, prefix="/detection", tags=["AI Detection"])
api_router.include_router(embeddings.router, prefix="/embeddings", tags=["AI Embedding"])
