from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List

from app.api import deps
from app.models.category import Category
from app.schemas.category import CategoryResponse

router = APIRouter()

@router.get("/", response_model=List[CategoryResponse])
def get_categories(db: Session = Depends(deps.get_db)):
    """Lấy danh sách danh mục đồ vật."""
    categories = db.query(Category).all()
    return categories
