from pydantic import BaseModel, UUID4
from typing import Optional

class CategoryResponse(BaseModel):
    id: UUID4
    name: str
    name_vi: Optional[str] = None
    icon: Optional[str] = None

    class Config:
        from_attributes = True
