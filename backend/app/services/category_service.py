import uuid
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.enums import PostStatusEnum
from app.models.post import Post


class CategoryAlreadyExistsError(Exception):
    """Raised when a category with the same slug/name already exists."""


class CategoryService:
    @staticmethod
    def get_all_categories(db: Session) -> list[Category]:
        return db.query(Category).order_by(Category.name.asc()).limit(500).all()

    @staticmethod
    def list_categories_with_counts(db: Session) -> list[dict[str, Any]]:
        categories = db.query(Category).order_by(Category.name.asc()).limit(500).all()
        total_rows = (
            db.query(Post.category_id, func.count(Post.id))
            .filter(Post.category_id.isnot(None))
            .group_by(Post.category_id)
            .all()
        )
        active_rows = (
            db.query(Post.category_id, func.count(Post.id))
            .filter(Post.category_id.isnot(None), Post.status == PostStatusEnum.active)
            .group_by(Post.category_id)
            .all()
        )
        total_map = {cid: int(cnt) for cid, cnt in total_rows}
        active_map = {cid: int(cnt) for cid, cnt in active_rows}

        return [
            {
                "id": str(cat.id),
                "name": cat.name,
                "name_vi": cat.name_vi,
                "icon": cat.icon,
                "active_posts_count": active_map.get(cat.id, 0),
                "total_posts_count": total_map.get(cat.id, 0),
            }
            for cat in categories
        ]

    @staticmethod
    def create_category(
        db: Session,
        *,
        name: str,
        name_vi: str,
        icon: str | None = None,
    ) -> Category:
        norm_name = name.strip().lower()
        existing = db.query(Category).filter(func.lower(Category.name) == norm_name).first()
        if existing is not None:
            raise CategoryAlreadyExistsError(f"Danh mục '{norm_name}' đã tồn tại.")

        cat = Category(name=norm_name, name_vi=name_vi.strip(), icon=icon.strip() if icon else None)
        db.add(cat)
        try:
            db.commit()
            db.refresh(cat)
        except IntegrityError as err:
            db.rollback()
            raise CategoryAlreadyExistsError(f"Danh mục '{norm_name}' đã tồn tại.") from err
        return cat

    @staticmethod
    def update_category(
        db: Session,
        category_id: uuid.UUID,
        *,
        name: str | None = None,
        name_vi: str | None = None,
        icon: str | None = None,
    ) -> Category:
        cat = db.query(Category).filter(Category.id == category_id).first()
        if cat is None:
            raise LookupError(f"Category {category_id} not found.")

        if name is not None:
            norm_name = name.strip().lower()
            dup = (
                db.query(Category)
                .filter(func.lower(Category.name) == norm_name, Category.id != category_id)
                .first()
            )
            if dup is not None:
                raise CategoryAlreadyExistsError(f"Danh mục '{norm_name}' đã tồn tại.")
            cat.name = norm_name
        if name_vi is not None:
            cat.name_vi = name_vi.strip()
        if icon is not None:
            cat.icon = icon.strip() or None

        try:
            db.commit()
            db.refresh(cat)
        except IntegrityError as err:
            db.rollback()
            raise CategoryAlreadyExistsError("Tên danh mục đã tồn tại.") from err
        return cat

    @staticmethod
    def delete_category(db: Session, category_id: uuid.UUID) -> bool:
        cat = db.query(Category).filter(Category.id == category_id).first()
        if cat is None:
            raise LookupError(f"Category {category_id} not found.")
        db.delete(cat)
        db.commit()
        return True


category_service = CategoryService()
