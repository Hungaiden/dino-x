from typing import Generator
from app.db.session import SessionLocal

def get_db() -> Generator:
    """Dependency to yield database session."""
    try:
        db = SessionLocal()
        yield db
    finally:
        db.close()
