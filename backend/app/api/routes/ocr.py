import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api import dependencies
from app.core.upload_validation import read_and_validate_image
from app.models.user import User
from app.schemas.ocr import (
    CardOCRExtractResponse,
    CardOCRRecordResponse,
    CardOCRUpdateRequest,
    OCRBackfillResponse,
    OCRBlurBackfillResponse,
    PostCardOCRListResponse,
)
from app.services.ocr_service import ocr_service

router = APIRouter()


@router.post("/extract-card", response_model=CardOCRExtractResponse)
async def extract_card_ocr(
    file: UploadFile = File(..., description="Ảnh thẻ CCCD, Thẻ sinh viên hoặc Thẻ ngân hàng"),
    title: str | None = Form(None, description="Tiêu đề bài đăng (tùy chọn để hỗ trợ phân loại)"),
    description: str | None = Form(None, description="Mô tả bài đăng (tùy chọn)"),
    _current_user: User = Depends(dependencies.get_current_user),
):
    """
    Đọc OCR trực tiếp trên ảnh thẻ tải lên (CCCD, Thẻ sinh viên, Thẻ ngân hàng, GPLX),
    trả về dữ liệu có cấu trúc đã che PII để test hoặc auto-fill form đăng bài.
    """
    try:
        validated = await read_and_validate_image(file)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    try:
        parsed = await run_in_threadpool(
            ocr_service.extract_card_from_bytes,
            validated.data,
            post_title=title,
            post_description=description,
        )
    except Exception as err:
        raise HTTPException(status_code=422, detail=f"Không thể đọc ảnh thẻ: {err!s}") from err

    quality = ocr_service.evaluate_card_ocr_quality(parsed)

    return CardOCRExtractResponse(
        card_type=parsed.card_type,
        holder_name=parsed.holder_name,
        holder_name_norm=parsed.holder_name_norm,
        card_number_masked=parsed.card_number_masked,
        card_number_last4=parsed.card_number_last4,
        issuer_org=parsed.issuer_org,
        issuer_org_norm=parsed.issuer_org_norm,
        birth_or_expiry=parsed.birth_or_expiry,
        raw_ocr_text=parsed.raw_ocr_text,
        ocr_confidence=parsed.ocr_confidence,
        auto_description=parsed.auto_description,
        extracted_metadata=parsed.extracted_metadata,
        is_quality_valid=bool(quality["is_valid"]),
        quality_reason_code=quality["reason_code"],
        quality_message=quality["message"],
    )


@router.get("/posts/{post_id}", response_model=PostCardOCRListResponse)
def get_post_card_ocr(
    post_id: uuid.UUID,
    current_user: User | None = Depends(dependencies.get_optional_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy toàn bộ kết quả OCR thẻ (chỉ chủ bài đăng hoặc Admin)."""
    try:
        return ocr_service.get_post_ocr_results(db, post_id, current_user=current_user)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bài đăng.") from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err


@router.patch("/posts/{post_id}/records/{ocr_id}", response_model=CardOCRRecordResponse)
def update_post_card_ocr_record(
    post_id: uuid.UUID,
    ocr_id: uuid.UUID,
    payload: CardOCRUpdateRequest,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Chỉnh sửa thủ công thông tin thẻ OCR đã trích xuất (chỉ chủ bài đăng hoặc Admin)."""
    try:
        return ocr_service.update_card_ocr_record(
            db,
            post_id,
            ocr_id,
            payload,
            current_user=current_user,
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi OCR thẻ.") from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.post("/backfill", response_model=OCRBackfillResponse)
def backfill_card_ocr(
    limit: int = Query(50, ge=1, le=200, description="Số ảnh thẻ tối đa xử lý trong 1 lần"),
    force_recompute: bool = Query(False, description="Chạy lại OCR cả với các thẻ đã có kết quả"),
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Chạy OCR hàng loạt cho các bài đăng nhóm thẻ hiện có trong database (Chỉ Admin)."""
    return ocr_service.backfill_card_ocr(db, limit=limit, force_recompute=force_recompute)


@router.post("/backfill-blur", response_model=OCRBlurBackfillResponse)
def backfill_card_blur(
    limit: int = Query(100, ge=1, le=300, description="Số ảnh thẻ tối đa làm mờ trong 1 lần"),
    force_recompute: bool = Query(
        False, description="Tạo lại ảnh làm mờ kể cả khi đã có blurred_url"
    ),
    _admin: User = Depends(dependencies.get_current_admin),
    db: Session = Depends(dependencies.get_db),
):
    """Tạo và tải lên ảnh làm mờ (blurred_url) hàng loạt cho các bài đăng nhóm thẻ hiện có (Chỉ Admin)."""
    return ocr_service.backfill_card_blur(db, limit=limit, force_recompute=force_recompute)
