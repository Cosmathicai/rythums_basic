from sqlalchemy import Column, Integer, String, Boolean
from database import Base


class Item(Base):
    __tablename__ = "items"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True, nullable=False)
    description = Column(String, default="")
    price = Column(Integer, default=0)
    is_available = Column(Boolean, default=True)
