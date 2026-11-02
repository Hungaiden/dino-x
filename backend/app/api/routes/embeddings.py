import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api import dependencies
from app.repositories.object_embedding_repo import object_embedding_repo
from app.services.embedding_service import embedding_service

router = APIRouter()


@router.get("/stats")
def get_embedding_stats(db: Session = Depends(dependencies.get_db)):
    """Thống kê số vật thể đã có / chưa có image embedding."""
    return embedding_service.get_stats(db)


@router.post("/generate/{object_id}")
def generate_embedding(
    object_id: uuid.UUID,
    force_recompute: bool = Query(False, description="Tính lại ngay cả khi đã có embedding"),
    db: Session = Depends(dependencies.get_db),
):
    """Sinh image embedding (CLIP ViT-B/32, 512 chiều) cho một detected_object."""
    try:
        return embedding_service.embed_by_object_id(db, object_id, force_recompute=force_recompute)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Không tìm thấy vật thể.") from err
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Lỗi khi sinh embedding: {e!s}") from e


@router.post("/backfill")
def backfill_embeddings(
    limit: int = Query(50, ge=1, le=500, description="Số vật thể tối đa xử lý trong một lần"),
    force_recompute: bool = Query(False, description="Tính lại cả các vật thể đã có embedding"),
    db: Session = Depends(dependencies.get_db),
):
    """Sinh embedding cho các detected_objects cũ chưa có vector."""
    return embedding_service.backfill_missing_embeddings(
        db, limit=limit, force_recompute=force_recompute
    )


@router.get("/object/{object_id}")
def get_object_embedding(
    object_id: uuid.UUID,
    include_vector: bool = Query(False, description="Trả về toàn bộ vector 512 chiều"),
    db: Session = Depends(dependencies.get_db),
):
    """Xem embedding của một detected_object."""
    record = object_embedding_repo.get_by_object_id(db, object_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Vật thể này chưa có embedding.")

    vector = (
        [float(x) for x in record.image_embedding] if record.image_embedding is not None else []
    )
    result = {
        "embedding_id": str(record.id),
        "object_id": str(record.object_id),
        "model_name": record.model_name,
        "dim": len(vector),
        "created_at": record.created_at,
        "preview": vector[:8],
    }
    if include_vector:
        result["vector"] = vector
    return result
