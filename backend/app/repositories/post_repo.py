from typing import Any

from sqlalchemy.orm import Session

from app.models.post import Post
from app.models.post_image import PostImage
from app.repositories.base_repo import CRUDBase


class PostRepository(CRUDBase[Post]):
    def create_post_with_images(
        self, db: Session, *, post_in: dict[str, Any], images_in: list[dict[str, Any]]
    ) -> Post:
        # Create Post
        db_post = self.model(**post_in)
        db.add(db_post)
        db.flush() # Get post ID
        
        # Create Post Images
        for image_data in images_in:
            image_data["post_id"] = db_post.id
            db_image = PostImage(**image_data)
            db.add(db_image)
            
        return db_post

post_repo = PostRepository(Post)
