import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models.card_ocr_result import CardOCRResult
from app.repositories.base_repo import CRUDBase


class CardOCRRepository(CRUDBase[CardOCRResult]):
    def get_by_object_id(self, db: Session, object_id: uuid.UUID) -> CardOCRResult | None:
        return db.query(CardOCRResult).filter(CardOCRResult.object_id == object_id).first()

    def get_by_post_id(self, db: Session, post_id: uuid.UUID) -> list[CardOCRResult]:
        return db.query(CardOCRResult).filter(CardOCRResult.post_id == post_id).all()

    def get_by_post_ids(
        self, db: Session, post_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, list[CardOCRResult]]:
        if not post_ids:
            return {}
        rows = db.query(CardOCRResult).filter(CardOCRResult.post_id.in_(post_ids)).all()
        grouped: dict[uuid.UUID, list[CardOCRResult]] = {}
        for row in rows:
            grouped.setdefault(row.post_id, []).append(row)
        return grouped

    def upsert_ocr_result(
        self,
        db: Session,
        *,
        object_id: uuid.UUID,
        post_id: uuid.UUID,
        card_type: str,
        holder_name: str | None = None,
        holder_name_norm: str | None = None,
        card_number_masked: str | None = None,
        card_number_last4: str | None = None,
        card_number_hash: str | None = None,
        issuer_org: str | None = None,
        issuer_org_norm: str | None = None,
        birth_or_expiry: str | None = None,
        raw_ocr_text: str | None = None,
        ocr_confidence: float = 0.0,
        extracted_metadata: dict[str, Any] | None = None,
    ) -> CardOCRResult:
        """Tạo mới hoặc cập nhật kết quả OCR cho một detected_object (quan hệ 1-1)."""
        record = self.get_by_object_id(db, object_id)
        if record:
            record.post_id = post_id
            record.card_type = card_type
            record.holder_name = holder_name
            record.holder_name_norm = holder_name_norm
            record.card_number_masked = card_number_masked
            record.card_number_last4 = card_number_last4
            record.card_number_hash = card_number_hash
            record.issuer_org = issuer_org
            record.issuer_org_norm = issuer_org_norm
            record.birth_or_expiry = birth_or_expiry
            record.raw_ocr_text = raw_ocr_text
            record.ocr_confidence = ocr_confidence
            record.extracted_metadata = extracted_metadata
        else:
            record = CardOCRResult(
                object_id=object_id,
                post_id=post_id,
                card_type=card_type,
                holder_name=holder_name,
                holder_name_norm=holder_name_norm,
                card_number_masked=card_number_masked,
                card_number_last4=card_number_last4,
                card_number_hash=card_number_hash,
                issuer_org=issuer_org,
                issuer_org_norm=issuer_org_norm,
                birth_or_expiry=birth_or_expiry,
                raw_ocr_text=raw_ocr_text,
                ocr_confidence=ocr_confidence,
                extracted_metadata=extracted_metadata,
            )
            db.add(record)
        db.flush()
        return record

    def delete_by_object_id(self, db: Session, object_id: uuid.UUID) -> int:
        deleted_count = (
            db.query(CardOCRResult)
            .filter(CardOCRResult.object_id == object_id)
            .delete(synchronize_session=False)
        )
        db.flush()
        return deleted_count


card_ocr_repo = CardOCRRepository(CardOCRResult)
