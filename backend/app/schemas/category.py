from pydantic import UUID4, BaseModel, ConfigDict


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    name: str
    name_vi: str | None = None
    icon: str | None = None
