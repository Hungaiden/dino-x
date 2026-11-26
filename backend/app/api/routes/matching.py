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
def evaluate_matching_ground_truths(
    algorithm: str = Query(
        "greedy_bipartite",
        description="Thuật toán ghép đa ảnh Nhóm A (mặc định: greedy_bipartite được chọn từ Val-34)",
    ),
    combo: str = Query(
        "full_model",
        description="Tổ hợp tín hiệu ghép cặp Nhóm B (img_only | img_cat | img_loc | img_time | img_cat_loc | img_cat_time | img_loc_time | full_model)",
    ),
    split: str = Query(
        "all",
        description="Chế độ tách dữ liệu đánh giá (all | val_disjoint | test_disjoint | val_open | test_open)",
    ),
    db: Session = Depends(dependencies.get_db),
):
    """Đánh giá định lượng 5 thuật toán ghép đa ảnh (Nhóm A) × 8 tổ hợp tín hiệu (Nhóm B) trên bảng ground_truths."""
    try:
        return evaluation_service.evaluate_ground_truths(
            db, active_algorithm=algorithm, active_combo=combo, split_mode=split
        )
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
    min_score: float = Query(0.30, ge=0.0, le=1.0, description="Ngưỡng điểm ảnh tối thiểu"),
    algorithm: str = Query(
        "greedy_bipartite_bonus",
        description="Thuật toán ghép đa ảnh Nhóm A (max_cosine | mean_embedding | topk_average | greedy_bipartite | greedy_bipartite_bonus)",
    ),
    db: Session = Depends(dependencies.get_db),
):
    """Kích hoạt tìm kiếm & tính điểm ghép đa ảnh (Nhóm A) từ vector L2 CLIP cho một bài đăng."""
    try:
        return matching_service.match_post(
            db, post_id, top_k=top_k, min_score=min_score, algorithm=algorithm
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi khi chạy matching: {exc!s}") from exc


@router.post("/backfill")
def backfill_matching(
    limit_posts: int = Query(200, ge=1, le=500, description="Số bài đăng tối đa xử lý"),
    top_k: int = Query(10, ge=1, le=50, description="Số lượng gợi ý tối đa cho mỗi bài"),
    min_score: float = Query(0.30, ge=0.0, le=1.0, description="Ngưỡng điểm ảnh tối thiểu"),
    algorithm: str = Query(
        "greedy_bipartite_bonus",
        description="Thuật toán ghép đa ảnh Nhóm A",
    ),
    db: Session = Depends(dependencies.get_db),
):
    """Chạy matching hàng loạt bằng thuật toán ghép đa ảnh Nhóm A cho các bài đăng đã có vector L2 CLIP."""
    return matching_service.backfill_matches(
        db, limit_posts=limit_posts, top_k=top_k, min_score=min_score, algorithm=algorithm
    )


@router.get("/post/{post_id}", response_model=PostMatchesResponse)
def get_matches_for_post(
    post_id: uuid.UUID,
    min_score: float = Query(0.0, ge=0.0, le=1.0, description="Lọc theo điểm tối thiểu"),
    limit: int = Query(20, ge=1, le=100, description="Số lượng gợi ý trả về"),
    algorithm: str = Query(
        "greedy_bipartite_bonus",
        description="Thuật toán ghép đa ảnh Nhóm A để xếp hạng & hiển thị",
    ),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy danh sách gợi ý ghép cặp của một bài đăng kèm điểm của cả 5 thuật toán Nhóm A."""
    try:
        return matching_service.get_post_matches(
            db, post_id, min_score=min_score, limit=limit, algorithm=algorithm
        )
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
