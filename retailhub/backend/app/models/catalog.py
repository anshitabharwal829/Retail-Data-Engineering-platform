import enum
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    false,
    text,
    true,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

Money = Numeric(10, 2)  # never FLOAT for money


class ChangeType(enum.StrEnum):
    RESTOCK = "restock"
    SALE = "sale"
    ADJUSTMENT = "adjustment"
    RETURN = "return"


class ReferenceType(enum.StrEnum):
    ORDER = "order"
    MANUAL = "manual"
    SYSTEM = "system"


def _values(enum_class):
    return [member.value for member in enum_class]


class Category(TimestampMixin, Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(500))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), index=True)
    display_order: Mapped[int] = mapped_column(server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(server_default=true())


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("base_price > 0", name="ck_products_base_price_positive"),
        CheckConstraint(
            "sale_price IS NULL OR (sale_price >= 0 AND sale_price < base_price)",
            name="ck_products_sale_below_base",
        ),
        Index("ix_products_active_created", "is_active", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    seller_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(280), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    short_description: Mapped[str | None] = mapped_column(String(500))
    base_price: Mapped[Decimal] = mapped_column(Money)
    sale_price: Mapped[Decimal | None] = mapped_column(Money)
    sale_start: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    sale_end: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    weight_grams: Mapped[int | None]
    brand: Mapped[str | None] = mapped_column(String(100), index=True)
    tags: Mapped[list[str] | None] = mapped_column(JSON)
    is_active: Mapped[bool] = mapped_column(server_default=true())
    is_featured: Mapped[bool] = mapped_column(server_default=false())
    # Kept in step with visible reviews by services.reviews.refresh_rating (same transaction)
    rating_average: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    rating_count: Mapped[int] = mapped_column(server_default=text("0"))

    category: Mapped[Category] = relationship(lazy="joined")
    images: Mapped[list["ProductImage"]] = relationship(
        order_by="(ProductImage.is_primary.desc(), ProductImage.display_order)", lazy="selectin"
    )
    variants: Mapped[list["ProductVariant"]] = relationship(
        order_by="ProductVariant.id", lazy="selectin"
    )


class ProductImage(TimestampMixin, Base):
    __tablename__ = "product_images"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    image_url: Mapped[str] = mapped_column(String(500))
    alt_text: Mapped[str | None] = mapped_column(String(255))
    display_order: Mapped[int] = mapped_column(server_default=text("0"))
    is_primary: Mapped[bool] = mapped_column(server_default=false())


class ProductVariant(TimestampMixin, Base):
    __tablename__ = "product_variants"
    __table_args__ = (
        CheckConstraint("stock_quantity >= 0", name="ck_product_variants_stock_not_negative"),
        CheckConstraint(
            "price_override IS NULL OR price_override > 0",
            name="ck_product_variants_override_positive",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON)
    price_override: Mapped[Decimal | None] = mapped_column(Money)
    # Change only through services.inventory.adjust_stock, which also writes inventory_logs
    stock_quantity: Mapped[int] = mapped_column(server_default=text("0"))
    low_stock_threshold: Mapped[int] = mapped_column(server_default=text("10"))
    is_active: Mapped[bool] = mapped_column(server_default=true())


class InventoryLog(Base):
    """Append-only: one row per stock movement, so it has no updated_at."""

    __tablename__ = "inventory_logs"
    __table_args__ = (Index("ix_inventory_logs_variant_created", "variant_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variants.id"))
    change_type: Mapped[ChangeType] = mapped_column(Enum(ChangeType, values_callable=_values))
    quantity_change: Mapped[int] = mapped_column(Integer)
    previous_quantity: Mapped[int]
    new_quantity: Mapped[int]
    reference_type: Mapped[ReferenceType] = mapped_column(
        Enum(ReferenceType, values_callable=_values)
    )
    reference_id: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=6), server_default=text("CURRENT_TIMESTAMP(6)"), index=True
    )
