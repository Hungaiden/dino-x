
from pydantic import UUID4, BaseModel


class CategoryResponse(BaseModel):
    id: UUID4
    name: str
    name_vi: str | None = None
    icon: str | None = None

    class Config:
        from_attributes = True
