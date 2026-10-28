from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import dependencies
from app.schemas.category import CategoryResponse
from app.services.category_service import category_service

router = APIRouter()


@router.get("/", response_model=list[CategoryResponse])
def get_categories(db: Session = Depends(dependencies.get_db)):
    """Lấy danh sách danh mục đồ vật."""
    categories = category_service.get_all_categories(db)
    return categories
