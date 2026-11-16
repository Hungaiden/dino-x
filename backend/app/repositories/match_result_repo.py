import uuid

from sqlalchemy.orm import Session

from app.models.enums import MatchStatusEnum
from app.models.match_result import MatchResult
from app.repositories.base_repo import CRUDBase


class MatchResultRepository(CRUDBase[MatchResult]):
    def update_status(
        self,
        db: Session,
        match_id: uuid.UUID,
        status: MatchStatusEnum,
    ) -> MatchResult | None:
        record = self.get(db, match_id)
        if record is None:
            return None
        record.status = status
        db.flush()
        return record

    def get_stats(self, db: Session) -> dict[str, int]:
        total = db.query(MatchResult).count()
        pending = (
            db.query(MatchResult).filter(MatchResult.status == MatchStatusEnum.pending).count()
        )
        confirmed = (
            db.query(MatchResult).filter(MatchResult.status == MatchStatusEnum.confirmed).count()
        )
        rejected = (
            db.query(MatchResult).filter(MatchResult.status == MatchStatusEnum.rejected).count()
        )
        return {
            "total_matches": total,
            "pending": pending,
            "confirmed": confirmed,
            "rejected": rejected,
        }


match_result_repo = MatchResultRepository(MatchResult)
