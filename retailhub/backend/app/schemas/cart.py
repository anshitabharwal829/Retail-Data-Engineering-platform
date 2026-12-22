from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class AddItem(BaseModel):
    variant_id: int
    quantity: int = Field(default=1, ge=1, le=10)


class UpdateItem(BaseModel):
    quantity: int = Field(ge=1, le=10)


class ApplyCoupon(BaseModel):
    code: str = Field(min_length=1, max_length=40)


class CartItemOut(BaseModel):
    id: int
    variant_id: int
    product_slug: str
    product_name: str
    variant_name: str
    attributes: dict[str, Any]
    image_url: str | None
    quantity: int
    unit_price: Decimal
    price_when_added: Decimal
    line_total: Decimal
    stock_quantity: int
    problem: str | None


class Totals(BaseModel):
    subtotal: Decimal
    discount: Decimal
    tax: Decimal
    shipping: Decimal
    total: Decimal
    free_shipping_remaining: Decimal


class CartOut(BaseModel):
    items: list[CartItemOut]
    item_count: int
    coupon_code: str | None
    coupon_error: str | None
    totals: Totals
    can_checkout: bool
