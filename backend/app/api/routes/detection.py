import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api import dependencies
from app.infrastructure.queue import ai_job_queue
from app.models.user import User
from app.services.detection_service import detection_service

router = APIRouter()


@router.post("/process-post/{post_id}")
def trigger_post_detection(
    post_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    run_async: bool = Query(True, description="Chạy bất đồng bộ trong background"),
    force_reprocess: bool = Query(
        False, description="Xử lý lại ngay cả khi đã completed (chỉ Admin)"
    ),
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Kích hoạt detection cho tất cả ảnh của một bài đăng (Chủ bài hoặc Admin)."""
    try:
        detection_service.assert_can_access_post_detection(db, post_id, current_user)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err

    effective_force = bool(force_reprocess and getattr(current_user, "role", "user") == "admin")

    if run_async:
        try:
            enqueue_info = ai_job_queue.enqueue_post_pipeline(
                post_id,
                background_tasks=background_tasks,
                force_reprocess=effective_force,
                run_matching=True,
            )
        except RuntimeError as queue_err:
            raise HTTPException(
                status_code=503,
                detail="Dịch vụ hàng đợi AI đang tạm gián đoạn. Vui lòng thử lại sau.",
            ) from queue_err
        queue_status = (
            "already_queued"
            if enqueue_info.get("status") == "already_queued"
            else "processing_queued"
        )
        return {
            "message": f"Đã bắt đầu xử lý detection bất đồng bộ cho bài đăng {post_id}.",
            "post_id": str(post_id),
            "status": queue_status,
            "ai_job_id": enqueue_info.get("job_id"),
            "ai_queue_backend": enqueue_info.get("backend"),
        }

    results = detection_service.process_post_images(post_id, effective_force, db=db)
    return {
        "post_id": str(post_id),
        "results": results,
    }


@router.post("/process-image/{image_id}")
def trigger_single_image_detection(
    image_id: uuid.UUID,
    force_reprocess: bool = Query(False, description="Xử lý lại ngay cả khi đã completed"),
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Xử lý detection cho một ảnh cụ thể (Chỉ Admin)."""
    try:
        return detection_service.process_image_by_id(db, image_id, force_reprocess=force_reprocess)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh.") from err


@router.post("/backfill")
def backfill_images(
    limit: int = Query(
        5, ge=1, le=50, description="Số lượng ảnh tối đa cần xử lý (giới hạn để kiểm soát chi phí)"
    ),
    force_reprocess: bool = Query(False, description="Xử lý lại cả ảnh đã completed"),
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Backfill chạy detection cho các ảnh cũ chưa được xử lý (Chỉ Admin)."""
    return detection_service.backfill_unprocessed_images(
        db, limit=limit, force_reprocess=force_reprocess
    )


@router.get("/status/{post_id}")
def get_post_detection_status(
    post_id: uuid.UUID,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy trạng thái xử lý ảnh và danh sách đối tượng phát hiện được của một bài đăng (Chủ bài hoặc Admin)."""
    try:
        detection_service.assert_can_access_post_detection(db, post_id, current_user)
        return detection_service.get_post_detection_status(db, post_id)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err


@router.get("/stats")
def get_detection_stats(
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy thống kê tổng quan về tiến trình detection của toàn hệ thống (Chỉ Admin)."""
    return detection_service.get_detection_stats(db)


@router.get("/feed")
def get_detection_feed(
    status_filter: str = Query("all", description="all, detected_only, pending_only, failed_only"),
    category_id: uuid.UUID | None = Query(None),
    search: str | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy danh sách các bài đăng đang hoạt động kèm trạng thái ảnh và các đối tượng AI (Chỉ Admin)."""
    return detection_service.get_detection_feed(
        db,
        status_filter=status_filter,
        category_id=category_id,
        search=search,
        skip=skip,
        limit=limit,
    )
