from typing import Any

from sqlalchemy.orm import Session

from app.models.post import Post
from app.models.post_image import PostImage
from app.models.user import User
from app.repositories.base_repo import CRUDBase


def can_view_closed_post(post: Post, current_user: User | None) -> bool:
    """Return True if the caller (owner or admin) may inspect a closed/hidden post."""
    if current_user is None:
        return False
    if getattr(current_user, "role", "user") == "admin":
        return True
    return post.user_id is not None and post.user_id == current_user.id


def can_view_post_ocr(post: Post, current_user: User | None) -> bool:
    """Chỉ chủ bài đăng hoặc quản trị viên mới được xem thông tin OCR thẻ chi tiết (chống mạo nhận)."""
    return can_view_closed_post(post, current_user)


class PostRepository(CRUDBase[Post]):
    def create_post_with_images(
        self, db: Session, *, post_in: dict[str, Any], images_in: list[dict[str, Any]]
    ) -> Post:
        # Create Post
        db_post = self.model(**post_in)
        db.add(db_post)
        db.flush()  # Get post ID

        # Create Post Images
        for image_data in images_in:
            image_data["post_id"] = db_post.id
            db_image = PostImage(**image_data)
            db.add(db_image)

        return db_post


post_repo = PostRepository(Post)
