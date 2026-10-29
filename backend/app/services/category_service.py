from sqlalchemy.orm import Session

from app.models.category import Category
from app.repositories.category_repo import category_repo


class CategoryService:
    @staticmethod
    def get_all_categories(db: Session) -> list[Category]:
        return category_repo.get_multi(db)


category_service = CategoryService()
