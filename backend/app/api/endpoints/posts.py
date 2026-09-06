from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime
import uuid

from app.api import deps
from app.models.post import Post
from app.models.post_image import PostImage
from app.models.enums import PostTypeEnum
from app.schemas.post import PostResponse
from app.storage.minio_storage import minio_storage

router = APIRouter()

@router.post("/", response_model=PostResponse)
def create_post(
    post_type: PostTypeEnum = Form(...),
    title: str = Form(...),
    category_id: uuid.UUID = Form(...),
    description: Optional[str] = Form(None),
    location_name: Optional[str] = Form(None),
    event_time: Optional[datetime] = Form(None),
    files: List[UploadFile] = File(...),
    db: Session = Depends(deps.get_db)
):
    """Tạo bài viết mới cùng với upload ảnh lên MinIO."""
    if not files:
        raise HTTPException(status_code=400, detail="Vui lòng tải lên ít nhất 1 ảnh.")
    
    # 1. Bắt đầu Transaction
    try:
        with db.begin_nested():
            # Tạo record bài đăng (Gắn user_id = None tạm thời)
            new_post = Post(
                post_type=post_type,
                title=title,
                category_id=category_id,
                description=description,
                location_name=location_name,
                event_time=event_time,
            )
            db.add(new_post)
            db.flush() # Để lấy new_post.id
            
            # 2. Xử lý ảnh: Tải lên MinIO và lưu vào DB
            for index, file in enumerate(files):
                # Đọc file ra bytes
                content = file.file
                content_type = file.content_type
                filename = file.filename
                
                # Gọi MinIO tải lên
                saved_filename = minio_storage.upload_file(content, filename, content_type)
                file_url = minio_storage.get_file_url(saved_filename)
                
                # Lưu vào DB
                new_image = PostImage(
                    post_id=new_post.id,
                    original_url=file_url,
                    display_order=index,
                    is_primary=(index == 0) # Ảnh đầu tiên luôn là ảnh chính
                )
                db.add(new_image)
        
        # 3. Commit dữ liệu (nếu không có Exception nào xảy ra)
        db.commit()
        db.refresh(new_post)
        return new_post
        
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Lỗi khi lưu dữ liệu: {str(e)}")
