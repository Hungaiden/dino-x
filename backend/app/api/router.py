from fastapi import APIRouter
from app.api.endpoints import categories, posts

api_router = APIRouter()
api_router.include_router(categories.router, prefix="/categories", tags=["Categories"])
api_router.include_router(posts.router, prefix="/posts", tags=["Posts"])
