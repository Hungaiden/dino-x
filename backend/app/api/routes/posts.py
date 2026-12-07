import logging
import uuid
from datetime import datetime
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.params import Form as FormParam
from sqlalchemy.orm import Session

from app.api import dependencies
from app.core.database import SessionLocal
from app.core.upload_validation import MAX_IMAGES_PER_POST
from app.infrastructure.queue import ai_job_queue
from app.models.enums import PostStatusEnum, PostTypeEnum
from app.models.user import User
from app.schemas.admin import PostReportCreateRequest, PostReportCreateResponse
from app.schemas.post import (
    PostDeleteResponse,
    PostDetailResponse,
    PostListResponse,
    PostLocationUpdateRequest,
    PostResponse,
    PostStatusUpdateRequest,
    PostUpdateRequest,
)
from app.services.admin_service import admin_service
from app.services.detection_service import detection_service
from app.services.matching_service import matching_service
from app.services.ocr_service import (
    CardImageValidationError,
    CardValidationServiceUnavailableError,
)
from app.services.post_service import post_service

router = APIRouter()
logger = logging.getLogger(__name__)


def _rematch_post_in_background(post_id: uuid.UUID) -> None:
    """Chạy cập nhật gợi ý khớp nền sau khi chủ bài sửa nội dung/vị trí."""
    session = SessionLocal()
    try:
        matching_service.match_post_safely(session, post_id)
    finally:
        session.close()


def _unwrap_form(val: Any, default: Any = None) -> Any:
    if isinstance(val, FormParam):
        return default
    return val if val is not None else default


@router.get("", response_model=PostListResponse)
@router.get("/", response_model=PostListResponse, include_in_schema=False)
def list_posts(
    post_type: PostTypeEnum | None = Query(None, description="Lọc theo loại tin: lost | found"),
    category_id: uuid.UUID | None = Query(None, description="Lọc theo danh mục đồ vật"),
    post_status: PostStatusEnum | None = Query(
        PostStatusEnum.active,
        alias="status",
        description="Lọc theo trạng thái bài đăng (mặc định active)",
    ),
    search: str | None = Query(None, description="Từ khóa tìm kiếm tiêu đề / mô tả / địa điểm"),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    current_user: User | None = Depends(dependencies.get_optional_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy danh sách bài đăng có phân trang và bộ lọc."""
    if post_status == PostStatusEnum.closed and (
        current_user is None or getattr(current_user, "role", "user") != "admin"
    ):
        raise HTTPException(
            status_code=403,
            detail="Chỉ quản trị viên mới có quyền xem danh sách bài đăng đã đóng/ẩn.",
        )
    return post_service.list_posts(
        db,
        post_type=post_type,
        category_id=category_id,
        status=post_status,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.get("/me", response_model=PostListResponse)
def list_my_posts(
    post_type: PostTypeEnum | None = Query(None, description="Lọc theo loại tin: lost | found"),
    post_status: PostStatusEnum | None = Query(
        None,
        alias="status",
        description="Lọc theo trạng thái (để trống để lấy tất cả)",
    ),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy danh sách bài đăng của người dùng hiện đang đăng nhập."""
    return post_service.list_posts(
        db,
        post_type=post_type,
        status=post_status,
        user_id=current_user.id,
        skip=skip,
        limit=limit,
        include_match_counts=True,
    )


@router.post("", response_model=PostResponse, status_code=status.HTTP_201_CREATED)
@router.post(
    "/",
    response_model=PostResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
def create_post(
    background_tasks: BackgroundTasks,
    post_type: PostTypeEnum = Form(...),
    title: str = Form(...),
    category_id: uuid.UUID = Form(...),
    description: str | None = Form(None),
    location_name: str | None = Form(None),
    address_text: str | None = Form(None),
    latitude: float | None = Form(None),
    longitude: float | None = Form(None),
    radius_meters: float | None = Form(300.0),
    route_points: str | None = Form(
        None,
        description="Chuỗi JSON mảng từ 1 đến 5 điểm mốc: [{'order': 1, 'latitude': ..., 'longitude': ...}]",
    ),
    event_time: datetime | None = Form(None),
    run_async: bool = Query(
        False,
        description="Nếu False (mặc định), chạy đồng bộ pipeline AI rồi mới trả về.",
    ),
    run_matching: bool = Query(
        True,
        description="Tự động chạy Matching đa tín hiệu ngay sau khi hoàn tất Detect + CLIP + OCR.",
    ),
    files: list[UploadFile] = File(...),
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """
    Tạo bài viết mới gắn với tài khoản đăng nhập:
    Upload ảnh -> Grounding DINO Detection -> Crop -> CLIP 512D -> Card OCR (nếu là giấy tờ) -> Matching.
    """
    if not files:
        raise HTTPException(status_code=400, detail="Vui lòng tải lên ít nhất 1 ảnh.")
    if len(files) > MAX_IMAGES_PER_POST:
        raise HTTPException(
            status_code=400,
            detail=f"Mỗi bài đăng chỉ được tải lên tối đa {MAX_IMAGES_PER_POST} ảnh.",
        )

    clean_location = _unwrap_form(location_name) or _unwrap_form(address_text)
    clean_lat = _unwrap_form(latitude)
    clean_lng = _unwrap_form(longitude)
    clean_radius = _unwrap_form(radius_meters, 300.0)
    clean_route = _unwrap_form(route_points)

    try:
        new_post = post_service.create_post(
            db=db,
            post_type=post_type,
            title=title,
            category_id=category_id,
            description=_unwrap_form(description),
            location_name=clean_location,
            latitude=clean_lat,
            longitude=clean_lng,
            radius_meters=clean_radius,
            route_points=clean_route,
            event_time=_unwrap_form(event_time),
            files=files,
            user_id=current_user.id,
        )

        pipeline_results = None
        ai_job_id = None
        ai_queue_backend = None
        if run_async:
            try:
                enqueue_info = ai_job_queue.enqueue_post_pipeline(
                    new_post.id,
                    background_tasks=background_tasks,
                    run_matching=run_matching,
                )
                ai_job_id = enqueue_info.get("job_id")
                ai_queue_backend = enqueue_info.get("backend")
            except Exception as queue_err:
                logger.warning(
                    "AI queue unavailable while creating post %s; leaving images pending for backfill: %s",
                    new_post.id,
                    queue_err,
                )
                ai_job_id = None
                ai_queue_backend = "deferred_pending"
        else:
            pipeline_results = detection_service.process_post_images(
                new_post.id,
                run_matching=run_matching,
                db=db,
            )

        return {
            "id": new_post.id,
            "user_id": getattr(new_post, "user_id", None),
            "title": new_post.title,
            "description": new_post.description,
            "post_type": new_post.post_type,
            "category_id": new_post.category_id,
            "location_name": new_post.location_name,
            "address_text": new_post.location_name,
            "latitude": getattr(new_post, "latitude", None),
            "longitude": getattr(new_post, "longitude", None),
            "radius_meters": float(getattr(new_post, "radius_meters", None) or 300.0),
            "route_points": getattr(new_post, "route_points", None),
            "event_time": new_post.event_time,
            "status": new_post.status,
            "created_at": new_post.created_at,
            "pipeline_results": pipeline_results,
            "ai_job_id": ai_job_id,
            "ai_queue_backend": ai_queue_backend,
        }
    except CardImageValidationError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    except CardValidationServiceUnavailableError as err:
        raise HTTPException(status_code=503, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi khi lưu dữ liệu: {e!s}") from e


@router.get("/map")
def get_posts_for_map(
    post_type: PostTypeEnum | None = Query(None, description="Lọc theo loại tin: lost | found"),
    category_id: uuid.UUID | None = Query(None, description="Lọc theo danh mục đồ vật"),
    search: str | None = Query(None, description="Từ khóa tìm kiếm tiêu đề / địa chỉ"),
    include_without_coords: bool = Query(
        False, description="Bao gồm cả bài đăng cũ chưa gắn tọa độ GPS"
    ),
    limit: int = Query(300, ge=1, le=500, description="Số bài đăng tối đa hiển thị trên bản đồ"),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy danh sách các bài đăng đang hoạt động kèm tọa độ chính (latitude, longitude) để vẽ lên Bản đồ tổng."""
    items = post_service.get_map_posts(
        db,
        post_type=post_type,
        category_id=category_id,
        search=search,
        include_without_coords=include_without_coords,
        limit=limit,
    )
    return {
        "total": len(items),
        "items": items,
    }


@router.get("/{post_id}", response_model=PostDetailResponse)
def get_post_detail(
    post_id: uuid.UUID,
    current_user: User | None = Depends(dependencies.get_optional_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy chi tiết đầy đủ của 1 bài đăng kèm ảnh, vật thể AI và kết quả OCR thẻ (đã che PII)."""
    try:
        return post_service.get_post_detail(db, post_id, current_user=current_user)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err


@router.patch("/{post_id}", response_model=PostResponse)
def update_post(
    post_id: uuid.UUID,
    payload: PostUpdateRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Chỉnh sửa nội dung bài đăng (chỉ chủ bài đăng hoặc admin)."""
    resolved_location = (
        payload.location_name if payload.location_name is not None else payload.address_text
    )
    try:
        updated = post_service.update_post(
            db,
            post_id,
            current_user=current_user,
            title=payload.title,
            description=payload.description,
            category_id=payload.category_id,
            location_name=resolved_location,
            event_time=payload.event_time,
        )
        if updated.status == PostStatusEnum.active:
            background_tasks.add_task(_rematch_post_in_background, updated.id)
        return {
            "id": updated.id,
            "user_id": updated.user_id,
            "title": updated.title,
            "description": updated.description,
            "post_type": updated.post_type,
            "category_id": updated.category_id,
            "location_name": updated.location_name,
            "address_text": updated.location_name,
            "latitude": updated.latitude,
            "longitude": updated.longitude,
            "radius_meters": float(updated.radius_meters or 300.0),
            "route_points": updated.route_points,
            "event_time": updated.event_time,
            "status": updated.status,
            "created_at": updated.created_at,
        }
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.patch("/{post_id}/status")
def update_post_status(
    post_id: uuid.UUID,
    payload: PostStatusUpdateRequest,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Cập nhật trạng thái bài đăng: active | resolved | closed (chỉ chủ bài đăng hoặc admin)."""
    try:
        updated = post_service.update_post_status(
            db, post_id, current_user=current_user, status=payload.status
        )
        return {"id": str(updated.id), "status": updated.status}
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.put("/{post_id}/location")
def update_post_location(
    post_id: uuid.UUID,
    payload: PostLocationUpdateRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Cập nhật tọa độ chính, địa chỉ chữ, bán kính và danh sách điểm lộ trình (route_points) của bài đăng."""
    resolved_location = (
        payload.location_name if payload.location_name is not None else payload.address_text
    )
    try:
        updated = post_service.update_post_location(
            db,
            post_id,
            current_user=current_user,
            location_name=resolved_location,
            latitude=payload.latitude,
            longitude=payload.longitude,
            radius_meters=payload.radius_meters,
            route_points=payload.route_points,
        )
        if updated.status == PostStatusEnum.active:
            background_tasks.add_task(_rematch_post_in_background, updated.id)
        return {
            "id": str(updated.id),
            "location_name": updated.location_name,
            "address_text": updated.location_name,
            "latitude": updated.latitude,
            "longitude": updated.longitude,
            "radius_meters": updated.radius_meters,
            "route_points": updated.route_points,
        }
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.delete("/{post_id}", response_model=PostDeleteResponse)
def delete_post(
    post_id: uuid.UUID,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Xóa bài đăng và dọn sạch ảnh liên quan trên Object Storage (chỉ chủ bài hoặc admin)."""
    try:
        return post_service.delete_post(db, post_id, current_user=current_user)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.get("/{post_id}/route-matches")
def get_post_route_matches(
    post_id: uuid.UUID,
    radius_meters: float | None = Query(
        None, ge=10.0, le=10000.0, description="Ghi đè bán kính tìm kiếm (mét) nếu muốn thử nghiệm"
    ),
    same_category_only: bool = Query(
        False, description="Chỉ lấy các bài có cùng category_id tuyệt đối"
    ),
    include_out_of_radius: bool = Query(
        False, description="Trả về cả các bài nằm ngoài bán kính để đối sánh khoảng cách"
    ),
    current_user: User | None = Depends(dependencies.get_optional_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """
    Lấy toàn bộ routePoints của 1 bài đăng và danh sách các bài đăng đối ứng (LOST <-> FOUND)
    có khoảng cách chiếu vuông góc Point-to-Segment d_min <= radiusMeters, sắp xếp theo d_min tăng dần.
    """
    try:
        return post_service.get_post_route_matches(
            db,
            post_id,
            radius_meters=radius_meters,
            same_category_only=same_category_only,
            include_out_of_radius=include_out_of_radius,
            current_user=current_user,
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err


@router.post(
    "/{post_id}/report",
    response_model=PostReportCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def report_post(
    post_id: uuid.UUID,
    payload: PostReportCreateRequest,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Báo cáo bài đăng vi phạm (lộ thông tin CCCD, spam, sai sự thật...) để Admin kiểm duyệt."""
    try:
        return admin_service.create_post_report(
            db,
            post_id=post_id,
            reporter=current_user,
            reason=payload.reason,
            details=payload.details,
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileExistsError as err:
        raise HTTPException(status_code=409, detail=str(err)) from err
