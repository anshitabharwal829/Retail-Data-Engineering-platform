# Import every model here so Alembic can see it
from app.models.base import Base
from app.models.catalog import (
    Category,
    ChangeType,
    InventoryLog,
    Product,
    ProductImage,
    ProductVariant,
    ReferenceType,
)
from app.models.user import User, UserRole

__all__ = [
    "Base",
    "Category",
    "ChangeType",
    "InventoryLog",
    "Product",
    "ProductImage",
    "ProductVariant",
    "ReferenceType",
    "User",
    "UserRole",
]
