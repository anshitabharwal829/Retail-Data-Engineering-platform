from datetime import datetime, timedelta
from decimal import Decimal

from app.models import Product, ProductVariant
from app.services.pricing import current_price, discount_percent, regular_price, sale_active

NOW = datetime(2026, 12, 22, 12, 0)


def product(**sale):
    return Product(base_price=Decimal("1000.00"), **sale)


def test_no_sale():
    p = product()
    assert current_price(p, None, NOW) == Decimal("1000.00")
    assert not sale_active(p, NOW)


def test_running_sale_with_open_ends():
    p = product(sale_price=Decimal("800.00"))
    assert current_price(p, None, NOW) == Decimal("800.00")


def test_sale_window_is_start_inclusive_end_exclusive():
    p = product(sale_price=Decimal("800.00"), sale_start=NOW, sale_end=NOW + timedelta(days=1))
    assert sale_active(p, NOW)
    assert not sale_active(p, NOW + timedelta(days=1))
    assert not sale_active(p, NOW - timedelta(microseconds=1))


def test_variant_override_gets_the_same_percentage_off():
    p = product(sale_price=Decimal("800.00"))  # 20% off
    v = ProductVariant(price_override=Decimal("1499.00"))
    assert regular_price(p, v) == Decimal("1499.00")
    assert current_price(p, v, NOW) == Decimal("1199.20")


def test_discount_percent_rounds():
    assert discount_percent(Decimal("199"), Decimal("139")) == 30
    assert discount_percent(Decimal("100"), Decimal("100")) == 0
