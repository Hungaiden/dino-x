from pydantic import UUID4, BaseModel, ConfigDict, Field


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    name: str
    name_vi: str | None = None
    icon: str | None = None


class CategoryCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    name_vi: str = Field(..., min_length=2, max_length=120)
    icon: str | None = Field(None, max_length=64)


class CategoryUpdateRequest(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=80)
    name_vi: str | None = Field(None, min_length=2, max_length=120)
    icon: str | None = Field(None, max_length=64)


class CategoryAdminItem(BaseModel):
    id: str
    name: str
    name_vi: str | None = None
    icon: str | None = None
    active_posts_count: int = 0
    total_posts_count: int = 0


class CategoryDeleteResponse(BaseModel):
    deleted: bool = True
    category_id: str
