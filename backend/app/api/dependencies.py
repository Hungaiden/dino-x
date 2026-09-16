from collections.abc import Generator

from app.core.database import SessionLocal


def get_db() -> Generator:
    """Dependency to yield database session."""
    try:
        db = SessionLocal()
        yield db
    finally:
        db.close()
