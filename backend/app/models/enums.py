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
