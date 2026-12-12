import io
import json
import logging
import uuid
from datetime import datetime
from typing import Any

from fastapi import UploadFile
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.ai.matching.scorer import (
    DEFAULT_ROUTE_RADIUS_METERS,
    DEFAULT_UI_MIN_SCORE,
    MAX_ROUTE_POINTS,
    compute_category_score,
    evaluate_route_match,
)
from app.ai.privacy.card_redactor import (
    is_card_post_context,
    resolve_public_crop_url,
    resolve_public_image_url,
)
from app.core.upload_validation import MAX_IMAGES_PER_POST, read_and_validate_image_sync
from app.infrastructure.queue import ai_job_queue
from app.infrastructure.storage.s3 import (
    extract_storage_ref,
    make_private_storage_ref,
    storage_client,
)
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.enums import (
    MatchStatusEnum,
    PostStatusEnum,
    PostTypeEnum,
    ProcessingStatusEnum,
)
from app.models.match_result import MatchResult
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post
from app.models.post_image import PostImage
from app.models.user import User
from app.repositories.card_ocr_repo import card_ocr_repo
from app.repositories.detected_object_repo import detected_object_repo
from app.repositories.post_repo import (
    can_view_closed_post,
    can_view_post_ocr,
    post_repo,
)
from app.repositories.user_repo import user_repo
from app.services.notification_service import notification_service

logger = logging.getLogger(__name__)


def resolve_post_ai_processing_status(
    images: list[Any],
    job_status: str | None = None,
) -> str:
    """
    Tổng hợp trạng thái pipeline AI của một bài đăng từ RQ job (Redis) và trạng thái ảnh (DB).
    Ưu tiên trạng thái job đang chạy/chờ trong Redis để Frontend chờ xong cả bước Matching.
    """
    if job_status in {"queued", "scheduled", "deferred"}:
        return "pending"
    if job_status == "started":
        return "processing"
    if job_status in {"failed", "stopped", "canceled"}:
        return "failed"

    statuses = {
        getattr(img.processing_status, "value", img.processing_status) for img in (images or [])
    }
    if ProcessingStatusEnum.processing.value in statuses:
        return "processing"
    if ProcessingStatusEnum.pending.value in statuses:
        return "pending"
    if ProcessingStatusEnum.failed.value in statuses and (
        ProcessingStatusEnum.completed.value not in statuses
    ):
        return "failed"
    return "completed"


def _assert_post_owner_or_admin(post: Post, current_user: User) -> None:
    """Enforce that only the post owner or an admin can modify/delete a post."""
    if getattr(current_user, "role", "user") == "admin":
        return
    if post.user_id is None or post.user_id != current_user.id:
        raise PermissionError("Bạn không có quyền chỉnh sửa hoặc xóa bài đăng này.")


def _assert_not_closed_for_non_admin(post: Post, current_user: User) -> None:
    """Bảo toàn hồ sơ kiểm duyệt: không cho user thường mở lại, sửa hoặc xóa bài đã bị Admin ẩn (`closed`)."""
    if post.status == PostStatusEnum.closed and getattr(current_user, "role", "user") != "admin":
        raise PermissionError(
            "Bài đăng đã bị khóa/ẩn bởi quản trị viên nên không thể mở lại, chỉnh sửa hoặc xóa."
        )


def _serialize_route_points(post: Post) -> list[dict[str, Any]]:
    if post.route_points:
        return list(post.route_points)
    if post.latitude is not None and post.longitude is not None:
        return [{"order": 1, "latitude": float(post.latitude), "longitude": float(post.longitude)}]
    return []


def _extract_storage_key(url_or_key: str | None) -> str | None:
    is_priv, key = extract_storage_ref(url_or_key)
    if not key:
        return None
    return make_private_storage_ref(key) if is_priv else key


def normalize_location_payload(
    post_type: PostTypeEnum | str,
    *,
    latitude: float | None = None,
    longitude: float | None = None,
    radius_meters: float | None = None,
    route_points: str | list[Any] | None = None,
) -> tuple[float | None, float | None, float, list[dict[str, Any]] | None]:
    """
    Chuẩn hóa dữ liệu vị trí & lộ trình của bài đăng:
    - route_points chứa từ 1 đến tối đa 5 điểm (riêng tin FOUND chỉ lấy tối đa 1 điểm).
    - Tọa độ chính (latitude, longitude) luôn lấy bằng tọa độ của điểm đầu tiên route_points[0].
    - Nếu chỉ truyền (latitude, longitude) mà không truyền route_points, tự động tạo route_points có 1 phần tử.
    """
    if radius_meters is None:
        radius = float(DEFAULT_ROUTE_RADIUS_METERS)
    else:
        try:
            radius = float(radius_meters)
        except (TypeError, ValueError) as err:
            raise ValueError("Bán kính tìm kiếm không hợp lệ.") from err
        if radius <= 0 or radius > 10000.0:
            raise ValueError("Bán kính tìm kiếm phải nằm trong khoảng 1m đến 10.000m.")

    def _validate_coord_pair(lat_v: Any, lng_v: Any) -> tuple[float, float]:
        try:
            lat_f = float(lat_v)
            lng_f = float(lng_v)
        except (TypeError, ValueError) as err:
            raise ValueError("Tọa độ vĩ độ/kinh độ không hợp lệ.") from err
        if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lng_f <= 180.0):
            raise ValueError("Tọa độ nằm ngoài phạm vi hợp lệ (lat: -90..90, lng: -180..180).")
        return lat_f, lng_f

    parsed_points: list[dict[str, Any]] = []
    raw_list: list[Any] = []

    if isinstance(route_points, str) and route_points.strip():
        try:
            loaded = json.loads(route_points)
        except json.JSONDecodeError as err:
            raise ValueError("Định dạng JSON của lộ trình (route_points) không hợp lệ.") from err
        if not isinstance(loaded, list):
            raise ValueError("Lộ trình (route_points) phải là một danh sách điểm tọa độ.")
        raw_list = loaded
    elif isinstance(route_points, list):
        raw_list = route_points

    for idx, item in enumerate(raw_list):
        if hasattr(item, "model_dump"):
            item = item.model_dump()
        if isinstance(item, dict):
            lat_val = item.get("latitude")
            lng_val = item.get("longitude")
            if lat_val is not None and lng_val is not None:
                lat_f, lng_f = _validate_coord_pair(lat_val, lng_val)
                pt_dict: dict[str, Any] = {
                    "order": int(item.get("order", idx + 1)),
                    "latitude": lat_f,
                    "longitude": lng_f,
                }
                if item.get("note"):
                    pt_dict["note"] = str(item["note"])
                parsed_points.append(pt_dict)

    parsed_points.sort(key=lambda p: p["order"])
    max_pts = (
        1
        if str(post_type) in ("found", "PostTypeEnum.found") or post_type == PostTypeEnum.found
        else MAX_ROUTE_POINTS
    )
    parsed_points = parsed_points[:max_pts]
    for idx, pt in enumerate(parsed_points, start=1):
        pt["order"] = idx

    if parsed_points:
        rep_lat = float(parsed_points[0]["latitude"])
        rep_lng = float(parsed_points[0]["longitude"])
        return rep_lat, rep_lng, radius, parsed_points

    if (latitude is None) != (longitude is None):
        raise ValueError("Cần cung cấp đầy đủ cả vĩ độ (latitude) và kinh độ (longitude).")

    if latitude is not None and longitude is not None:
        rep_lat, rep_lng = _validate_coord_pair(latitude, longitude)
        single_route = [{"order": 1, "latitude": rep_lat, "longitude": rep_lng}]
        return rep_lat, rep_lng, radius, single_route

    return None, None, radius, None


class PostService:
    @staticmethod
    def create_post(
        db: Session,
        post_type: PostTypeEnum,
        title: str,
        category_id: uuid.UUID,
        files: list[UploadFile],
        description: str | None = None,
        location_name: str | None = None,
        event_time: datetime | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_meters: float | None = DEFAULT_ROUTE_RADIUS_METERS,
        route_points: str | list[Any] | None = None,
        user_id: uuid.UUID | None = None,
    ) -> Post:
        clean_title = (title or "").strip()
        if len(clean_title) < 3 or len(clean_title) > 255:
            raise ValueError("Tiêu đề bài đăng phải có từ 3 đến 255 ký tự.")

        if not files:
            raise ValueError("Vui lòng tải lên ít nhất 1 ảnh.")
        if len(files) > MAX_IMAGES_PER_POST:
            raise ValueError(f"Mỗi bài đăng chỉ được tải lên tối đa {MAX_IMAGES_PER_POST} ảnh.")

        category_exists = db.query(Category).filter(Category.id == category_id).first()
        if category_exists is None:
            raise ValueError("Danh mục đồ vật không tồn tại.")

        # Xác minh toàn bộ ảnh trước khi tải lên Storage để tránh upload thừa nếu có tệp không hợp lệ
        validated_files = [read_and_validate_image_sync(file) for file in files]

        rep_lat, rep_lng, norm_radius, norm_route = normalize_location_payload(
            post_type,
            latitude=latitude,
            longitude=longitude,
            radius_meters=radius_meters,
            route_points=route_points,
        )

        clean_location_name = (
            (location_name.strip() or None) if isinstance(location_name, str) else location_name
        )

        uploaded_refs: list[str] = []
        try:
            with db.begin_nested():
                post_in: dict[str, Any] = {
                    "post_type": post_type,
                    "title": clean_title,
                    "category_id": category_id,
                    "description": description,
                    "location_name": clean_location_name,
                    "latitude": rep_lat,
                    "longitude": rep_lng,
                    "radius_meters": norm_radius,
                    "route_points": norm_route,
                    "event_time": event_time,
                }
                if user_id is not None:
                    post_in["user_id"] = user_id

                images_in = []
                for index, validated in enumerate(validated_files):
                    file_ref = storage_client.upload_private_file(
                        io.BytesIO(validated.data),
                        validated.filename,
                        validated.content_type,
                    )
                    uploaded_refs.append(file_ref)

                    images_in.append(
                        {
                            "original_url": file_ref,
                            "display_order": index,
                            "is_primary": (index == 0),
                        }
                    )

                new_post = post_repo.create_post_with_images(
                    db, post_in=post_in, images_in=images_in
                )

            db.commit()
            db.refresh(new_post)
            return new_post

        except Exception as e:
            db.rollback()
            for ref in uploaded_refs:
                try:
                    storage_client.delete_file(ref)
                except Exception as cleanup_err:
                    logger.warning(
                        "Failed to clean up uploaded storage object %s after create_post error: %s",
                        ref,
                        cleanup_err,
                    )
            raise e

    @staticmethod
    def list_posts(
        db: Session,
        *,
        post_type: PostTypeEnum | None = None,
        category_id: uuid.UUID | None = None,
        status: PostStatusEnum | None = PostStatusEnum.active,
        search: str | None = None,
        user_id: uuid.UUID | None = None,
        skip: int = 0,
        limit: int = 20,
        include_match_counts: bool = False,
    ) -> dict[str, Any]:
        """Lấy danh sách bài đăng có phân trang và lọc, gom batch query tránh N+1."""
        query = db.query(Post)
        if status is not None:
            query = query.filter(Post.status == status)
        if post_type is not None:
            query = query.filter(Post.post_type == post_type)
        if category_id is not None:
            query = query.filter(Post.category_id == category_id)
        if user_id is not None:
            query = query.filter(Post.user_id == user_id)
        if search and search.strip():
            term = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    Post.title.ilike(term),
                    Post.description.ilike(term),
                    Post.location_name.ilike(term),
                )
            )

        total = query.count()
        posts = query.order_by(Post.created_at.desc()).offset(skip).limit(limit).all()
        if not posts:
            return {"total": total, "skip": skip, "limit": limit, "items": []}

        post_ids = [p.id for p in posts]
        cat_ids = list({p.category_id for p in posts if p.category_id is not None})
        user_ids = list({p.user_id for p in posts if p.user_id is not None})

        categories_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(cat_ids)).all()}
            if cat_ids
            else {}
        )
        users_map = user_repo.get_by_ids(db, user_ids)

        all_images = (
            db.query(PostImage)
            .filter(PostImage.post_id.in_(post_ids))
            .order_by(PostImage.is_primary.desc(), PostImage.display_order.asc())
            .all()
        )
        images_by_post: dict[uuid.UUID, list[PostImage]] = {}
        for img in all_images:
            images_by_post.setdefault(img.post_id, []).append(img)

        all_objs = db.query(DetectedObject).filter(DetectedObject.post_id.in_(post_ids)).all()
        obj_count_by_post: dict[uuid.UUID, int] = {}
        for obj in all_objs:
            obj_count_by_post[obj.post_id] = obj_count_by_post.get(obj.post_id, 0) + 1

        ocr_by_post = card_ocr_repo.get_by_post_ids(db, post_ids)

        ai_match_count_by_post: dict[uuid.UUID, int] = {}
        claim_count_by_post: dict[uuid.UUID, int] = {}
        confirmed_handover_post_ids: set[uuid.UUID] = set()
        if include_match_counts:
            lost_ids = [p.id for p in posts if p.post_type == PostTypeEnum.lost]
            found_ids = [p.id for p in posts if p.post_type == PostTypeEnum.found]
            match_filters = []
            if lost_ids:
                match_filters.append(MatchResult.lost_post_id.in_(lost_ids))
            if found_ids:
                match_filters.append(MatchResult.found_post_id.in_(found_ids))
            if match_filters:
                match_rows = db.query(MatchResult).filter(or_(*match_filters)).all()
                lost_id_set = set(lost_ids)
                found_id_set = set(found_ids)
                for m in match_rows:
                    is_claimed = (
                        bool(getattr(m, "lost_confirmed", False))
                        or m.status == MatchStatusEnum.confirmed
                    )
                    if m.lost_post_id in lost_id_set:
                        score_val = float(getattr(m, "total_score", 0.0) or 0.0)
                        if m.status != MatchStatusEnum.rejected and (
                            score_val >= DEFAULT_UI_MIN_SCORE or is_claimed
                        ):
                            ai_match_count_by_post[m.lost_post_id] = (
                                ai_match_count_by_post.get(m.lost_post_id, 0) + 1
                            )
                        if is_claimed:
                            claim_count_by_post[m.lost_post_id] = (
                                claim_count_by_post.get(m.lost_post_id, 0) + 1
                            )
                        if m.status == MatchStatusEnum.confirmed:
                            confirmed_handover_post_ids.add(m.lost_post_id)
                    if m.found_post_id in found_id_set:
                        if is_claimed:
                            claim_count_by_post[m.found_post_id] = (
                                claim_count_by_post.get(m.found_post_id, 0) + 1
                            )
                        if m.status == MatchStatusEnum.confirmed:
                            confirmed_handover_post_ids.add(m.found_post_id)

        items: list[dict[str, Any]] = []
        for p in posts:
            cat = categories_map.get(p.category_id) if p.category_id else None
            author = users_map.get(p.user_id) if p.user_id else None
            p_imgs = images_by_post.get(p.id, [])
            is_card = is_card_post_context(
                p.title,
                p.description,
                cat.name if cat else None,
                cat.name_vi if cat else None,
            )
            img_urls = [
                u
                for u in (resolve_public_image_url(img, is_card_post=is_card) for img in p_imgs)
                if u
            ]
            items.append(
                {
                    "id": str(p.id),
                    "user_id": str(p.user_id) if p.user_id else None,
                    "title": p.title,
                    "description": p.description,
                    "post_type": p.post_type,
                    "status": p.status,
                    "category": (
                        {
                            "id": str(cat.id),
                            "name": cat.name,
                            "name_vi": cat.name_vi,
                            "icon": cat.icon,
                        }
                        if cat
                        else None
                    ),
                    "author": (
                        {"id": str(author.id), "full_name": author.full_name} if author else None
                    ),
                    "location_name": p.location_name,
                    "latitude": float(p.latitude) if p.latitude is not None else None,
                    "longitude": float(p.longitude) if p.longitude is not None else None,
                    "radius_meters": float(p.radius_meters or DEFAULT_ROUTE_RADIUS_METERS),
                    "route_points": _serialize_route_points(p),
                    "primary_image_url": img_urls[0] if img_urls else None,
                    "image_urls": img_urls,
                    "image_count": len(p_imgs),
                    "ai_processing_status": resolve_post_ai_processing_status(p_imgs),
                    "detected_objects_count": obj_count_by_post.get(p.id, 0),
                    "has_card_ocr": bool(ocr_by_post.get(p.id)),
                    "ai_match_count": ai_match_count_by_post.get(p.id, 0),
                    "claim_request_count": claim_count_by_post.get(p.id, 0),
                    "has_confirmed_handover": p.id in confirmed_handover_post_ids,
                    "event_time": p.event_time,
                    "created_at": p.created_at,
                }
            )

        return {"total": total, "skip": skip, "limit": limit, "items": items}

    @staticmethod
    def get_post_detail(
        db: Session,
        post_id: uuid.UUID,
        *,
        current_user: User | None = None,
    ) -> dict[str, Any]:
        """Lấy chi tiết đầy đủ của 1 bài đăng kèm ảnh, vật thể AI và kết quả OCR đã che PII."""
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        if post.status == PostStatusEnum.closed and not can_view_closed_post(post, current_user):
            raise LookupError(f"Post {post_id} not found.")

        cat = (
            db.query(Category).filter(Category.id == post.category_id).first()
            if post.category_id
            else None
        )
        author = user_repo.get(db, post.user_id) if post.user_id else None
        images = (
            db.query(PostImage)
            .filter(PostImage.post_id == post.id)
            .order_by(PostImage.is_primary.desc(), PostImage.display_order.asc())
            .all()
        )
        detected_objects = detected_object_repo.get_by_post_id(db, post.id)

        embedded_ids: set[uuid.UUID] = set()
        if detected_objects:
            obj_ids = [o.id for o in detected_objects]
            emb_rows = (
                db.query(ObjectEmbedding.object_id)
                .filter(ObjectEmbedding.object_id.in_(obj_ids))
                .all()
            )
            embedded_ids = {r[0] for r in emb_rows}

        ocr_records = card_ocr_repo.get_by_post_id(db, post.id)
        has_card_ocr = bool(ocr_records)
        can_see_ocr = can_view_post_ocr(post, current_user)
        job_status = ai_job_queue.get_post_job_status(post.id)
        ai_processing_status = resolve_post_ai_processing_status(images, job_status=job_status)
        images_by_id = {img.id: img for img in images}
        is_card = is_card_post_context(
            post.title,
            post.description,
            cat.name if cat else None,
            cat.name_vi if cat else None,
        )
        hide_card_auto_desc = not can_see_ocr and (is_card or has_card_ocr)

        return {
            "id": str(post.id),
            "user_id": str(post.user_id) if post.user_id else None,
            "title": post.title,
            "description": post.description,
            "post_type": post.post_type,
            "status": post.status,
            "ai_processing_status": ai_processing_status,
            "category": (
                {
                    "id": str(cat.id),
                    "name": cat.name,
                    "name_vi": cat.name_vi,
                    "icon": cat.icon,
                }
                if cat
                else None
            ),
            "author": {"id": str(author.id), "full_name": author.full_name} if author else None,
            "location_name": post.location_name,
            "address_text": post.location_name,
            "latitude": float(post.latitude) if post.latitude is not None else None,
            "longitude": float(post.longitude) if post.longitude is not None else None,
            "radius_meters": float(post.radius_meters or DEFAULT_ROUTE_RADIUS_METERS),
            "route_points": _serialize_route_points(post),
            "event_time": post.event_time,
            "created_at": post.created_at,
            "updated_at": post.updated_at,
            "images": [
                {
                    "id": str(img.id),
                    "original_url": resolve_public_image_url(img, is_card_post=is_card) or "",
                    "thumbnail_url": (
                        img.blurred_url if (is_card or img.blurred_url) else img.thumbnail_url
                    ),
                    "is_blurred": bool(img.blurred_url),
                    "display_order": int(img.display_order or 0),
                    "is_primary": bool(img.is_primary),
                    "processing_status": img.processing_status,
                }
                for img in images
            ],
            "detected_objects": [
                {
                    "id": str(o.id),
                    "image_id": str(o.image_id) if o.image_id else None,
                    "label": o.label,
                    "confidence": float(o.confidence) if o.confidence is not None else None,
                    "bbox": o.bbox,
                    "crop_image_url": resolve_public_crop_url(
                        o, images_by_id.get(o.image_id), is_card_post=is_card
                    ),
                    "auto_description": None if hide_card_auto_desc else o.auto_description,
                    "is_primary": bool(o.is_primary),
                    "has_embedding": o.id in embedded_ids,
                    "created_at": o.created_at,
                }
                for o in detected_objects
            ],
            "has_card_ocr": has_card_ocr,
            "card_ocr_results": ocr_records if can_see_ocr else [],
        }

    @staticmethod
    def update_post(
        db: Session,
        post_id: uuid.UUID,
        *,
        current_user: User,
        title: str | None = None,
        description: str | None = None,
        category_id: uuid.UUID | None = None,
        location_name: str | None = None,
        event_time: datetime | None = None,
    ) -> Post:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        _assert_post_owner_or_admin(post, current_user)
        _assert_not_closed_for_non_admin(post, current_user)

        old_cat_name: str | None = None
        old_cat_name_vi: str | None = None
        if post.category_id is not None:
            old_cat = db.query(Category).filter(Category.id == post.category_id).first()
            raw_old_name = getattr(old_cat, "name", None)
            raw_old_name_vi = getattr(old_cat, "name_vi", None)
            old_cat_name = raw_old_name if isinstance(raw_old_name, str) else None
            old_cat_name_vi = raw_old_name_vi if isinstance(raw_old_name_vi, str) else None
        was_card = is_card_post_context(post.title, post.description, old_cat_name, old_cat_name_vi)

        new_cat_name = old_cat_name
        new_cat_name_vi = old_cat_name_vi
        if title is not None:
            clean_title = title.strip()
            if len(clean_title) < 3 or len(clean_title) > 255:
                raise ValueError("Tiêu đề bài đăng phải có từ 3 đến 255 ký tự.")
            post.title = clean_title
        if description is not None:
            post.description = description
        if category_id is not None:
            cat_exists = db.query(Category).filter(Category.id == category_id).first()
            if cat_exists is None:
                raise ValueError("Danh mục đồ vật không tồn tại.")
            post.category_id = category_id
            raw_new_name = getattr(cat_exists, "name", None)
            raw_new_name_vi = getattr(cat_exists, "name_vi", None)
            new_cat_name = raw_new_name if isinstance(raw_new_name, str) else None
            new_cat_name_vi = raw_new_name_vi if isinstance(raw_new_name_vi, str) else None
        if location_name is not None:
            post.location_name = location_name.strip() or None
        if event_time is not None:
            post.event_time = event_time

        is_card_now = is_card_post_context(
            post.title, post.description, new_cat_name, new_cat_name_vi
        )
        superseded_thumbnails: list[str] = []
        needs_card_redaction = False
        if not was_card and is_card_now:
            post_images = db.query(PostImage).filter(PostImage.post_id == post.id).all()
            for img in post_images:
                old_thumb = getattr(img, "thumbnail_url", None)
                if isinstance(old_thumb, str) and old_thumb:
                    superseded_thumbnails.append(old_thumb)
                    img.thumbnail_url = None
                if not getattr(img, "blurred_url", None):
                    img.processing_status = ProcessingStatusEnum.pending
                    needs_card_redaction = True

        db.commit()
        db.refresh(post)

        for old_thumb in superseded_thumbnails:
            try:
                if not storage_client.delete_file(old_thumb):
                    logger.warning(
                        "Storage delete_file returned False for unredacted thumbnail %s after post %s became card post",
                        old_thumb,
                        post.id,
                    )
            except Exception as del_err:
                logger.warning(
                    "Failed to delete unredacted thumbnail %s after post %s became card post: %s",
                    old_thumb,
                    post.id,
                    del_err,
                )
        if needs_card_redaction:
            try:
                ai_job_queue.enqueue_post_pipeline(
                    post.id,
                    force_reprocess=True,
                    run_matching=True,
                )
            except Exception as q_err:
                logger.warning(
                    "Could not re-enqueue AI privacy redaction for reclassified card post %s: %s",
                    post.id,
                    q_err,
                )

        return post

    @staticmethod
    def update_post_status(
        db: Session,
        post_id: uuid.UUID,
        *,
        current_user: User,
        status: PostStatusEnum,
    ) -> Post:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        _assert_post_owner_or_admin(post, current_user)
        _assert_not_closed_for_non_admin(post, current_user)

        is_admin = getattr(current_user, "role", "user") == "admin"
        if status == PostStatusEnum.closed and not is_admin:
            raise PermissionError("Chỉ quản trị viên mới có quyền ẩn/khóa bài đăng kiểm duyệt.")

        prev_status = post.status
        if (
            prev_status == PostStatusEnum.resolved
            and status == PostStatusEnum.active
            and not is_admin
        ):
            confirmed_handover = (
                db.query(MatchResult)
                .filter(
                    MatchResult.status == MatchStatusEnum.confirmed,
                    or_(
                        MatchResult.lost_post_id == post.id,
                        MatchResult.found_post_id == post.id,
                    ),
                )
                .first()
            )
            if confirmed_handover is not None:
                raise ValueError(
                    "Bài đăng đã hoàn tất trao trả với đối phương, không thể tự ý mở lại một phía."
                )

        post.status = status
        if is_admin and status == PostStatusEnum.closed and prev_status != PostStatusEnum.closed:
            from app.services.admin_service import admin_service

            admin_service._cascade_close_post_moderation(
                db,
                [post.id],
                admin_user=current_user,
            )

        if (
            is_admin
            and post.user_id is not None
            and post.user_id != current_user.id
            and prev_status != status
            and status in (PostStatusEnum.closed, PostStatusEnum.active)
        ):
            notification_service.notify_post_moderated(
                db,
                post=post,
                admin_user=current_user,
                new_status=status,
            )
        db.commit()
        db.refresh(post)
        return post

    @staticmethod
    def delete_post(
        db: Session,
        post_id: uuid.UUID,
        *,
        current_user: User,
    ) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        _assert_post_owner_or_admin(post, current_user)
        _assert_not_closed_for_non_admin(post, current_user)

        images = db.query(PostImage).filter(PostImage.post_id == post.id).all()
        objects = db.query(DetectedObject).filter(DetectedObject.post_id == post.id).all()
        storage_keys: set[str] = set()
        for img in images:
            for url in (img.original_url, img.blurred_url, img.thumbnail_url):
                key = _extract_storage_key(url)
                if key:
                    storage_keys.add(key)
        for obj in objects:
            key = _extract_storage_key(obj.crop_image_url)
            if key:
                storage_keys.add(key)

        db.delete(post)
        db.commit()

        try:
            ai_job_queue.cancel_post_job(post_id)
        except Exception as err:
            logger.debug("Failed to cancel AI job for deleted post %s: %s", post_id, err)

        for key in storage_keys:
            try:
                storage_client.delete_file(key)
            except Exception as err:
                logger.warning(
                    "Failed to delete storage object %s for post %s: %s", key, post_id, err
                )

        return {"deleted": True, "post_id": str(post_id)}

    @staticmethod
    def update_post_location(
        db: Session,
        post_id: uuid.UUID,
        *,
        current_user: User | None = None,
        location_name: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_meters: float | None = None,
        route_points: str | list[Any] | None = None,
    ) -> Post:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        if current_user is not None:
            _assert_post_owner_or_admin(post, current_user)
            _assert_not_closed_for_non_admin(post, current_user)

        rep_lat, rep_lng, norm_radius, norm_route = normalize_location_payload(
            post.post_type,
            latitude=latitude,
            longitude=longitude,
            radius_meters=radius_meters if radius_meters is not None else post.radius_meters,
            route_points=route_points,
        )
        if location_name is not None:
            post.location_name = location_name.strip() or None
        post.latitude = rep_lat
        post.longitude = rep_lng
        post.radius_meters = norm_radius
        post.route_points = norm_route

        db.commit()
        db.refresh(post)
        return post

    @staticmethod
    def get_map_posts(
        db: Session,
        *,
        post_type: PostTypeEnum | None = None,
        category_id: uuid.UUID | None = None,
        search: str | None = None,
        include_without_coords: bool = False,
        limit: int = 300,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 500))
        query = db.query(Post).filter(Post.status == PostStatusEnum.active)
        if not include_without_coords:
            query = query.filter(Post.latitude.isnot(None), Post.longitude.isnot(None))
        if post_type is not None:
            query = query.filter(Post.post_type == post_type)
        if category_id is not None:
            query = query.filter(Post.category_id == category_id)
        if search and search.strip():
            term = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    Post.title.ilike(term),
                    Post.description.ilike(term),
                    Post.location_name.ilike(term),
                )
            )

        posts = query.order_by(Post.created_at.desc()).limit(safe_limit).all()
        if not posts:
            return []

        post_ids = [p.id for p in posts]
        cat_ids = {p.category_id for p in posts if p.category_id is not None}
        categories_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(cat_ids)).all()}
            if cat_ids
            else {}
        )
        all_images = (
            db.query(PostImage)
            .filter(PostImage.post_id.in_(post_ids))
            .order_by(PostImage.is_primary.desc(), PostImage.display_order.asc())
            .all()
        )
        images_by_post: dict[uuid.UUID, list[PostImage]] = {}
        for img in all_images:
            images_by_post.setdefault(img.post_id, []).append(img)

        result: list[dict[str, Any]] = []
        for p in posts:
            cat = categories_map.get(p.category_id) if p.category_id else None
            p_imgs = images_by_post.get(p.id, [])
            is_card = is_card_post_context(
                p.title,
                p.description,
                cat.name if cat else None,
                cat.name_vi if cat else None,
            )
            img_urls = [
                u
                for u in (resolve_public_image_url(img, is_card_post=is_card) for img in p_imgs)
                if u
            ]
            primary_url = img_urls[0] if img_urls else None
            route_pts = _serialize_route_points(p)
            result.append(
                {
                    "id": str(p.id),
                    "title": p.title,
                    "description": p.description,
                    "post_type": p.post_type,
                    "category_id": str(p.category_id) if p.category_id else None,
                    "category_name": (cat.name_vi or cat.name) if cat else None,
                    "location_name": p.location_name,
                    "address_text": p.location_name,
                    "latitude": float(p.latitude) if p.latitude is not None else None,
                    "longitude": float(p.longitude) if p.longitude is not None else None,
                    "radius_meters": float(p.radius_meters or DEFAULT_ROUTE_RADIUS_METERS),
                    "route_points": route_pts,
                    "primary_image_url": primary_url,
                    "image_urls": img_urls,
                    "event_time": p.event_time,
                    "created_at": p.created_at,
                }
            )
        return result

    @staticmethod
    def get_post_route_matches(
        db: Session,
        post_id: uuid.UUID,
        *,
        radius_meters: float | None = None,
        same_category_only: bool = False,
        include_out_of_radius: bool = False,
        current_user: User | None = None,
    ) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        if post.status == PostStatusEnum.closed and not can_view_closed_post(post, current_user):
            raise LookupError(f"Post {post_id} not found.")

        target_type = (
            PostTypeEnum.found if post.post_type == PostTypeEnum.lost else PostTypeEnum.lost
        )
        cand_query = db.query(Post).filter(
            Post.status == PostStatusEnum.active,
            Post.post_type == target_type,
            Post.id != post.id,
            Post.latitude.isnot(None),
            Post.longitude.isnot(None),
        )
        if same_category_only and post.category_id is not None:
            cand_query = cand_query.filter(Post.category_id == post.category_id)

        candidates = cand_query.all()
        all_involved_ids = [post.id] + [c.id for c in candidates]
        cat_ids = {p.category_id for p in [post, *candidates] if p.category_id is not None}
        categories_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(cat_ids)).all()}
            if cat_ids
            else {}
        )
        all_images = (
            db.query(PostImage)
            .filter(PostImage.post_id.in_(all_involved_ids))
            .order_by(PostImage.is_primary.desc(), PostImage.display_order.asc())
            .all()
        )
        images_by_post: dict[uuid.UUID, list[PostImage]] = {}
        for img in all_images:
            images_by_post.setdefault(img.post_id, []).append(img)

        src_route_pts = _serialize_route_points(post)
        src_cat = categories_map.get(post.category_id) if post.category_id else None
        src_imgs = images_by_post.get(post.id, [])

        matches: list[dict[str, Any]] = []
        for cand in candidates:
            if post.post_type == PostTypeEnum.lost:
                lost_p, found_p = post, cand
            else:
                lost_p, found_p = cand, post

            eff_radius = (
                float(radius_meters)
                if radius_meters is not None and radius_meters > 0
                else float(lost_p.radius_meters or DEFAULT_ROUTE_RADIUS_METERS)
            )
            geo_eval = evaluate_route_match(
                found_p.latitude,
                found_p.longitude,
                lost_p.route_points,
                lost_lat=lost_p.latitude,
                lost_lng=lost_p.longitude,
                radius_meters=eff_radius,
            )
            if geo_eval["distance_meters"] is None:
                continue

            cat_score = compute_category_score(
                lost_p.category_id,
                found_p.category_id,
                None,
                None,
                lost_title=lost_p.title,
                found_title=found_p.title,
            )
            is_category_compatible = (lost_p.category_id == found_p.category_id) or (
                cat_score >= 0.5
            )
            is_matched = bool(geo_eval["is_matched"] and is_category_compatible)

            if not include_out_of_radius and not is_matched:
                continue

            cand_cat = categories_map.get(cand.category_id) if cand.category_id else None
            cand_is_card = is_card_post_context(
                cand.title,
                cand.description,
                cand_cat.name if cand_cat else None,
                cand_cat.name_vi if cand_cat else None,
            )
            cand_imgs = images_by_post.get(cand.id, [])
            cand_img_urls = [
                u
                for u in (
                    resolve_public_image_url(img, is_card_post=cand_is_card) for img in cand_imgs
                )
                if u
            ]
            cand_route = _serialize_route_points(cand)

            matches.append(
                {
                    "distance_meters": geo_eval["distance_meters"],
                    "radius_meters": geo_eval["radius_meters"],
                    "is_location_matched": geo_eval["is_matched"],
                    "is_category_compatible": is_category_compatible,
                    "is_matched": is_matched,
                    "location_score": round(float(geo_eval["location_score"] or 0.0), 4),
                    "category_score": round(float(cat_score), 4),
                    "candidate_post": {
                        "id": str(cand.id),
                        "title": cand.title,
                        "description": cand.description,
                        "post_type": cand.post_type,
                        "category_id": str(cand.category_id) if cand.category_id else None,
                        "category_name": (cand_cat.name_vi or cand_cat.name) if cand_cat else None,
                        "location_name": cand.location_name,
                        "address_text": cand.location_name,
                        "latitude": float(cand.latitude) if cand.latitude is not None else None,
                        "longitude": float(cand.longitude) if cand.longitude is not None else None,
                        "radius_meters": float(cand.radius_meters or DEFAULT_ROUTE_RADIUS_METERS),
                        "route_points": cand_route,
                        "primary_image_url": cand_img_urls[0] if cand_img_urls else None,
                        "event_time": cand.event_time,
                        "created_at": cand.created_at,
                    },
                }
            )

        matches.sort(
            key=lambda item: (
                0 if item["is_matched"] else 1,
                item["distance_meters"],
                -item["category_score"],
            )
        )

        src_is_card = is_card_post_context(
            post.title,
            post.description,
            src_cat.name if src_cat else None,
            src_cat.name_vi if src_cat else None,
        )
        src_img_urls = [
            u
            for u in (resolve_public_image_url(img, is_card_post=src_is_card) for img in src_imgs)
            if u
        ]

        return {
            "post": {
                "id": str(post.id),
                "title": post.title,
                "description": post.description,
                "post_type": post.post_type,
                "category_id": str(post.category_id) if post.category_id else None,
                "category_name": (src_cat.name_vi or src_cat.name) if src_cat else None,
                "location_name": post.location_name,
                "address_text": post.location_name,
                "latitude": float(post.latitude) if post.latitude is not None else None,
                "longitude": float(post.longitude) if post.longitude is not None else None,
                "radius_meters": float(post.radius_meters or DEFAULT_ROUTE_RADIUS_METERS),
                "route_points": src_route_pts,
                "primary_image_url": src_img_urls[0] if src_img_urls else None,
                "event_time": post.event_time,
                "created_at": post.created_at,
            },
            "total_matches": len(matches),
            "matches": matches,
        }


post_service = PostService()
