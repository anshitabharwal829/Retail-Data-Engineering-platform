import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Computed,
    Enum,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, enum_values


class CartStatus(enum.StrEnum):
    ACTIVE = "active"
    MERGED = "merged"
    CONVERTED = "converted"
    ABANDONED = "abandoned"


class Cart(TimestampMixin, Base):
    __tablename__ = "carts"
    __table_args__ = (
        # active_key is 1 for an active cart and NULL otherwise. MySQL allows many
        # NULLs in a unique index, so this means "at most one ACTIVE cart" per owner.
        UniqueConstraint("user_id", "active_key", name="uq_carts_one_active_per_user"),
        UniqueConstraint("session_id", "active_key", name="uq_carts_one_active_per_session"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    session_id: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[CartStatus] = mapped_column(
        Enum(CartStatus, values_callable=enum_values), server_default=CartStatus.ACTIVE.value
    )
    coupon_id: Mapped[int | None] = mapped_column(ForeignKey("coupons.id"))
    abandoned_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    active_key: Mapped[int | None] = mapped_column(
        Computed("(case when `status` = 'active' then 1 end)", persisted=True)
    )

    items: Mapped[list["CartItem"]] = relationship(order_by="CartItem.id", lazy="selectin")


class CartItem(TimestampMixin, Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        UniqueConstraint("cart_id", "variant_id", name="uq_cart_items_cart_variant"),
        CheckConstraint("quantity > 0", name="ck_cart_items_quantity_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cart_id: Mapped[int] = mapped_column(ForeignKey("carts.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variants.id"), index=True)
    quantity: Mapped[int]
    unit_price_snapshot: Mapped[Decimal] = mapped_column(Numeric(10, 2))
