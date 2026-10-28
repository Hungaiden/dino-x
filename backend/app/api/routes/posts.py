import uuid
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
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
    files: list[UploadFile] = File(...),
    db: Session = Depends(dependencies.get_db),
):
    """Tạo bài viết mới, lưu ảnh vào Supabase Storage và kích hoạt DINO-X Detection trong background."""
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

        # Trigger DINO-X detection asynchronously so user doesn't wait
        background_tasks.add_task(detection_service.process_post_images, new_post.id)

        return new_post
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi khi lưu dữ liệu: {e!s}") from e
