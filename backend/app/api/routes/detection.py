import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api import dependencies
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.enums import ProcessingStatusEnum
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post
from app.models.post_image import PostImage
from app.repositories.detected_object_repo import detected_object_repo
from app.services.detection_service import detection_service

router = APIRouter()


@router.post("/process-post/{post_id}")
def trigger_post_detection(
    post_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    run_async: bool = Query(True, description="Chạy bất đồng bộ trong background"),
    force_reprocess: bool = Query(False, description="Xử lý lại ngay cả khi đã completed"),
    db: Session = Depends(dependencies.get_db),
):
    """Kích hoạt detection cho tất cả ảnh của một bài đăng."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.")

    if run_async:
        background_tasks.add_task(detection_service.process_post_images, post_id, force_reprocess)
        return {
            "message": f"Đã bắt đầu xử lý detection bất đồng bộ cho bài đăng {post_id}.",
            "post_id": str(post_id),
            "status": "processing_queued",
        }
    else:
        results = detection_service.process_post_images(post_id, force_reprocess)
        return {
            "post_id": str(post_id),
            "results": results,
        }


@router.post("/process-image/{image_id}")
def trigger_single_image_detection(
    image_id: uuid.UUID,
    force_reprocess: bool = Query(False, description="Xử lý lại ngay cả khi đã completed"),
    db: Session = Depends(dependencies.get_db),
):
    """Xử lý detection cho một ảnh cụ thể."""
    image = db.query(PostImage).filter(PostImage.id == image_id).first()
    if not image:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh.")

    result = detection_service.process_single_image(db, image, force_reprocess=force_reprocess)
    return result


@router.post("/backfill")
def backfill_images(
    limit: int = Query(
        5, ge=1, le=50, description="Số lượng ảnh tối đa cần xử lý (giới hạn để kiểm soát chi phí)"
    ),
    force_reprocess: bool = Query(False, description="Xử lý lại cả ảnh đã completed"),
    db: Session = Depends(dependencies.get_db),
):
    """
    Backfill chạy detection cho các ảnh cũ chưa được xử lý (trạng thái pending/failed).
    Có giới hạn số lượng ảnh mỗi lần chạy để kiểm soát chi phí API.
    """
    summary = detection_service.backfill_unprocessed_images(
        db, limit=limit, force_reprocess=force_reprocess
    )
    return summary


@router.get("/status/{post_id}")
def get_post_detection_status(
    post_id: uuid.UUID,
    db: Session = Depends(dependencies.get_db),
):
    """Lấy trạng thái xử lý ảnh và danh sách đối tượng phát hiện được của một bài đăng."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.")

    images = db.query(PostImage).filter(PostImage.post_id == post_id).all()
    detected_objects = detected_object_repo.get_by_post_id(db, post_id)

    embedded_ids = set()
    if detected_objects:
        obj_ids = [o.id for o in detected_objects]
        emb_records = db.query(ObjectEmbedding.object_id).filter(ObjectEmbedding.object_id.in_(obj_ids)).all()
        embedded_ids = {r[0] for r in emb_records}

    return {
        "post_id": str(post_id),
        "post_title": post.title,
        "images": [
            {
                "id": str(img.id),
                "original_url": img.original_url,
                "processing_status": img.processing_status,
                "is_primary": img.is_primary,
            }
            for img in images
        ],
        "detected_objects": [
            {
                "id": str(obj.id),
                "image_id": str(obj.image_id),
                "label": obj.label,
                "confidence": obj.confidence,
                "bbox": obj.bbox,
                "crop_image_url": obj.crop_image_url,
                "is_primary": obj.is_primary,
                "has_embedding": obj.id in embedded_ids,
                "created_at": obj.created_at,
            }
            for obj in detected_objects
        ],
    }


@router.get("/stats")
def get_detection_stats(
    db: Session = Depends(dependencies.get_db),
):
    """Lấy thống kê tổng quan về tiến trình detection của toàn hệ thống."""
    total_images = db.query(PostImage).count()
    pending = (
        db.query(PostImage)
        .filter(PostImage.processing_status == ProcessingStatusEnum.pending)
        .count()
    )
    processing = (
        db.query(PostImage)
        .filter(PostImage.processing_status == ProcessingStatusEnum.processing)
        .count()
    )
    completed = (
        db.query(PostImage)
        .filter(PostImage.processing_status == ProcessingStatusEnum.completed)
        .count()
    )
    failed = (
        db.query(PostImage)
        .filter(PostImage.processing_status == ProcessingStatusEnum.failed)
        .count()
    )
    total_detected_objects = db.query(DetectedObject).count()
    primary_detected_objects = (
        db.query(DetectedObject).filter(DetectedObject.is_primary.is_(True)).count()
    )

    return {
        "total_images": total_images,
        "pending": pending,
        "processing": processing,
        "completed": completed,
        "failed": failed,
        "total_detected_objects": total_detected_objects,
        "primary_detected_objects": primary_detected_objects,
    }


@router.get("/feed")
def get_detection_feed(
    status_filter: str = Query("all", description="all, detected_only, pending_only, failed_only"),
    category_id: uuid.UUID | None = Query(None),
    search: str | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy danh sách các bài đăng kèm trạng thái ảnh và các đối tượng DINO-X đã phát hiện."""
    query = db.query(Post)
    if category_id:
        query = query.filter(Post.category_id == category_id)
    if search:
        search_term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Post.title.ilike(search_term),
                Post.description.ilike(search_term),
                Post.location_name.ilike(search_term),
            )
        )

    posts = query.order_by(Post.created_at.desc()).offset(skip).limit(limit).all()

    items = []
    for p in posts:
        images = db.query(PostImage).filter(PostImage.post_id == p.id).all()
        detected_objects = detected_object_repo.get_by_post_id(db, p.id)
        cat = (
            db.query(Category).filter(Category.id == p.category_id).first()
            if p.category_id
            else None
        )

        embedded_ids = set()
        if detected_objects:
            obj_ids = [o.id for o in detected_objects]
            emb_records = db.query(ObjectEmbedding.object_id).filter(ObjectEmbedding.object_id.in_(obj_ids)).all()
            embedded_ids = {r[0] for r in emb_records}

        has_detected = len(detected_objects) > 0
        has_failed = any(img.processing_status == ProcessingStatusEnum.failed for img in images)
        has_pending = any(img.processing_status == ProcessingStatusEnum.pending for img in images)

        if status_filter == "detected_only" and not has_detected:
            continue
        if status_filter == "pending_only" and not has_pending:
            continue
        if status_filter == "failed_only" and not has_failed:
            continue

        items.append({
            "id": str(p.id),
            "title": p.title,
            "post_type": p.post_type,
            "location_name": p.location_name,
            "event_time": p.event_time,
            "category": {
                "id": str(cat.id),
                "name": cat.name,
                "name_vi": cat.name_vi,
                "icon": cat.icon,
            } if cat else None,
            "images": [
                {
                    "id": str(img.id),
                    "original_url": img.original_url,
                    "processing_status": img.processing_status,
                    "is_primary": img.is_primary,
                }
                for img in images
            ],
            "detected_objects": [
                {
                    "id": str(o.id),
                    "image_id": str(o.image_id),
                    "label": o.label,
                    "confidence": o.confidence,
                    "bbox": o.bbox,
                    "crop_image_url": o.crop_image_url,
                    "is_primary": o.is_primary,
                    "has_embedding": o.id in embedded_ids,
                    "created_at": o.created_at,
                }
                if cat
                else None,
                "images": [
                    {
                        "id": str(img.id),
                        "original_url": img.original_url,
                        "processing_status": img.processing_status,
                        "is_primary": img.is_primary,
                    }
                    for img in images
                ],
                "detected_objects": [
                    {
                        "id": str(o.id),
                        "image_id": str(o.image_id),
                        "label": o.label,
                        "confidence": o.confidence,
                        "bbox": o.bbox,
                        "crop_image_url": o.crop_image_url,
                        "is_primary": o.is_primary,
                        "created_at": o.created_at,
                    }
                    for o in detected_objects
                ],
            }
        )

    return items
