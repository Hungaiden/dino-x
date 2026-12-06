import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api import dependencies
from app.models.enums import MatchStatusEnum
from app.models.user import User
from app.schemas.matching import (
    MatchConfirmRequest,
    MatchConfirmResponse,
    MatchResolveResponse,
    MatchStatsResponse,
    MatchStatusUpdateRequest,
    MyMatchesResponse,
    PostMatchesResponse,
)
from app.services.evaluation_service import evaluation_service
from app.services.matching_service import (
    DEFAULT_DB_MIN_SCORE,
    DEFAULT_PRODUCTION_ALGORITHM,
    DEFAULT_UI_MIN_SCORE,
    matching_service,
)

router = APIRouter()


@router.get("/evaluate")
def evaluate_matching_ground_truths(
    algorithm: str = Query(
        "greedy_bipartite_bonus",
        description="Thuật toán ghép đa ảnh Nhóm A để xem chi tiết từng cặp",
    ),
    combo: str = Query(
        "full_model",
        description="Tổ hợp tín hiệu ghép cặp Nhóm B (img_only | img_cat | img_loc | img_time | img_cat_loc | img_cat_time | img_loc_time | full_model)",
    ),
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Đánh giá định lượng 5 thuật toán ghép đa ảnh (Nhóm A) × 8 tổ hợp tín hiệu (Nhóm B) trên bảng ground_truths (Chỉ Admin)."""
    try:
        return evaluation_service.evaluate_ground_truths(
            db, active_algorithm=algorithm, active_combo=combo
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Lỗi khi chạy đánh giá ground_truths: {exc!s}"
        ) from exc


@router.get("/stats", response_model=MatchStatsResponse)
def get_matching_stats(
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Thống kê tổng số kết quả matching theo trạng thái (Chỉ Admin)."""
    return matching_service.get_stats(db)


@router.get("/my-matches", response_model=MyMatchesResponse)
def get_my_matches(
    match_status: MatchStatusEnum | None = Query(
        None, alias="status", description="Lọc theo trạng thái: pending | confirmed | rejected"
    ),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy toàn bộ gợi ý ghép cặp liên quan tới các bài đăng của người dùng hiện đang đăng nhập."""
    return matching_service.get_my_matches(db, current_user, status=match_status, limit=limit)


@router.post("/post/{post_id}")
def trigger_post_matching(
    post_id: uuid.UUID,
    top_k: int = Query(10, ge=1, le=50, description="Số lượng kết quả ghép cặp tối đa"),
    min_score: float = Query(
        DEFAULT_DB_MIN_SCORE,
        ge=0.0,
        le=1.0,
        description="Ngưỡng điểm lưu DB tối thiểu (mặc định 0.45)",
    ),
    algorithm: str = Query(
        DEFAULT_PRODUCTION_ALGORITHM,
        description="Thuật toán ghép đa ảnh Nhóm A (mặc định: greedy_bipartite)",
    ),
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Kích hoạt chấm điểm Full Model (greedy_bipartite + 55/25/12/8 + Semantic Gate + Card OCR) cho bài Báo mất của chính bạn."""
    try:
        matching_service.assert_can_trigger_post_matching(db, post_id, current_user)
        return matching_service.match_post(
            db, post_id, top_k=top_k, min_score=min_score, algorithm=algorithm
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi khi chạy matching: {exc!s}") from exc


@router.post("/backfill")
def backfill_matching(
    limit_posts: int = Query(200, ge=1, le=500, description="Số bài đăng tối đa xử lý"),
    top_k: int = Query(10, ge=1, le=50, description="Số lượng gợi ý tối đa cho mỗi bài"),
    min_score: float = Query(
        DEFAULT_DB_MIN_SCORE,
        ge=0.0,
        le=1.0,
        description="Ngưỡng điểm lưu DB tối thiểu (mặc định 0.45)",
    ),
    algorithm: str = Query(
        DEFAULT_PRODUCTION_ALGORITHM,
        description="Thuật toán ghép đa ảnh Nhóm A (mặc định: greedy_bipartite)",
    ),
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Chạy matching hàng loạt bằng Full Model (Chỉ Admin)."""
    return matching_service.backfill_matches(
        db, limit_posts=limit_posts, top_k=top_k, min_score=min_score, algorithm=algorithm
    )


@router.get("/post/{post_id}", response_model=PostMatchesResponse)
def get_matches_for_post(
    post_id: uuid.UUID,
    min_score: float = Query(
        DEFAULT_UI_MIN_SCORE,
        ge=0.0,
        le=1.0,
        description="Lọc theo điểm hiển thị tối thiểu (mặc định 0.55; cặp confirmed/claimed luôn hiển thị)",
    ),
    limit: int = Query(20, ge=1, le=100, description="Số lượng gợi ý trả về"),
    algorithm: str = Query(
        DEFAULT_PRODUCTION_ALGORITHM,
        description="Thuật toán ghép đa ảnh Nhóm A để xếp hạng & hiển thị",
    ),
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy danh sách gợi ý ghép cặp đầy đủ breakdown điểm; thông tin liên hệ chỉ mở khi cả 2 bên đã xác nhận."""
    try:
        return matching_service.get_post_matches(
            db,
            post_id,
            min_score=min_score,
            limit=limit,
            algorithm=algorithm,
            current_user=current_user,
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err


@router.post("/{match_id}/confirm", response_model=MatchConfirmResponse)
def confirm_match(
    match_id: uuid.UUID,
    payload: MatchConfirmRequest | None = None,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """
    Xác nhận khớp 2 chiều (Kiểu 2):
    Khi cả chủ bài Mất và chủ bài Nhặt cùng xác nhận, trạng thái chuyển `confirmed` và mở khóa SĐT/Email của nhau.
    """
    try:
        return matching_service.confirm_match(
            db,
            match_id,
            current_user=current_user,
            verification_note=payload.verification_note if payload else None,
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.post("/{match_id}/reject", response_model=MatchConfirmResponse)
def reject_match(
    match_id: uuid.UUID,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Từ chối gợi ý ghép cặp (đóng liên hệ nếu có, giữ nguyên 2 bài đăng ở trạng thái active)."""
    try:
        return matching_service.reject_match(db, match_id, current_user=current_user)
    except LookupError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.post("/{match_id}/resolve", response_model=MatchResolveResponse)
def resolve_match(
    match_id: uuid.UUID,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Hoàn tất trao trả đồ (chỉ thực hiện khi đã `confirmed`): đóng cả 2 bài sang `resolved` và ẩn gợi ý thừa."""
    try:
        return matching_service.resolve_match(db, match_id, current_user=current_user)
    except LookupError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.patch("/{match_id}/status", response_model=MatchConfirmResponse)
def update_match_status(
    match_id: uuid.UUID,
    payload: MatchStatusUpdateRequest,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Cập nhật trạng thái gợi ý ghép cặp (pending / confirmed / rejected) có kiểm tra quyền chủ bài đăng."""
    try:
        return matching_service.update_match_status(
            db,
            match_id,
            payload.status,
            current_user=current_user,
            verification_note=payload.verification_note,
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
