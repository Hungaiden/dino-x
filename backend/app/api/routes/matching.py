import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api import dependencies
from app.schemas.matching import (
    MatchStatsResponse,
    MatchStatusUpdateRequest,
    PostMatchesResponse,
)
from app.services.evaluation_service import evaluation_service
from app.services.matching_service import matching_service

router = APIRouter()


@router.get("/evaluate")
def evaluate_matching_ground_truths(db: Session = Depends(dependencies.get_db)):
    """Đánh giá định lượng mô hình Matching dựa trên bảng ground_truths (Top-K, MRR, NDCG, Ablation Study)."""
    try:
        return evaluation_service.evaluate_ground_truths(db)
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Lỗi khi chạy đánh giá ground_truths: {exc!s}"
        ) from exc


@router.get("/stats", response_model=MatchStatsResponse)
def get_matching_stats(db: Session = Depends(dependencies.get_db)):
    """Thống kê tổng số kết quả matching theo trạng thái."""
    return matching_service.get_stats(db)


@router.post("/post/{post_id}")
def trigger_post_matching(
    post_id: uuid.UUID,
    top_k: int = Query(10, ge=1, le=50, description="Số lượng kết quả ghép cặp tối đa"),
    min_score: float = Query(0.45, ge=0.0, le=1.0, description="Ngưỡng tổng điểm tối thiểu"),
    db: Session = Depends(dependencies.get_db),
):
    """Kích hoạt tìm kiếm & tính điểm matching (4 chỉ số) cho một bài đăng."""
    try:
        return matching_service.match_post(db, post_id, top_k=top_k, min_score=min_score)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi khi chạy matching: {exc!s}") from exc


@router.post("/backfill")
def backfill_matching(
    limit_posts: int = Query(50, ge=1, le=200, description="Số bài đăng tối đa xử lý"),
    top_k: int = Query(10, ge=1, le=50, description="Số lượng gợi ý tối đa cho mỗi vật thể"),
    min_score: float = Query(0.45, ge=0.0, le=1.0, description="Ngưỡng tổng điểm tối thiểu"),
    db: Session = Depends(dependencies.get_db),
):
    """Chạy matching hàng loạt cho các bài đăng đang active đã có vector embedding."""
    return matching_service.backfill_matches(
        db, limit_posts=limit_posts, top_k=top_k, min_score=min_score
    )


@router.get("/post/{post_id}", response_model=PostMatchesResponse)
def get_matches_for_post(
    post_id: uuid.UUID,
    min_score: float = Query(0.0, ge=0.0, le=1.0, description="Lọc theo điểm tổng tối thiểu"),
    limit: int = Query(20, ge=1, le=100, description="Số lượng gợi ý trả về"),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy danh sách gợi ý ghép cặp của một bài đăng (kèm chi tiết 4 chỉ số điểm)."""
    try:
        return matching_service.get_post_matches(db, post_id, min_score=min_score, limit=limit)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err


@router.patch("/{match_id}/status")
def update_match_status(
    match_id: uuid.UUID,
    payload: MatchStatusUpdateRequest,
    db: Session = Depends(dependencies.get_db),
):
    """Cập nhật trạng thái gợi ý ghép cặp (pending / confirmed / rejected)."""
    try:
        return matching_service.update_match_status(db, match_id, payload.status)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy kết quả ghép cặp.") from err
