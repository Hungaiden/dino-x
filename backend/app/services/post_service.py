import json
import uuid
from datetime import datetime
from typing import Any

from fastapi import UploadFile
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.ai.matching.scorer import (
    DEFAULT_ROUTE_RADIUS_METERS,
    MAX_ROUTE_POINTS,
    compute_category_score,
    evaluate_route_match,
)
from app.infrastructure.storage.minio import minio_storage
from app.models.category import Category
from app.models.enums import PostStatusEnum, PostTypeEnum
from app.models.post import Post
from app.models.post_image import PostImage
from app.repositories.post_repo import post_repo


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
    radius = (
        float(radius_meters)
        if radius_meters is not None and float(radius_meters) > 0
        else DEFAULT_ROUTE_RADIUS_METERS
    )

    parsed_points: list[dict[str, Any]] = []
    raw_list: list[Any] = []

    if isinstance(route_points, str) and route_points.strip():
        loaded = json.loads(route_points)
        if isinstance(loaded, list):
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
                pt_dict: dict[str, Any] = {
                    "order": int(item.get("order", idx + 1)),
                    "latitude": float(lat_val),
                    "longitude": float(lng_val),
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

    if latitude is not None and longitude is not None:
        rep_lat = float(latitude)
        rep_lng = float(longitude)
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
    ) -> Post:
        rep_lat, rep_lng, norm_radius, norm_route = normalize_location_payload(
            post_type,
            latitude=latitude,
            longitude=longitude,
            radius_meters=radius_meters,
            route_points=route_points,
        )

        try:
            with db.begin_nested():
                post_in = {
                    "post_type": post_type,
                    "title": title,
                    "category_id": category_id,
                    "description": description,
                    "location_name": location_name,
                    "latitude": rep_lat,
                    "longitude": rep_lng,
                    "radius_meters": norm_radius,
                    "route_points": norm_route,
                    "event_time": event_time,
                }

                images_in = []
                for index, file in enumerate(files):
                    content = file.file
                    content_type = file.content_type
                    filename = file.filename

                    # Upload to MinIO
                    saved_filename = minio_storage.upload_file(content, filename, content_type)
                    file_url = minio_storage.get_file_url(saved_filename)

                    images_in.append(
                        {
                            "original_url": file_url,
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
            raise e

    @staticmethod
    def update_post_location(
        db: Session,
        post_id: uuid.UUID,
        *,
        location_name: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_meters: float | None = None,
        route_points: str | list[Any] | None = None,
    ) -> Post:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")

        rep_lat, rep_lng, norm_radius, norm_route = normalize_location_payload(
            post.post_type,
            latitude=latitude,
            longitude=longitude,
            radius_meters=radius_meters if radius_meters is not None else post.radius_meters,
            route_points=route_points,
        )
        if location_name is not None:
            post.location_name = location_name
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
    ) -> list[dict[str, Any]]:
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

        posts = query.order_by(Post.created_at.desc()).all()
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
            primary_url = p_imgs[0].original_url if p_imgs else None
            route_pts = p.route_points or (
                [{"order": 1, "latitude": float(p.latitude), "longitude": float(p.longitude)}]
                if p.latitude is not None and p.longitude is not None
                else []
            )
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
                    "image_urls": [img.original_url for img in p_imgs if img.original_url],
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
    ) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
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

        src_route_pts = post.route_points or (
            [{"order": 1, "latitude": float(post.latitude), "longitude": float(post.longitude)}]
            if post.latitude is not None and post.longitude is not None
            else []
        )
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
            cand_imgs = images_by_post.get(cand.id, [])
            cand_route = cand.route_points or (
                [{"order": 1, "latitude": float(cand.latitude), "longitude": float(cand.longitude)}]
                if cand.latitude is not None and cand.longitude is not None
                else []
            )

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
                        "primary_image_url": cand_imgs[0].original_url if cand_imgs else None,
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
                "primary_image_url": src_imgs[0].original_url if src_imgs else None,
                "event_time": post.event_time,
                "created_at": post.created_at,
            },
            "total_matches": len(matches),
            "matches": matches,
        }


post_service = PostService()
