from datetime import datetime
from decimal import Decimal

from app.schemas.common import UTCDateTime
from pydantic import BaseModel, Field, model_validator

from app.models import OrderStatus, PaymentMethod, PaymentStatus
from app.schemas.account import AddressOut
from app.services.payments import normalise_card


class PlaceOrder(BaseModel):
    shipping_address_id: int
    billing_address_id: int | None = None
    payment_method: PaymentMethod
    card_number: str | None = Field(default=None, max_length=30)
    notes: str | None = Field(default=None, max_length=500)
    expected_total: Decimal = Field(ge=0, max_digits=10, decimal_places=2)

    @model_validator(mode="after")
    def _card(self):
        if self.payment_method == PaymentMethod.CARD_MOCK:
            number = normalise_card(self.card_number or "")
            if number is None:
                raise ValueError("enter a valid card number")
            self.card_number = number
        else:
            self.card_number = None  # never keep card data we do not need
        return self


class OrderItemOut(BaseModel):
    variant_id: int
    product_slug: str | None
    image_url: str | None
    product_name: str
    variant_name: str
    quantity: int
    unit_price: Decimal
    discount_per_unit: Decimal
    tax_per_unit: Decimal
    line_total: Decimal


class StatusChange(BaseModel):
    from_status: OrderStatus | None
    to_status: OrderStatus
    notes: str | None
    created_at: UTCDateTime


class OrderOut(BaseModel):
    order_number: str
    status: OrderStatus
    payment_method: PaymentMethod
    payment_status: PaymentStatus
    subtotal: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    shipping_amount: Decimal
    total_amount: Decimal
    currency: str
    coupon_code: str | None
    cancel_reason: str | None
    notes: str | None
    created_at: UTCDateTime
    items: list[OrderItemOut]
    history: list[StatusChange]
    shipping_address: AddressOut
    billing_address: AddressOut
    can_cancel: bool = False
    can_return: bool = False


class OrderSummary(BaseModel):
    order_number: str
    status: OrderStatus
    payment_status: PaymentStatus
    total_amount: Decimal
    item_count: int
    first_item: str
    created_at: UTCDateTime


class OrderList(BaseModel):
    items: list[OrderSummary]
    total: int


class CancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=255)


class ReturnRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=255)


class Customer(BaseModel):
    id: int
    email: str
    name: str


class AdminOrderOut(OrderOut):
    customer: Customer
    allowed_next: list[OrderStatus]


class AdminOrderRow(BaseModel):
    order_number: str
    customer_email: str
    customer_name: str
    status: OrderStatus
    payment_method: PaymentMethod
    payment_status: PaymentStatus
    total_amount: Decimal
    item_count: int
    created_at: UTCDateTime


class AdminOrderList(BaseModel):
    items: list[AdminOrderRow]
    total: int
    status_counts: dict[str, int]


class StatusUpdate(BaseModel):
    status: OrderStatus
    notes: str | None = Field(default=None, max_length=500)


class BulkStatusUpdate(StatusUpdate):
    order_numbers: list[str] = Field(min_length=1, max_length=100)


class BulkResult(BaseModel):
    order_number: str
    ok: bool
    error: str | None = None


class BulkResults(BaseModel):
    results: list[BulkResult]
