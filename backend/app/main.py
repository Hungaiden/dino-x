from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router

app = FastAPI(
    title="Lost & Found AI System API",
    description="Backend API for AI-powered Lost & Found object detection, Card OCR, route matching, and multi-modal matching",
    version="1.0.0",
)

# Configure CORS for frontend access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {"status": "ok", "message": "Lost & Found System Backend is running"}


app.include_router(api_router, prefix="/api")
