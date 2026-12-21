"""Dashboard analytics computed from the generated datasets (pure functions, no I/O).

Revenue rules (documented in docs/data-dictionary.md):
  * Only orders with status PLACED, SHIPPED or DELIVERED count as revenue
    (CANCELLED and RETURNED are excluded).
  * Rows that fail validation are dropped and counted under `quality`:
    bad/missing timestamp, NULL/negative amount, non-positive quantity,
    unknown customer or product (orphan IDs).
  * Duplicate order_id: the first row in file order is kept.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

COUNTED_STATUSES = {"PLACED", "SHIPPED", "DELIVERED"}
MONTH_LETTERS = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
SEGMENT_ORDER = ["Low-Value", "Mid-Value", "High-Value"]


@dataclass(frozen=True)
class Order:
    order_id: int
    customer_id: int
    country: str
    category: str
    quantity: int
    amount: float
    year: int
    month: int  # 1-12
    segment: str = ""


def _to_int(v: Any) -> int | None:
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError):
        return None


def _to_float(v: Any) -> float | None:
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return f if f == f else None  # drop NaN


def prepare_orders(
    customers: list[dict[str, Any]], products: list[dict[str, Any]], orders: list[dict[str, Any]]
) -> tuple[list[Order], dict[str, int]]:
    """Validate/dedupe raw rows and attach country, category and customer segment."""
    country_of = {_to_int(c.get("customer_id")): (c.get("country") or "").strip() for c in customers}
    category_of = {_to_int(p.get("product_id")): (p.get("category") or "").strip() for p in products}
    quality: dict[str, int] = defaultdict(int)
    seen: set[int] = set()
    rows: list[Order] = []
    for r in orders:
        oid = _to_int(r.get("order_id"))
        if oid is None:
            quality["missing_order_id"] += 1
            continue
        if oid in seen:
            quality["duplicate_order_id"] += 1
            continue
        seen.add(oid)
        if str(r.get("order_status", "")).strip().upper() not in COUNTED_STATUSES:
            quality["not_revenue_status"] += 1
            continue
        try:
            ts = datetime.strptime(str(r.get("order_timestamp", "")).strip(), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            quality["bad_timestamp"] += 1
            continue
        amount = _to_float(r.get("order_amount"))
        if amount is None or amount < 0:
            quality["bad_amount"] += 1
            continue
        qty = _to_int(r.get("quantity"))
        if qty is None or qty <= 0:
            quality["bad_quantity"] += 1
            continue
        cid, pid = _to_int(r.get("customer_id")), _to_int(r.get("product_id"))
        if cid not in country_of or not country_of[cid]:
            quality["orphan_customer"] += 1
            continue
        if pid not in category_of or not category_of[pid]:
            quality["orphan_product"] += 1
            continue
        rows.append(Order(oid, cid, country_of[cid], category_of[pid], qty, amount, ts.year, ts.month))
    quality["valid_orders"] = len(rows)
    return _with_segments(rows), dict(quality)


def _with_segments(rows: list[Order]) -> list[Order]:
    """Segment customers by lifetime spend: top 15% High, next 35% Mid, rest Low."""
    spend: dict[int, float] = defaultdict(float)
    for o in rows:
        spend[o.customer_id] += o.amount
    ranked = sorted(spend, key=lambda c: (-spend[c], c))
    n = len(ranked)
    seg: dict[int, str] = {}
    for i, c in enumerate(ranked):
        seg[c] = "High-Value" if i < n * 0.15 else "Mid-Value" if i < n * 0.50 else "Low-Value"
    return [Order(**{**o.__dict__, "segment": seg[o.customer_id]}) for o in rows]


def _delta(cur: float, prior: float | None) -> float | None:
    return None if not prior else (cur - prior) / prior * 100


def _totals(rows: list[Order]) -> dict[str, float]:
    sales = sum(o.amount for o in rows)
    orders = len(rows)
    return {"sales": sales, "quantity": sum(o.quantity for o in rows), "orders": orders,
            "aov": sales / orders if orders else 0.0}


def _monthly(rows: list[Order]) -> list[dict[str, float]]:
    out = [{"sales": 0.0, "quantity": 0.0, "orders": 0.0} for _ in range(12)]
    for o in rows:
        m = out[o.month - 1]
        m["sales"] += o.amount
        m["quantity"] += o.quantity
        m["orders"] += 1
    return out


def available(orders: list[Order]) -> dict[str, list[Any]]:
    return {"years": sorted({o.year for o in orders}), "countries": sorted({o.country for o in orders})}


def build_dashboard(orders: list[Order], year: int, country: str | None) -> dict[str, Any]:
    """Everything the Home page needs for one year (+ prior year) and optional country."""
    def pick(y: int) -> list[Order]:
        return [o for o in orders if o.year == y and (not country or o.country == country)]

    cur, prev = pick(year), pick(year - 1)
    if not cur:
        return {"empty": True, "kpis": [], "categories": [], "months": [], "segments": [],
                "quarters": [], "countries": []}
    t, pt = _totals(cur), (_totals(prev) if prev else None)
    monthly = _monthly(cur)

    def kpi(key: str, label: str, fmt: str, series: list[float]) -> dict[str, Any]:
        prior = pt[key] if pt else None
        return {"key": key, "label": label, "value": t[key], "prior": prior,
                "delta": _delta(t[key], prior), "series": series, "format": fmt}

    aov_series = [m["sales"] / m["orders"] if m["orders"] else 0.0 for m in monthly]
    kpis = [
        kpi("sales", "Sales", "money", [m["sales"] for m in monthly]),
        kpi("quantity", "Quantity Sold", "number", [m["quantity"] for m in monthly]),
        kpi("orders", "Orders", "number", [m["orders"] for m in monthly]),
        kpi("aov", "Average Order Value", "decimal", aov_series),
    ]

    by_cat: dict[str, float] = defaultdict(float)
    by_seg: dict[str, float] = defaultdict(float)
    by_q: dict[int, float] = defaultdict(float)
    by_country: dict[str, float] = defaultdict(float)
    for o in cur:
        by_cat[o.category] += o.amount
        by_seg[o.segment] += o.amount
        by_q[(o.month - 1) // 3 + 1] += o.amount
        by_country[o.country] += o.amount

    top = sorted(by_country.items(), key=lambda kv: -kv[1])[:5]
    top_sum = sum(v for _, v in top) or 1.0
    return {
        "empty": False,
        "kpis": kpis,
        "categories": [{"name": k, "value": v} for k, v in sorted(by_cat.items(), key=lambda kv: -kv[1])],
        "months": [{"month": MONTH_LETTERS[i], **m} for i, m in enumerate(monthly)],
        "segments": [{"name": s, "value": by_seg[s]} for s in SEGMENT_ORDER if s in by_seg],
        "quarters": [{"name": f"Q{q}", "value": by_q.get(q, 0.0)} for q in (1, 2, 3, 4)],
        "countries": [{"country": k, "sales": v, "share": v / top_sum * 100} for k, v in top],
    }
