import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    text,
    true,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, enum_values

Money = Numeric(10, 2)


def _created_at():
    return mapped_column(DATETIME(fsp=6), server_default=text("CURRENT_TIMESTAMP(6)"), index=True)


class DiscountType(enum.StrEnum):
    PERCENTAGE = "percentage"
    FIXED = "fixed"


class OrderStatus(enum.StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    RETURNED = "returned"
    REFUND_REQUESTED = "refund_requested"
    REFUNDED = "refunded"


class PaymentMethod(enum.StrEnum):
    COD = "cod"
    UPI = "upi"
    CARD_MOCK = "card_mock"
    WALLET_MOCK = "wallet_mock"


class PaymentStatus(enum.StrEnum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    REFUNDED = "refunded"


class Coupon(TimestampMixin, Base):
    __tablename__ = "coupons"
    __table_args__ = (
        CheckConstraint("discount_value > 0", name="ck_coupons_value_positive"),
        CheckConstraint(
            "discount_type <> 'percentage' OR discount_value <= 100",
            name="ck_coupons_percentage_max_100",
        ),
        CheckConstraint("used_count >= 0", name="ck_coupons_used_count_not_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)  # stored upper case
    description: Mapped[str | None] = mapped_column(String(255))
    discount_type: Mapped[DiscountType] = mapped_column(Enum(DiscountType, values_callable=enum_values))
    discount_value: Mapped[Decimal] = mapped_column(Money)
    min_order_amount: Mapped[Decimal | None] = mapped_column(Money)
    max_discount_amount: Mapped[Decimal | None] = mapped_column(Money)
    usage_limit: Mapped[int | None]
    used_count: Mapped[int] = mapped_column(server_default=text("0"))
    per_user_limit: Mapped[int | None]
    valid_from: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    valid_until: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    is_active: Mapped[bool] = mapped_column(server_default=true())
    applicable_categories: Mapped[list[int] | None] = mapped_column(JSON)
    applicable_products: Mapped[list[int] | None] = mapped_column(JSON)


class Order(TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        # A retried or double-clicked checkout finds the order it already made
        UniqueConstraint("user_id", "idempotency_key", name="uq_orders_user_idempotency_key"),
        Index("ix_orders_status_created", "status", "created_at"),
        CheckConstraint("total_amount >= 0", name="ck_orders_total_not_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(20), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    shipping_address_id: Mapped[int] = mapped_column(ForeignKey("addresses.id"))
    billing_address_id: Mapped[int] = mapped_column(ForeignKey("addresses.id"))
    status: Mapped[OrderStatus] = mapped_column(Enum(OrderStatus, values_callable=enum_values))
    subtotal: Mapped[Decimal] = mapped_column(Money)
    discount_amount: Mapped[Decimal] = mapped_column(Money)
    tax_amount: Mapped[Decimal] = mapped_column(Money)
    shipping_amount: Mapped[Decimal] = mapped_column(Money)
    total_amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    payment_method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod, values_callable=enum_values))
    payment_status: Mapped[PaymentStatus] = mapped_column(Enum(PaymentStatus, values_callable=enum_values))
    notes: Mapped[str | None] = mapped_column(String(500))
    idempotency_key: Mapped[str | None] = mapped_column(String(64))
    cancelled_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    cancel_reason: Mapped[str | None] = mapped_column(String(255))
    shipped_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    delivered_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    returned_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))

    items: Mapped[list["OrderItem"]] = relationship(order_by="OrderItem.id", lazy="selectin")
    history: Mapped[list["OrderStatusHistory"]] = relationship(
        order_by="OrderStatusHistory.id", lazy="selectin"
    )


class OrderItem(TimestampMixin, Base):
    """Order-line grain: one row per variant in an order."""

    __tablename__ = "order_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variants.id"), index=True)
    product_name_snapshot: Mapped[str] = mapped_column(String(255))
    variant_name_snapshot: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[int]
    unit_price: Mapped[Decimal] = mapped_column(Money)
    discount_per_unit: Mapped[Decimal] = mapped_column(Money)
    tax_per_unit: Mapped[Decimal] = mapped_column(Money)
    line_total: Mapped[Decimal] = mapped_column(Money)  # exact; per-unit fields are rounded


class OrderStatusHistory(Base):
    """Append-only: every status change, including the first."""

    __tablename__ = "order_status_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    from_status: Mapped[OrderStatus | None] = mapped_column(
        Enum(OrderStatus, values_callable=enum_values)
    )
    to_status: Mapped[OrderStatus] = mapped_column(Enum(OrderStatus, values_callable=enum_values))
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    notes: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = _created_at()


class CouponUsage(Base):
    __tablename__ = "coupon_usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    coupon_id: Mapped[int] = mapped_column(ForeignKey("coupons.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    discount_applied: Mapped[Decimal] = mapped_column(Money)
    created_at: Mapped[datetime] = _created_at()


class OrderSequence(Base):
    """Daily counter behind order numbers like RH-20261222-0001 (IST date)."""

    __tablename__ = "order_sequences"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    last_value: Mapped[int]


