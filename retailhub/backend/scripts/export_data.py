"""Write the six pipeline source files (phase B1) from the shop database.

    docker compose exec backend python -m scripts.export_data             # all six, then --verify
    docker compose exec backend python -m scripts.export_data --dataset orders
    docker compose exec backend python -m scripts.export_data --output-dir /data/exports --verify

Files land in $DATA_DIR/exports (docker-compose: /data/exports, which is retailhub/data/exports on
your machine). Columns and rules: docs/data-dictionary.md.

- Timestamps: ISO 8601 UTC with microseconds, e.g. 2026-12-22T10:17:06.971769Z.
- Money: rupees as plain numbers (1299.00), no symbol.
- No password hashes; only role = customer accounts; real mail domains become example.com (R11).
- Statuses are translated into the pipeline's vocabulary (PLACED, SHIPPED, ...); the site's own
  value is kept next to it in source_status.
"""

import argparse
import asyncio
import csv
import json
import os
import sys
from collections.abc import AsyncIterator, Callable
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import quote

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from scripts.verify_exports import REAL_EMAIL_DOMAINS, SAFE_EMAIL_DOMAINS, email_domain, verify

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
DEFAULT_OUTPUT = DATA_DIR / "exports"
WAREHOUSE_ID = "WH-001"  # the shop has one warehouse; the column is there for later ones

# Site status -> pipeline status (docs/data-dictionary.md, rule R05)
ORDER_STATUS = {
    "pending": "PLACED",
    "confirmed": "PLACED",
    "processing": "PLACED",
    "shipped": "SHIPPED",
    "delivered": "DELIVERED",
    "refund_requested": "DELIVERED",  # return asked for; the goods are still with the customer
    "cancelled": "CANCELLED",
    "returned": "RETURNED",
    "refunded": "RETURNED",  # returned and the money paid back
}
PAYMENT_STATUS = {"pending": "PENDING", "paid": "SUCCESS", "failed": "FAILED", "refunded": "REFUNDED"}
PAYMENT_METHOD = {"cod": "COD", "upi": "UPI", "card_mock": "CARD", "wallet_mock": "WALLET"}


def iso(value: datetime | None) -> str | None:
    """MySQL DATETIME(6) values are naive UTC."""
    return None if value is None else value.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def money(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"


Row = dict[str, Any]


# --- queries -----------------------------------------------------------------------------------

CUSTOMERS_SQL = """
SELECT u.id AS customer_id, u.first_name, u.last_name, u.email, u.phone,
       a.city, a.state, a.pincode, u.role, u.is_active, u.created_at,
       GREATEST(u.updated_at, COALESCE(a.updated_at, u.updated_at)) AS updated_at
FROM users u
LEFT JOIN addresses a ON a.id = (
    SELECT a2.id FROM addresses a2
    WHERE a2.user_id = u.id AND a2.is_active
    ORDER BY a2.is_default DESC, a2.created_at DESC, a2.id DESC LIMIT 1)
WHERE u.role = 'customer'
ORDER BY u.id
"""

PRODUCTS_SQL = """
SELECT p.id AS product_id, p.name AS product_name, p.slug, p.sku, p.brand, p.description,
       p.category_id, c.name AS category_name, parent.name AS parent_category_name,
       p.base_price, p.sale_price, p.sale_start, p.sale_end, p.is_active,
       COALESCE(v.stock, 0) AS stock_quantity, COALESCE(v.variants, 0) AS variant_count,
       p.created_at,
       -- stock and category names are part of the row, so their changes count too (incremental loads)
       GREATEST(p.updated_at, c.updated_at, COALESCE(parent.updated_at, c.updated_at),
                COALESCE(v.updated_at, p.updated_at)) AS updated_at
FROM products p
JOIN categories c ON c.id = p.category_id
LEFT JOIN categories parent ON parent.id = c.parent_id
LEFT JOIN (
    SELECT product_id, SUM(CASE WHEN is_active THEN stock_quantity ELSE 0 END) AS stock,
           SUM(is_active) AS variants, MAX(updated_at) AS updated_at
    FROM product_variants GROUP BY product_id) v ON v.product_id = p.id
ORDER BY p.id
"""

ORDERS_SQL = """
SELECT o.id AS order_id,
       ROW_NUMBER() OVER (PARTITION BY oi.order_id ORDER BY oi.id) AS line_no,
       o.order_number, o.user_id AS customer_id, v.product_id, oi.variant_id, v.sku,
       oi.quantity, oi.unit_price, oi.discount_per_unit, oi.line_total,
       o.status, a.city AS shipping_city, o.created_at AS order_timestamp,
       GREATEST(o.updated_at, oi.updated_at) AS updated_at
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
JOIN product_variants v ON v.id = oi.variant_id
LEFT JOIN addresses a ON a.id = o.shipping_address_id
ORDER BY o.id, line_no
"""

PAYMENTS_SQL = """
SELECT id AS order_id, order_number, payment_method, payment_status, total_amount,
       created_at, updated_at
FROM orders ORDER BY id
"""

INVENTORY_SQL = """
SELECT product_id, id AS variant_id, sku, stock_quantity, low_stock_threshold, is_active, updated_at
FROM product_variants ORDER BY product_id, id
"""

EVENTS_SQL = """
SELECT CONCAT('pv-', pv.id) AS event_id, pv.user_id, pv.session_id, pv.page_type,
       pv.page_identifier, p.id AS product_id, NULL AS search_query, NULL AS results_count,
       pv.device_type, pv.browser, pv.utm_source, pv.duration_seconds,
       pv.created_at AS event_timestamp, pv.updated_at
FROM page_views pv
LEFT JOIN products p ON pv.page_type = 'product' AND p.slug = pv.page_identifier
UNION ALL
SELECT CONCAT('sr-', s.id), s.user_id, s.session_id, 'search', NULL, s.clicked_product_id,
       s.query_text, s.results_count, NULL, NULL, NULL, NULL, s.created_at, s.updated_at
FROM search_logs s
ORDER BY event_timestamp, event_id
"""


# --- row shaping -------------------------------------------------------------------------------


def mask_email(email: str) -> str:
    """R11: isaac_bakshi@yahoo.com -> isaac_bakshi@example.com. Typo domains stay as they are."""
    if email_domain(email) in REAL_EMAIL_DOMAINS:
        return email.rsplit("@", 1)[0] + "@example.com"
    return email


def customer_row(r: Row) -> Row:
    name = " ".join(part for part in (r["first_name"], r["last_name"]) if part)
    domain = email_domain(r["email"])
    if domain not in REAL_EMAIL_DOMAINS and domain not in SAFE_EMAIL_DOMAINS:
        # Neither a known provider nor a known typo: a person has to decide (R11)
        print(f"WARNING: customer {r['customer_id']} has an email domain not on either R11 list: {domain}")
    return {
        "customer_id": r["customer_id"],
        "customer_name": name,
        "email": mask_email(r["email"]),
        "phone": r["phone"],
        "city": r["city"],
        "state": r["state"],
        "pincode": r["pincode"],
        "role": r["role"],
        "is_active": int(r["is_active"]),
        "created_at": iso(r["created_at"]),
        "updated_at": iso(r["updated_at"]),
    }


def product_row(r: Row) -> Row:
    def number(value: Decimal | None) -> float | None:
        return None if value is None else float(value)

    return {
        "product_id": r["product_id"],
        "product_name": r["product_name"],
        "slug": r["slug"],
        "sku": r["sku"],
        "brand": r["brand"],
        "description": r["description"],
        "category_id": r["category_id"],
        "category_name": r["category_name"],
        "parent_category_name": r["parent_category_name"],
        "price": number(r["base_price"]),
        "sale_price": number(r["sale_price"]),
        "sale_start": iso(r["sale_start"]),
        "sale_end": iso(r["sale_end"]),
        "active": bool(r["is_active"]),
        "stock_quantity": int(r["stock_quantity"]),
        "variant_count": int(r["variant_count"]),
        "created_at": iso(r["created_at"]),
        "updated_at": iso(r["updated_at"]),
    }


def order_row(r: Row) -> Row:
    return {
        "order_id": r["order_id"],
        "line_no": r["line_no"],
        "order_number": r["order_number"],
        "customer_id": r["customer_id"],
        "product_id": r["product_id"],
        "variant_id": r["variant_id"],
        "sku": r["sku"],
        "quantity": r["quantity"],
        "unit_price": money(r["unit_price"]),
        "discount_per_unit": money(r["discount_per_unit"]),
        "line_total": money(r["line_total"]),
        "order_status": ORDER_STATUS[r["status"]],
        "source_status": r["status"],
        "shipping_city": r["shipping_city"],
        "order_timestamp": iso(r["order_timestamp"]),
        "updated_at": iso(r["updated_at"]),
    }


def payment_row(r: Row) -> Row:
    return {
        "payment_id": f"PAY-{r['order_id']:07d}",  # one payment per order in this shop
        "order_id": r["order_id"],
        "order_number": r["order_number"],
        "payment_method": PAYMENT_METHOD[r["payment_method"]],
        "payment_status": PAYMENT_STATUS[r["payment_status"]],
        "amount": money(r["total_amount"]),
        "currency": "INR",
        "payment_timestamp": iso(r["created_at"]),
        "updated_at": iso(r["updated_at"]),
    }


def inventory_row(r: Row) -> Row:
    return {
        "product_id": r["product_id"],
        "variant_id": r["variant_id"],
        "sku": r["sku"],
        "warehouse_id": WAREHOUSE_ID,
        "stock_quantity": r["stock_quantity"],
        "low_stock_threshold": r["low_stock_threshold"],
        "is_active": int(r["is_active"]),
        "updated_at": iso(r["updated_at"]),
    }


def event_type(page_type: str, identifier: str | None) -> str:
    if page_type == "product":
        return "product_view"
    if page_type == "cart":
        return "cart_view"
    if page_type == "checkout":
        return "checkout_payment" if identifier == "payment" else "checkout_start"
    return "page_view"


def page_url(page_type: str, identifier: str | None) -> str | None:
    ident = identifier or ""
    match page_type:
        case "home":
            return "/"
        case "category":
            return f"/category/{ident}"
        case "product":
            return f"/product/{ident}"
        case "search":
            return f"/search?q={quote(ident)}"
        case "cart":
            return "/cart"
        case "checkout":
            return "/checkout"
        case "other":
            return f"/{ident}" if ident else None
    return None


def event_row(r: Row) -> Row:
    is_search = r["event_id"].startswith("sr-")
    return {
        "event_id": r["event_id"],
        "event_type": "search" if is_search else event_type(r["page_type"], r["page_identifier"]),
        "user_id": r["user_id"],
        "session_id": r["session_id"],
        "product_id": r["product_id"],
        "page_type": r["page_type"],
        "page_url": None if is_search else page_url(r["page_type"], r["page_identifier"]),
        "search_query": r["search_query"],
        "results_count": r["results_count"],
        "device_type": r["device_type"],
        "browser": r["browser"],
        "utm_source": r["utm_source"],
        "duration_seconds": r["duration_seconds"],
        "event_timestamp": iso(r["event_timestamp"]),
        "updated_at": iso(r["updated_at"]),
    }


# --- writers -----------------------------------------------------------------------------------

Rows = AsyncIterator[Row]


async def write_csv(path: Path, columns: list[str], rows: Rows) -> int:
    count = 0
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        async for row in rows:
            writer.writerow(row)
            count += 1
    return count


async def write_json(path: Path, rows: Rows) -> int:
    items = [row async for row in rows]
    with path.open("w", encoding="utf-8") as handle:
        json.dump(items, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    return len(items)


async def write_jsonl(path: Path, rows: Rows) -> int:
    count = 0
    with path.open("w", encoding="utf-8") as handle:
        async for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
            count += 1
    return count


Writer = Callable[[Path, Rows], Any]

# CSV column order (also used by the pipeline's MySQL extractor, so both write the same files)
COLUMNS: dict[str, list[str]] = {
    "customers": ["customer_id", "customer_name", "email", "phone", "city", "state", "pincode",
                  "role", "is_active", "created_at", "updated_at"],
    "orders": ["order_id", "line_no", "order_number", "customer_id", "product_id", "variant_id", "sku",
               "quantity", "unit_price", "discount_per_unit", "line_total", "order_status",
               "source_status", "shipping_city", "order_timestamp", "updated_at"],
    "payments": ["payment_id", "order_id", "order_number", "payment_method", "payment_status", "amount",
                 "currency", "payment_timestamp", "updated_at"],
    "inventory": ["product_id", "variant_id", "sku", "warehouse_id", "stock_quantity",
                  "low_stock_threshold", "is_active", "updated_at"],
}
# Sort order of each query, for wrapping it in an incremental filter
ORDER_BY = {
    "customers": "customer_id",
    "products": "product_id",
    "orders": "order_id, line_no",
    "payments": "order_id",
    "inventory": "product_id, variant_id",
    "events": "event_timestamp, event_id",
}


def csv_writer(columns: list[str]) -> Writer:
    return lambda path, rows: write_csv(path, columns, rows)


# name -> (file, query, row function, writer)
DATASETS: dict[str, tuple[str, str, Callable[[Row], Row], Writer]] = {
    "customers": ("customers.csv", CUSTOMERS_SQL, customer_row, csv_writer(COLUMNS["customers"])),
    "products": ("products.json", PRODUCTS_SQL, product_row, write_json),
    "orders": ("orders.csv", ORDERS_SQL, order_row, csv_writer(COLUMNS["orders"])),
    "payments": ("payments.csv", PAYMENTS_SQL, payment_row, csv_writer(COLUMNS["payments"])),
    "inventory": ("inventory.csv", INVENTORY_SQL, inventory_row, csv_writer(COLUMNS["inventory"])),
    "events": ("events.jsonl", EVENTS_SQL, event_row, write_jsonl),
}


async def export_dataset(sessions: async_sessionmaker[AsyncSession], name: str, output_dir: Path) -> int:
    filename, sql, shape, writer = DATASETS[name]
    output_dir.mkdir(parents=True, exist_ok=True)
    final = output_dir / filename
    partial = final.with_name(final.name + ".partial")  # never leave a half-written file behind

    async with sessions() as session:
        result = await session.stream(text(sql))

        async def rows() -> Rows:
            async for row in result.mappings():
                yield shape(dict(row))

        count = await writer(partial, rows())
    partial.replace(final)

    print(f"Exported {count:,} {name} to {final}")
    if count == 0:
        print(f"WARNING: 0 rows exported for {name}")
    return count


async def export(sessions: async_sessionmaker[AsyncSession], names: list[str], output_dir: Path) -> dict[str, int]:
    return {name: await export_dataset(sessions, name, output_dir) for name in names}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", choices=[*DATASETS, "all"], default="all")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", action="store_true", help="check the files against each other afterwards (always on for all)")
    args = parser.parse_args()

    from app.database import SessionLocal, engine

    names = list(DATASETS) if args.dataset == "all" else [args.dataset]

    async def run() -> None:
        try:
            await export(SessionLocal, names, args.output_dir)
        finally:
            await engine.dispose()

    asyncio.run(run())
    if args.verify or args.dataset == "all":
        report, ok = verify(args.output_dir)
        print()
        print(report)
        if not ok:
            sys.exit(1)


if __name__ == "__main__":
    main()
