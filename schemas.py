from pydantic import BaseModel, ConfigDict


class ItemBase(BaseModel):
    name: str
    description: str | None = ""
    price: int | None = 0
    is_available: bool | None = True


class ItemCreate(ItemBase):
    pass


class ItemUpdate(ItemBase):
    name: str | None = None


class ItemResponse(ItemBase):
    id: int

    model_config = ConfigDict(from_attributes=True)
