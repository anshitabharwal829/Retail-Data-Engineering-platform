from datetime import datetime, timedelta
from decimal import Decimal

from app.models import Category, Coupon, DiscountType, Product, ProductVariant
from app.services.quote import Line, build_quote

NOW = datetime(2026, 12, 22, 12, 0)
BOOKS = Category(id=1, parent_id=None)
FICTION = Category(id=2, parent_id=1)
TOYS = Category(id=3, parent_id=None)
CATEGORIES = [BOOKS, FICTION, TOYS]


def line(pid, price, qty, category=TOYS):
    product = Product(id=pid, base_price=Decimal(price), category_id=category.id)
    return Line(variant=ProductVariant(price_override=None), product=product, quantity=qty)


def coupon(**kw):
    defaults = dict(code="X", discount_type=DiscountType.PERCENTAGE, discount_value=Decimal(10),
                    used_count=0, is_active=True)
    return Coupon(**(defaults | kw))


def test_no_coupon_small_order_pays_shipping():
    q = build_quote([line(1, "199.00", 2)], None, CATEGORIES, NOW)
    assert (q.subtotal, q.discount, q.shipping, q.total) == (Decimal("398.00"), 0, Decimal("49.00"), Decimal("447.00"))
    assert q.tax == Decimal("60.71")  # GST already inside the price: 398 * 18/118


def test_percentage_coupon_is_capped_and_split_exactly():
    lines = [line(1, "333.33", 1), line(2, "333.33", 1), line(3, "333.34", 1)]
    q = build_quote(lines, coupon(discount_value=Decimal(10), max_discount_amount=Decimal("50")), CATEGORIES, NOW)
    assert q.discount == Decimal("50.00")
    assert sum(item.discount for item in lines) == Decimal("50.00")
    assert sum(item.total for item in lines) + q.shipping == q.total == Decimal("950.00")


def test_category_coupon_covers_subcategories_only():
    novel, toy = line(1, "500.00", 1, FICTION), line(2, "500.00", 1, TOYS)
    q = build_quote([novel, toy], coupon(discount_value=Decimal(20), applicable_categories=[BOOKS.id]), CATEGORIES, NOW)
    assert (novel.discount, toy.discount, q.discount) == (Decimal("100.00"), 0, Decimal("100.00"))


def test_fixed_coupon_never_exceeds_eligible_value():
    q = build_quote([line(1, "80.00", 1)], coupon(discount_type=DiscountType.FIXED, discount_value=Decimal(100)), CATEGORIES, NOW)
    assert q.discount == Decimal("80.00")
    assert q.total == Decimal("49.00")


def test_coupon_problems_give_no_discount():
    cases = {
        "expired": coupon(valid_until=NOW - timedelta(seconds=1)),
        "not active yet": coupon(valid_from=NOW + timedelta(days=1)),
        "fully used": coupon(usage_limit=5, used_count=5),
        "more to use": coupon(min_order_amount=Decimal("1000")),
        "no longer available": coupon(is_active=False),
        "qualify": coupon(applicable_products=[999]),
    }
    for expected, c in cases.items():
        q = build_quote([line(1, "500.00", 1)], c, CATEGORIES, NOW)
        assert q.discount == 0 and expected in q.coupon_error, expected


def test_free_shipping_threshold_uses_price_after_discount():
    q = build_quote([line(1, "520.00", 1)], coupon(discount_type=DiscountType.FIXED, discount_value=Decimal(30)), CATEGORIES, NOW)
    assert q.shipping == Decimal("49.00") and q.total == Decimal("539.00")
