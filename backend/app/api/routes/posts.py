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
)
from fastapi.params import Form as FormParam
from sqlalchemy.orm import Session

from app.api import dependencies
from app.models.enums import PostTypeEnum
from app.schemas.post import PostLocationUpdateRequest, PostResponse
from app.services.detection_service import detection_service
from app.services.post_service import post_service

router = APIRouter()


def _unwrap_form(val: Any, default: Any = None) -> Any:
    if isinstance(val, FormParam):
        return default
    return val if val is not None else default


@router.post("", response_model=PostResponse)
@router.post("/", response_model=PostResponse, include_in_schema=False)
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
        description="Nếu False (mặc định), chạy đồng bộ đến hết bước lưu Vector CLIP 512 chiều rồi mới trả về.",
    ),
    files: list[UploadFile] = File(...),
    db: Session = Depends(dependencies.get_db),
):
    """Tạo bài viết mới kèm tọa độ/lộ trình, lưu ảnh lên MinIO, chạy AI Detection & Crop và lưu Vector CLIP 512 chiều."""
    if not files:
        raise HTTPException(status_code=400, detail="Vui lòng tải lên ít nhất 1 ảnh.")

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
        )

        pipeline_results = None
        if run_async:
            background_tasks.add_task(
                detection_service.process_post_images,
                new_post.id,
                run_matching=False,
            )
        else:
            pipeline_results = detection_service.process_post_images(
                new_post.id,
                run_matching=False,
                db=db,
            )

        return {
            "id": new_post.id,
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
        }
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
    db: Session = Depends(dependencies.get_db),
):
    """Lấy danh sách các bài đăng đang hoạt động kèm tọa độ chính (latitude, longitude) để vẽ lên Bản đồ tổng."""
    items = post_service.get_map_posts(
        db,
        post_type=post_type,
        category_id=category_id,
        search=search,
        include_without_coords=include_without_coords,
    )
    return {
        "total": len(items),
        "items": items,
    }


@router.put("/{post_id}/location")
def update_post_location(
    post_id: uuid.UUID,
    payload: PostLocationUpdateRequest,
    db: Session = Depends(dependencies.get_db),
):
    """Cập nhật tọa độ chính, địa chỉ chữ, bán kính và danh sách điểm lộ trình (route_points) của bài đăng."""
    try:
        updated = post_service.update_post_location(
            db,
            post_id,
            location_name=payload.location_name or payload.address_text,
            latitude=payload.latitude,
            longitude=payload.longitude,
            radius_meters=payload.radius_meters,
            route_points=payload.route_points,
        )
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
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
