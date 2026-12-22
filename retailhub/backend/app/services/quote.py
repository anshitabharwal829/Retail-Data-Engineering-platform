"""Turns cart lines plus an optional coupon into exact money amounts.

Used for the cart page and again at checkout, so both always agree.

- Prices include 18% GST. tax_amount reports the GST inside each line; it is
  not added on top.
- A coupon discount is spread over the eligible lines in proportion to their
  value. The last eligible line takes the rounding remainder, so line totals
  always add up to the order exactly.
- Shipping is free from SHIPPING_FREE_FROM (after discount), else SHIPPING_FEE.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from app.models import Category, Coupon, DiscountType, Product, ProductVariant
from app.services import pricing

CENT = Decimal("0.01")
GST_RATE = Decimal("0.18")
SHIPPING_FEE = Decimal("49.00")
SHIPPING_FREE_FROM = Decimal("499.00")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Line:
    variant: ProductVariant
    product: Product
    quantity: int
    unit_price: Decimal = Decimal("0.00")
    subtotal: Decimal = Decimal("0.00")
    discount: Decimal = Decimal("0.00")
    tax: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")
    eligible: bool = False

    def per_unit(self, amount: Decimal) -> Decimal:
        return money(amount / self.quantity)


@dataclass
class Quote:
    lines: list[Line]
    subtotal: Decimal = Decimal("0.00")
    discount: Decimal = Decimal("0.00")
    tax: Decimal = Decimal("0.00")
    shipping: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")
    coupon: Coupon | None = None
    coupon_error: str | None = None
    notes: list[str] = field(default_factory=list)


def coupon_problem(coupon: Coupon, subtotal: Decimal, now: datetime) -> str | None:
    """Rules that do not need the database. Usage limits are checked by the caller."""
    if not coupon.is_active:
        return "This coupon is no longer available."
    if coupon.valid_from and now < coupon.valid_from:
        return "This coupon is not active yet."
    if coupon.valid_until and now >= coupon.valid_until:
        return "This coupon has expired."
    if coupon.usage_limit is not None and coupon.used_count >= coupon.usage_limit:
        return "This coupon has been fully used."
    if coupon.min_order_amount and subtotal < coupon.min_order_amount:
        return f"Add items worth ₹{coupon.min_order_amount - subtotal:,.2f} more to use this coupon."
    return None


def _eligible(coupon: Coupon, product: Product, category_parents: dict[int, int | None]) -> bool:
    if not coupon.applicable_categories and not coupon.applicable_products:
        return True
    if coupon.applicable_products and product.id in coupon.applicable_products:
        return True
    category_id: int | None = product.category_id
    while category_id is not None:  # a coupon for "Books" also covers "Books > Fiction"
        if coupon.applicable_categories and category_id in coupon.applicable_categories:
            return True
        category_id = category_parents.get(category_id)
    return False


def build_quote(
    lines: list[Line],
    coupon: Coupon | None,
    categories: list[Category],
    now: datetime,
    extra_coupon_problem: str | None = None,
) -> Quote:
    quote = Quote(lines=lines)
    for line in lines:
        line.unit_price = pricing.current_price(line.product, line.variant, now)
        line.subtotal = line.unit_price * line.quantity
    quote.subtotal = sum((line.subtotal for line in lines), Decimal("0.00"))

    discount = Decimal("0.00")
    if coupon is not None:
        quote.coupon = coupon
        parents = {c.id: c.parent_id for c in categories}
        eligible = [line for line in lines if _eligible(coupon, line.product, parents)]
        eligible_total = sum((line.subtotal for line in eligible), Decimal("0.00"))
        problem = extra_coupon_problem or coupon_problem(coupon, quote.subtotal, now)
        if problem is None and not eligible:
            problem = "No items in your cart qualify for this coupon."
        if problem:
            quote.coupon_error = problem
        else:
            if coupon.discount_type == DiscountType.PERCENTAGE:
                discount = money(eligible_total * coupon.discount_value / 100)
            else:
                discount = coupon.discount_value
            if coupon.max_discount_amount is not None:
                discount = min(discount, coupon.max_discount_amount)
            discount = min(discount, eligible_total)
            remaining = discount
            for i, line in enumerate(eligible):
                share = remaining if i == len(eligible) - 1 else money(discount * line.subtotal / eligible_total)
                line.discount, line.eligible = share, True
                remaining -= share

    for line in lines:
        line.total = line.subtotal - line.discount
        line.tax = money(line.total * GST_RATE / (1 + GST_RATE))
    quote.discount = discount
    quote.tax = sum((line.tax for line in lines), Decimal("0.00"))
    after_discount = quote.subtotal - discount
    quote.shipping = Decimal("0.00") if not lines or after_discount >= SHIPPING_FREE_FROM else SHIPPING_FEE
    quote.total = after_discount + quote.shipping
    return quote
