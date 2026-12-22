"""One place for price rules, so the catalog, cart and orders always agree.

- A variant's regular price is its price_override, or else the product's base_price.
- While a sale is running, every variant gets the same percentage off as the
  product (sale_price / base_price), so "% off" means the same thing everywhere.
- A sale runs when sale_price is set and now is inside [sale_start, sale_end).
  A missing start or end means "no limit on that side".
"""

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, case, or_

from app.models import Product, ProductVariant
from app.utils import time as clock

CENT = Decimal("0.01")


def utc_now() -> datetime:
    """Naive UTC, matching how DATETIME columns are stored (see app.utils.time)."""
    return clock.utc_now()


def sale_active(product: Product, now: datetime) -> bool:
    return (
        product.sale_price is not None
        and (product.sale_start is None or product.sale_start <= now)
        and (product.sale_end is None or now < product.sale_end)
    )


def regular_price(product: Product, variant: ProductVariant | None = None) -> Decimal:
    if variant is not None and variant.price_override is not None:
        return variant.price_override
    return product.base_price


def current_price(product: Product, variant: ProductVariant | None, now: datetime) -> Decimal:
    regular = regular_price(product, variant)
    if not sale_active(product, now):
        return regular
    assert product.sale_price is not None  # sale_active checked it
    if variant is None or variant.price_override is None:
        return product.sale_price
    ratio = product.sale_price / product.base_price
    return (regular * ratio).quantize(CENT, rounding=ROUND_HALF_UP)


def discount_percent(regular: Decimal, current: Decimal) -> int:
    if current >= regular:
        return 0
    return int(((regular - current) / regular * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def current_price_sql(now: datetime):
    """The product-level price as a SQL expression, for filtering and sorting lists."""
    on_sale = and_(
        Product.sale_price.is_not(None),
        or_(Product.sale_start.is_(None), Product.sale_start <= now),
        or_(Product.sale_end.is_(None), Product.sale_end > now),
    )
    return case((on_sale, Product.sale_price), else_=Product.base_price)
