import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api import dependencies
from app.models.user import User
from app.schemas.category import (
    CategoryCreateRequest,
    CategoryDeleteResponse,
    CategoryResponse,
    CategoryUpdateRequest,
)
from app.services.category_service import CategoryAlreadyExistsError, category_service

router = APIRouter()


@router.get("", response_model=list[CategoryResponse])
@router.get("/", response_model=list[CategoryResponse], include_in_schema=False)
def get_categories(db: Session = Depends(dependencies.get_db)):
    """Lấy danh sách danh mục đồ vật."""
    return category_service.get_all_categories(db)


@router.post("", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
@router.post(
    "/",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
def create_category(
    payload: CategoryCreateRequest,
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Thêm danh mục đồ vật mới (chỉ quản trị viên)."""
    try:
        return category_service.create_category(
            db,
            name=payload.name,
            name_vi=payload.name_vi,
            icon=payload.icon,
        )
    except CategoryAlreadyExistsError as err:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(err)) from err


@router.patch("/{category_id}", response_model=CategoryResponse)
def update_category(
    category_id: uuid.UUID,
    payload: CategoryUpdateRequest,
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Cập nhật danh mục đồ vật (chỉ quản trị viên)."""
    try:
        return category_service.update_category(
            db,
            category_id,
            name=payload.name,
            name_vi=payload.name_vi,
            icon=payload.icon,
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy danh mục.") from err
    except CategoryAlreadyExistsError as err:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(err)) from err


@router.delete("/{category_id}", response_model=CategoryDeleteResponse)
def delete_category(
    category_id: uuid.UUID,
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Xóa danh mục đồ vật (chỉ quản trị viên)."""
    try:
        category_service.delete_category(db, category_id)
        return CategoryDeleteResponse(deleted=True, category_id=str(category_id))
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy danh mục.") from err
