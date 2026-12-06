import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api import dependencies
from app.models.enums import PostTypeEnum
from app.models.user import User
from app.schemas.admin import (
    AdminOverviewResponse,
    AdminReportsResponse,
    AdminUsersResponse,
    AdminUserUpdateRequest,
    BulkPostStatusRequest,
    BulkPostStatusResponse,
    ReportReviewRequest,
    ReportReviewResponse,
)
from app.schemas.auth import UserResponse
from app.schemas.category import CategoryAdminItem
from app.services.admin_service import admin_service
from app.services.category_service import category_service

router = APIRouter()


@router.get("/overview", response_model=AdminOverviewResponse)
def get_admin_overview(
    days: int = Query(30, ge=7, le=90, description="Số ngày thống kê biểu đồ hoạt động"),
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy toàn bộ KPI tổng quan, biểu đồ hoạt động 30 ngày, top danh mục và báo cáo chờ duyệt."""
    return admin_service.get_overview(db, days=days)


@router.get("/export/posts.csv")
def export_posts_csv(
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Xuất danh sách bài đăng toàn hệ thống ra tệp CSV (UTF-8 BOM)."""
    csv_content = admin_service.export_posts_csv(db)
    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="timlai_posts_report.csv"'},
    )


@router.get("/reports", response_model=AdminReportsResponse)
def list_admin_reports(
    report_status: str | None = Query(
        None, alias="status", description="pending | resolved_hidden | dismissed"
    ),
    post_type: PostTypeEnum | None = Query(None),
    category_id: uuid.UUID | None = Query(None),
    search: str | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Danh sách báo cáo vi phạm kèm chi tiết bài đăng, ảnh và kết quả OCR đã che PII."""
    return admin_service.list_reports(
        db,
        status=report_status,
        post_type=post_type,
        category_id=category_id,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.patch("/reports/{report_id}", response_model=ReportReviewResponse)
def review_post_report(
    report_id: uuid.UUID,
    payload: ReportReviewRequest,
    admin_user: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Duyệt báo cáo vi phạm: `hide_post` (ẩn bài sang closed) hoặc `dismiss` (đánh dấu an toàn)."""
    try:
        return admin_service.review_report(
            db, report_id, admin_user=admin_user, action=payload.action
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.post("/posts/bulk-status", response_model=BulkPostStatusResponse)
def bulk_update_post_status(
    payload: BulkPostStatusRequest,
    admin_user: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Cập nhật trạng thái hàng loạt cho nhiều bài đăng đã chọn."""
    return admin_service.bulk_update_post_status(
        db, post_ids=payload.post_ids, status=payload.status, admin_user=admin_user
    )


@router.get("/users", response_model=AdminUsersResponse)
def list_admin_users(
    role: str | None = Query(None, description="user | admin"),
    is_active: bool | None = Query(None),
    search: str | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Danh sách người dùng kèm thống kê số bài đăng và số ca trao trả thành công."""
    return admin_service.list_users(
        db, role=role, is_active=is_active, search=search, skip=skip, limit=limit
    )


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_admin_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdateRequest,
    admin_user: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Khóa / mở khóa tài khoản hoặc phân quyền vai trò (user / admin)."""
    try:
        return admin_service.update_user(
            db,
            user_id,
            admin_user=admin_user,
            role=payload.role,
            is_active=payload.is_active,
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.get("/categories", response_model=list[CategoryAdminItem])
def list_admin_categories(
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Danh sách danh mục đồ vật kèm số bài đăng đang hoạt động."""
    return category_service.list_categories_with_counts(db)
