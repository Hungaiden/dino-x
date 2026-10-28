from app.models.category import Category
from app.repositories.base_repo import CRUDBase


class CategoryRepository(CRUDBase[Category]):
    pass


category_repo = CategoryRepository(Category)
