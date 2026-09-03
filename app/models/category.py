from sqlalchemy import Column, BigInteger, String, Identity
from app.db.base_class import Base

class Category(Base):
    __tablename__ = "categories"

    id = Column(BigInteger, Identity(always=True), primary_key=True)
    name = Column(String, unique=True, nullable=False)
    name_vi = Column(String)
    icon = Column(String)
