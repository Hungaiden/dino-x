import enum


class PostTypeEnum(str, enum.Enum):
    lost = "lost"
    found = "found"


class PostStatusEnum(str, enum.Enum):
    active = "active"
    resolved = "resolved"
    closed = "closed"


class ProcessingStatusEnum(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class MatchStatusEnum(str, enum.Enum):
    pending = "pending"
    confirmed = "confirmed"
    rejected = "rejected"


class NotificationTypeEnum(str, enum.Enum):
    match_suggested = "match_suggested"
    claim_received = "claim_received"
    match_confirmed = "match_confirmed"
    claim_rejected = "claim_rejected"
    handover_resolved = "handover_resolved"
    claim_closed_by_other = "claim_closed_by_other"
    post_moderated = "post_moderated"
