import uuid
from datetime import datetime

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.infrastructure.storage.minio import minio_storage
from app.models.enums import PostTypeEnum
from app.models.post import Post
from app.repositories.post_repo import post_repo


class PostService:
    @staticmethod
    def create_post(
        db: Session,
        post_type: PostTypeEnum,
        title: str,
        category_id: uuid.UUID,
        files: list[UploadFile],
        description: str | None = None,
        location_name: str | None = None,
        event_time: datetime | None = None,
    ) -> Post:

        try:
            with db.begin_nested():
                post_in = {
                    "post_type": post_type,
                    "title": title,
                    "category_id": category_id,
                    "description": description,
                    "location_name": location_name,
                    "event_time": event_time,
                }

                images_in = []
                for index, file in enumerate(files):
                    content = file.file
                    content_type = file.content_type
                    filename = file.filename

                    # Upload to MinIO
                    saved_filename = minio_storage.upload_file(content, filename, content_type)
                    file_url = minio_storage.get_file_url(saved_filename)

                    images_in.append(
                        {
                            "original_url": file_url,
                            "display_order": index,
                            "is_primary": (index == 0),
                        }
                    )

                new_post = post_repo.create_post_with_images(
                    db, post_in=post_in, images_in=images_in
                )

            db.commit()
            db.refresh(new_post)
            return new_post

        except Exception as e:
            db.rollback()
            raise e


post_service = PostService()
