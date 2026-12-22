"""Numbers for the admin dashboard and analytics pages, computed at query time.

Definitions used everywhere here:
- Days are IST calendar days.
- Revenue = total_amount of orders that were not cancelled or refunded, by the
  day the order was placed.
- An order "counts" (for units sold, top products) under the same rule.
"""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import and_, case, distinct, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Cart,
    CartStatus,
    Category,
    Coupon,
    CouponUsage,
    Order,
    OrderItem,
    OrderStatus,
    PaymentMethod,
    Product,
    ProductVariant,
    SearchLog,
    User,
    UserRole,
)
from app.services import pricing
from app.utils.time import ist_date_sql, ist_range, ist_today

ZERO = Decimal("0.00")
NOT_COUNTED = (OrderStatus.CANCELLED, OrderStatus.REFUNDED)


def _counted():
    return Order.status.not_in(NOT_COUNTED)


def _money(value) -> Decimal:
    return Decimal(value or 0).quantize(Decimal("0.01"))


# ---------- dashboard ----------


async def day_totals(session: AsyncSession, day: date) -> dict:
    start, end = ist_range(day, day)
    in_day = (Order.created_at >= start, Order.created_at < end)
    orders, revenue = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(case((_counted(), Order.total_amount))), 0)).where(*in_day)
        )
    ).one()
    new_users = await session.scalar(
        select(func.count()).select_from(User).where(User.role == UserRole.CUSTOMER, User.created_at >= start, User.created_at < end)
    )
    carts_started, carts_converted = (
        await session.execute(
            select(func.count(), func.count(case((Cart.status == CartStatus.CONVERTED, 1)))).where(
                Cart.created_at >= start, Cart.created_at < end
            )
        )
    ).one()
    return {
        "orders": orders,
        "revenue": _money(revenue),
        "new_customers": new_users or 0,
        "carts_started": carts_started,
        # Of the carts started that day, the share that became an order
        "cart_conversion": round(carts_converted / carts_started * 100, 1) if carts_started else None,
    }


async def revenue_by_day(session: AsyncSession, date_from: date, date_to: date) -> list[dict]:
    start, end = ist_range(date_from, date_to)
    day = ist_date_sql(Order.created_at)
    rows = await session.execute(
        select(day, func.count(), func.coalesce(func.sum(Order.total_amount), 0))
        .where(Order.created_at >= start, Order.created_at < end, _counted())
        .group_by(day)
    )
    found = {d: (n, total) for d, n, total in rows}
    out, current = [], date_from
    while current <= date_to:  # every day appears, even with no sales
        n, total = found.get(current, (0, 0))
        out.append({"date": current, "orders": n, "revenue": _money(total)})
        current += timedelta(days=1)
    return out


async def top_products(session: AsyncSession, date_from: date, date_to: date, limit: int = 5) -> list[dict]:
    start, end = ist_range(date_from, date_to)
    units, revenue = func.sum(OrderItem.quantity), func.sum(OrderItem.line_total)
    rows = await session.execute(
        select(Product.id, Product.name, Product.slug, units, revenue)
        .join(ProductVariant, ProductVariant.id == OrderItem.variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.created_at >= start, Order.created_at < end, _counted())
        .group_by(Product.id, Product.name, Product.slug)
        .order_by(units.desc(), revenue.desc(), Product.id)
        .limit(limit)
    )
    return [
        {"product_id": pid, "name": name, "slug": slug, "units": int(n), "revenue": _money(total)}
        for pid, name, slug, n, total in rows
    ]


async def status_counts(session: AsyncSession, date_from: date, date_to: date) -> list[dict]:
    start, end = ist_range(date_from, date_to)
    rows = dict(
        (
            await session.execute(
                select(Order.status, func.count())
                .where(Order.created_at >= start, Order.created_at < end)
                .group_by(Order.status)
            )
        ).all()
    )
    return [{"status": s.value, "count": rows.get(s, 0)} for s in OrderStatus]


async def low_stock(session: AsyncSession, limit: int = 10) -> list[dict]:
    rows = await session.execute(
        select(ProductVariant, Product.name, Product.slug, Product.id)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(
            ProductVariant.is_active,
            Product.is_active,
            ProductVariant.stock_quantity <= ProductVariant.low_stock_threshold,
        )
        .order_by(ProductVariant.stock_quantity, ProductVariant.id)
        .limit(limit)
    )
    return [
        {
            "variant_id": v.id, "sku": v.sku, "product_id": pid, "product_name": name, "product_slug": slug,
            "variant_name": v.name, "stock": v.stock_quantity, "threshold": v.low_stock_threshold,
        }
        for v, name, slug, pid in rows
    ]


async def dashboard(session: AsyncSession, days: int = 30) -> dict:
    today = ist_today(pricing.utc_now())
    first = today - timedelta(days=days - 1)
    recent = await session.execute(
        select(Order, User).join(User, User.id == Order.user_id).order_by(Order.created_at.desc(), Order.id.desc()).limit(8)
    )
    return {
        "today": await day_totals(session, today),
        "yesterday": await day_totals(session, today - timedelta(days=1)),
        "date_from": first,
        "date_to": today,
        "revenue_by_day": await revenue_by_day(session, first, today),
        "top_products": await top_products(session, first, today),
        "status_counts": await status_counts(session, first, today),
        "low_stock": await low_stock(session),
        "recent_orders": [
            {
                "order_number": o.order_number, "customer_name": f"{u.first_name} {u.last_name}".strip(),
                "status": o.status.value, "payment_status": o.payment_status.value,
                "total_amount": o.total_amount, "created_at": o.created_at,
            }
            for o, u in recent
        ],
    }


# ---------- analytics reports ----------


async def sales_by_category(session: AsyncSession, date_from: date, date_to: date) -> list[dict]:
    """By top-level category, so sub-categories roll up into their parent."""
    start, end = ist_range(date_from, date_to)
    categories = {c.id: c for c in await session.scalars(select(Category))}

    def top(category_id: int) -> Category:
        c = categories[category_id]
        while c.parent_id:
            c = categories[c.parent_id]
        return c

    rows = await session.execute(
        select(Product.category_id, func.sum(OrderItem.quantity), func.sum(OrderItem.line_total), func.count(distinct(Order.id)))
        .join(ProductVariant, ProductVariant.id == OrderItem.variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.created_at >= start, Order.created_at < end, _counted())
        .group_by(Product.category_id)
    )
    totals: dict[int, dict] = {}
    for category_id, units, revenue, _ in rows:
        root = top(category_id)
        entry = totals.setdefault(root.id, {"category": root.name, "slug": root.slug, "units": 0, "revenue": ZERO})
        entry["units"] += int(units)
        entry["revenue"] += _money(revenue)
    return sorted(totals.values(), key=lambda e: (-e["revenue"], e["category"]))


async def sales_by_payment_method(session: AsyncSession, date_from: date, date_to: date) -> list[dict]:
    start, end = ist_range(date_from, date_to)
    rows = await session.execute(
        select(Order.payment_method, func.count(), func.coalesce(func.sum(Order.total_amount), 0))
        .where(Order.created_at >= start, Order.created_at < end, _counted())
        .group_by(Order.payment_method)
    )
    found = {m: (n, total) for m, n, total in rows}
    return [
        {"method": m.value, "orders": found.get(m, (0, 0))[0], "revenue": _money(found.get(m, (0, 0))[1])}
        for m in PaymentMethod
    ]


async def customer_cohorts(session: AsyncSession, months: int = 6) -> list[dict]:
    """Customers grouped by the IST month they registered: how many, and how many have ordered since."""
    registered_month = func.date_format(ist_date_sql(User.created_at), "%Y-%m")
    ordered = select(Order.user_id).where(_counted()).distinct().scalar_subquery()
    rows = await session.execute(
        select(registered_month, func.count(), func.count(case((User.id.in_(ordered), 1))))
        .where(User.role == UserRole.CUSTOMER)
        .group_by(registered_month)
        .order_by(registered_month.desc())
        .limit(months)
    )
    return [
        {"month": month, "customers": n, "ordered": buyers, "share_ordered": round(buyers / n * 100, 1) if n else 0}
        for month, n, buyers in rows
    ]


async def cart_outcomes(session: AsyncSession, date_from: date, date_to: date) -> dict:
    """What happened to carts started in the range. Abandonment is marked by the
    background sweep (services/abandoned_carts); a recovered cart was abandoned,
    came back and then became an order."""
    start, end = ist_range(date_from, date_to)
    in_range = (Cart.created_at >= start, Cart.created_at < end)
    rows = dict((await session.execute(select(Cart.status, func.count()).where(*in_range).group_by(Cart.status))).all())
    recovered = await session.scalar(
        select(func.count()).select_from(Cart).where(*in_range, Cart.status == CartStatus.CONVERTED, Cart.abandoned_at.is_not(None))
    )
    converted, abandoned = rows.get(CartStatus.CONVERTED, 0), rows.get(CartStatus.ABANDONED, 0)
    finished = converted + abandoned
    return {
        "active": rows.get(CartStatus.ACTIVE, 0),
        "converted": converted,
        "abandoned": abandoned,
        "merged": rows.get(CartStatus.MERGED, 0),
        "recovered": recovered or 0,
        "abandonment_rate": round(abandoned / finished * 100, 1) if finished else None,
    }


async def search_report(session: AsyncSession, date_from: date, date_to: date, limit: int = 15) -> dict:
    """Search quality for the range.

    - Queries are grouped case- and space-insensitively ("Saree " = "saree").
    - Click-through = searches with a clicked result / searches that had results.
    - Search-to-purchase = searches whose clicked product the same signed-in shopper
      ordered within 24 hours (any status), / all searches.
    """
    start, end = ist_range(date_from, date_to)
    in_range = (SearchLog.created_at >= start, SearchLog.created_at < end)
    bought = (
        select(OrderItem.id)
        .join(Order, Order.id == OrderItem.order_id)
        .join(ProductVariant, ProductVariant.id == OrderItem.variant_id)
        .where(
            Order.user_id == SearchLog.user_id,
            ProductVariant.product_id == SearchLog.clicked_product_id,
            Order.created_at >= SearchLog.created_at,
            Order.created_at < func.date_add(SearchLog.created_at, text("INTERVAL 24 HOUR")),
        )
        .exists()
    )
    searches, zero, with_results, clicked, purchased, sessions = (
        await session.execute(
            select(
                func.count(),
                func.count(case((SearchLog.results_count == 0, 1))),
                func.count(case((SearchLog.results_count > 0, 1))),
                func.count(SearchLog.clicked_product_id),
                func.count(case((and_(SearchLog.user_id.is_not(None), SearchLog.clicked_product_id.is_not(None), bought), 1))),
                func.count(distinct(SearchLog.session_id)),
            ).where(*in_range)
        )
    ).one()

    query = func.lower(func.trim(SearchLog.query_text))
    count = func.count()
    top = await session.execute(
        select(query, count, func.avg(SearchLog.results_count), func.count(SearchLog.clicked_product_id))
        .where(*in_range, func.trim(SearchLog.query_text) != "")
        .group_by(query)
        .order_by(count.desc(), query)
        .limit(limit)
    )
    zero_rows = await session.execute(
        select(query, count, func.max(SearchLog.created_at))
        .where(*in_range, SearchLog.results_count == 0, func.trim(SearchLog.query_text) != "")
        .group_by(query)
        .order_by(count.desc(), query)
        .limit(limit)
    )
    pct = lambda part, whole: round(part / whole * 100, 1) if whole else None  # noqa: E731
    return {
        "searches": searches,
        "sessions": sessions,
        "zero_results": zero,
        "zero_result_rate": pct(zero, searches),
        "click_through_rate": pct(clicked, with_results),
        "purchased": purchased,
        "search_to_purchase_rate": pct(purchased, searches),
        "top_queries": [
            {"query": q, "searches": n, "avg_results": round(float(avg or 0), 1), "clicks": c,
             "click_through_rate": pct(c, n)}
            for q, n, avg, c in top
        ],
        "zero_result_queries": [{"query": q, "searches": n, "last_searched": last} for q, n, last in zero_rows],
    }


async def coupon_performance(session: AsyncSession, date_from: date | None = None, date_to: date | None = None) -> dict[int, dict]:
    """Per coupon: orders that kept it (not cancelled/refunded), discount given and order revenue."""
    filters = [_counted()]
    if date_from and date_to:
        start, end = ist_range(date_from, date_to)
        filters += [Order.created_at >= start, Order.created_at < end]
    rows = await session.execute(
        select(CouponUsage.coupon_id, func.count(), func.sum(CouponUsage.discount_applied), func.sum(Order.total_amount))
        .join(Order, Order.id == CouponUsage.order_id)
        .where(*filters)
        .group_by(CouponUsage.coupon_id)
    )
    return {
        cid: {"orders": n, "discount_given": _money(d), "revenue": _money(r)}
        for cid, n, d, r in rows
    }


async def coupon_report(session: AsyncSession, date_from: date, date_to: date) -> list[dict]:
    perf = await coupon_performance(session, date_from, date_to)
    coupons = await session.scalars(select(Coupon).where(Coupon.id.in_(perf)))
    out = [{"code": c.code, **perf[c.id]} for c in coupons]
    return sorted(out, key=lambda r: (-r["orders"], r["code"]))
