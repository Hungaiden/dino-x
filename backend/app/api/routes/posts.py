import uuid
from datetime import datetime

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
from sqlalchemy.orm import Session

from app.api import dependencies
from app.models.enums import PostTypeEnum
from app.schemas.post import PostResponse
from app.services.detection_service import detection_service
from app.services.post_service import post_service

router = APIRouter()


@router.post("", response_model=PostResponse)
@router.post("/", response_model=PostResponse, include_in_schema=False)
def create_post(
    background_tasks: BackgroundTasks,
    post_type: PostTypeEnum = Form(...),
    title: str = Form(...),
    category_id: uuid.UUID = Form(...),
    description: str | None = Form(None),
    location_name: str | None = Form(None),
    event_time: datetime | None = Form(None),
    run_async: bool = Query(
        False,
        description="Nếu False (mặc định), chạy đồng bộ đến hết bước lưu Vector CLIP 512 chiều rồi mới trả về.",
    ),
    files: list[UploadFile] = File(...),
    db: Session = Depends(dependencies.get_db),
):
    """Tạo bài viết mới, lưu ảnh lên MinIO, chạy AI Detection & Crop và lưu Vector CLIP 512 chiều (chưa tính Matching)."""
    if not files:
        raise HTTPException(status_code=400, detail="Vui lòng tải lên ít nhất 1 ảnh.")

    try:
        new_post = post_service.create_post(
            db=db,
            post_type=post_type,
            title=title,
            category_id=category_id,
            description=description,
            location_name=location_name,
            event_time=event_time,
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
            "event_time": new_post.event_time,
            "status": new_post.status,
            "created_at": new_post.created_at,
            "pipeline_results": pipeline_results,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi khi lưu dữ liệu: {e!s}") from e
