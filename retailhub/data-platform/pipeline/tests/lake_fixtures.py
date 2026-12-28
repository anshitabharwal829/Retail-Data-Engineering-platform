"""Small, consistent source files shaped exactly like the exports, and helpers to land them in a lake.

The cleaning tests cannot use data/exports (git ignores it, and CI has none), so make_export()
writes a few hundred rows that follow every rule: R01-R13 all pass, every foreign key exists, and
line_total = quantity × (unit_price − discount_per_unit). generate_dirty_data then damages them
like the real files, with its answer key.
"""

import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.common import storage
from scripts.export_data import COLUMNS

TS = "%Y-%m-%dT%H:%M:%S.%fZ"
START = datetime(2026, 9, 1, 8, 0, 0)
CITIES = ["Delhi", "delhi", "DELHI", "new delhi", "Mumbai", "bombay", "Bengaluru", "bangalore", "  pune ", "Pune", "Kolkata"]
STATUS = [("PLACED", "processing"), ("SHIPPED", "shipped"), ("DELIVERED", "delivered"), ("CANCELLED", "cancelled"), ("RETURNED", "refunded")]
PAYMENT = {"PLACED": "PENDING", "SHIPPED": "SUCCESS", "DELIVERED": "SUCCESS", "CANCELLED": "FAILED", "RETURNED": "REFUNDED"}
EVENT_TYPES = [("page_view", "home"), ("product_view", "product"), ("cart_view", "cart"), ("checkout_start", "checkout"), ("search", "search")]


def ts(offset_minutes: float) -> str:
    return (START + timedelta(minutes=offset_minutes)).strftime(TS)


def write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def make_export(folder: Path, customers: int = 40, products: int = 30, orders: int = 160, events: int = 1000, seed: int = 1,
                order_spacing_minutes: int = 30) -> Path:
    """A consistent export. Orders are order_spacing_minutes apart: the default puts them all in early September."""
    rng = random.Random(seed)
    folder.mkdir(parents=True, exist_ok=True)
    write_csv(folder / "customers.csv", COLUMNS["customers"], [
        {"customer_id": i, "customer_name": f"Test Person {i}", "email": f"person{i}@example.com", "phone": f"98{i:08d}",
         "city": CITIES[i % len(CITIES)], "state": "Maharashtra", "pincode": "411001", "role": "customer", "is_active": 1,
         "created_at": ts(i), "updated_at": ts(i + 10)} for i in range(1, customers + 1)])

    catalogue: list[dict[str, Any]] = [{"product_id": i, "product_name": f"Product {i} Classic", "slug": f"product-{i}", "sku": f"RH-{i:04d}", "brand": "Testco",
                  "description": None, "category_id": 1 + i % 4, "category_name": "Fitness", "parent_category_name": "Sports",
                  "price": float(100 + 25 * i), "sale_price": None, "sale_start": None, "sale_end": None, "active": True,
                  "stock_quantity": 20 + i, "variant_count": 1, "created_at": ts(0), "updated_at": ts(5)} for i in range(1, products + 1)]
    (folder / "products.json").write_text(json.dumps(catalogue, indent=1) + "\n", encoding="utf-8")

    write_csv(folder / "inventory.csv", COLUMNS["inventory"], [
        {"product_id": p["product_id"], "variant_id": p["product_id"], "sku": f"{p['sku']}-01", "warehouse_id": "WH-001",
         "stock_quantity": p["stock_quantity"], "low_stock_threshold": 5, "is_active": 1, "updated_at": ts(6)} for p in catalogue])

    lines, payments = [], []
    for order_id in range(1, orders + 1):
        customer = rng.randint(1, customers)
        status, source = rng.choice(STATUS)
        placed = 60 + order_id * order_spacing_minutes
        total = 0
        for line_no in range(1, rng.randint(1, 3) + 1):
            product = rng.choice(catalogue)
            quantity = rng.randint(1, 3)
            unit_cents = round(float(product["price"]) * 100)
            discount_cents = rng.choice([0, 0, unit_cents // 10])
            line_cents = quantity * (unit_cents - discount_cents)
            total += line_cents
            lines.append({"order_id": order_id, "line_no": line_no, "order_number": f"RH-20260901-{order_id:04d}", "customer_id": customer,
                          "product_id": product["product_id"], "variant_id": product["product_id"], "sku": f"{product['sku']}-01",
                          "quantity": quantity, "unit_price": f"{unit_cents / 100:.2f}", "discount_per_unit": f"{discount_cents / 100:.2f}",
                          "line_total": f"{line_cents / 100:.2f}", "order_status": status, "source_status": source,
                          "shipping_city": CITIES[customer % len(CITIES)], "order_timestamp": ts(placed), "updated_at": ts(placed + 15)})
        payments.append({"payment_id": f"PAY-{order_id:07d}", "order_id": order_id, "order_number": f"RH-20260901-{order_id:04d}",
                         "payment_method": rng.choice(["COD", "UPI", "CARD", "WALLET"]), "payment_status": PAYMENT[status],
                         "amount": f"{total / 100:.2f}", "currency": "INR", "payment_timestamp": ts(placed), "updated_at": ts(placed + 15)})
    write_csv(folder / "orders.csv", COLUMNS["orders"], lines)
    write_csv(folder / "payments.csv", COLUMNS["payments"], payments)

    with (folder / "events.jsonl").open("w", encoding="utf-8") as handle:
        for i in range(1, events + 1):
            kind, page = rng.choice(EVENT_TYPES)
            event = {"event_id": f"pv-{i}", "event_type": kind, "user_id": rng.choice([None, rng.randint(1, customers)]),
                     "session_id": f"sim-{i // 10:06d}", "product_id": rng.randint(1, products) if kind == "product_view" else None,
                     "page_type": page, "page_url": f"/{page}", "search_query": "yoga mat" if kind == "search" else None,
                     "results_count": 12 if kind == "search" else None, "device_type": rng.choice(["desktop", "mobile", "tablet"]),
                     "browser": "Chrome", "utm_source": None, "duration_seconds": rng.randint(1, 90),
                     "event_timestamp": ts(100 + i * 7), "updated_at": ts(100 + i * 7 + 0.2)}
            handle.write(json.dumps(event, separators=(",", ":")) + "\n")
    return folder


def land(raw: Path, dataset: str, filename: str, content: str | bytes, batch: str = "20261201T000000Z-aaaaaaaa", mode: str = "file") -> Path:
    """Put one file in raw/<dataset>/ingest_date=…/batch_id=…/, with a minimal manifest."""
    folder = raw / dataset / f"ingest_date={batch[:4]}-{batch[4:6]}-{batch[6:8]}" / f"batch_id={batch}"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / filename
    if isinstance(content, bytes):
        target.write_bytes(content)
    else:
        target.write_text(content, encoding="utf-8")
    (folder / "_manifest.json").write_text(json.dumps({"mode": mode}), encoding="utf-8")
    return target


def csv_text(columns: list[str], rows: list[dict[str, Any]]) -> str:
    out = [",".join(columns)]
    for row in rows:
        out.append(",".join("" if row.get(c) is None else str(row[c]) for c in columns))
    return "\n".join(out) + "\n"


def read_rows(path: Path) -> list[dict[str, Any]]:
    """A rejected file's rows (CSV as text, JSON lines as parsed), or a processed build's (Parquet, as text)."""
    if path.is_dir():
        return storage.read_rows(path)
    with path.open(encoding="utf-8", newline="") as handle:
        if path.suffix == ".csv":
            return list(csv.DictReader(handle))
        return [json.loads(line) for line in handle if line.strip()]


def tiny_export(folder: Path) -> Path:
    """Seven orders whose answers can be worked out by hand (phase B9's query tests). Amounts in ₹.

        customers  1 Asha (Pune)   2 Ravi (Mumbai)   3 Meera (Delhi, never orders)
        products   1 Tea (Beverages, 100)   2 Mug (Kitchen, 250)   3 Lamp (Home, 1000, never sold)
        orders     1  Asha  5 Oct   Tea × 2 = 200 + Mug × 1 = 250   DELIVERED
                   2  Ravi 10 Oct   Tea × 1 = 100                   SHIPPED
                   3  Asha 20 Oct   Mug × 2 = 500                   CANCELLED
                   4  Asha  2 Nov   Tea × 3 = 300                   PLACED
                   5  Ravi 15 Nov   Mug × 1 = 250                   RETURNED
                   6  Ravi 20 Nov   Tea × 1 = 100 + Mug × 1 = 250   DELIVERED
                   7  Asha 31 Oct 19:00 UTC = 1 Nov 00:30 IST: Tea × 1 = 100   DELIVERED
        revenue (R14): October 550, November 750, total 1,300; lost: cancelled 500, returned 250; all lines 2,050
        payments   8 attempts, 2 FAILED (CARD on order 2, COD on order 3)
        stock      Tea 0, Mug 10, Lamp 11
    """
    folder.mkdir(parents=True, exist_ok=True)
    stamp = "%Y-%m-%dT%H:%M:%S.000000Z"

    def at(month: int, day: int, hour: int = 6) -> str:
        return datetime(2026, month, day, hour).strftime(stamp)

    people = [(1, "Asha Rao", "Pune"), (2, "Ravi Iyer", "Mumbai"), (3, "Meera Das", "Delhi")]
    write_csv(folder / "customers.csv", COLUMNS["customers"], [
        {"customer_id": i, "customer_name": name, "email": f"person{i}@example.com", "phone": f"98{i:08d}", "city": city,
         "state": "Maharashtra", "pincode": "411001", "role": "customer", "is_active": 1, "created_at": at(9, i), "updated_at": at(9, i)}
        for i, name, city in people])
    goods = [(1, "Tea", "Beverages", 100.0, 0), (2, "Mug", "Kitchen", 250.0, 10), (3, "Lamp", "Home", 1000.0, 11)]
    catalogue = [{"product_id": i, "product_name": name, "slug": name.lower(), "sku": f"RH-{i:04d}", "brand": "Testco", "description": None,
                  "category_id": i, "category_name": category, "parent_category_name": "Shop", "price": price, "sale_price": None,
                  "sale_start": None, "sale_end": None, "active": True, "stock_quantity": stock, "variant_count": 1,
                  "created_at": at(9, 1), "updated_at": at(9, 1)} for i, name, category, price, stock in goods]
    (folder / "products.json").write_text(json.dumps(catalogue, indent=1) + "\n", encoding="utf-8")
    write_csv(folder / "inventory.csv", COLUMNS["inventory"], [
        {"product_id": i, "variant_id": i, "sku": f"RH-{i:04d}-01", "warehouse_id": "WH-001", "stock_quantity": stock,
         "low_stock_threshold": 5, "is_active": 1, "updated_at": at(9, 2)} for i, _, _, _, stock in goods])
    source = {"PLACED": "processing", "SHIPPED": "shipped", "DELIVERED": "delivered", "CANCELLED": "cancelled", "RETURNED": "refunded"}
    orders = [(1, 1, at(10, 5), "DELIVERED", [(1, 2), (2, 1)]), (2, 2, at(10, 10), "SHIPPED", [(1, 1)]),
              (3, 1, at(10, 20), "CANCELLED", [(2, 2)]), (4, 1, at(11, 2), "PLACED", [(1, 3)]),
              (5, 2, at(11, 15), "RETURNED", [(2, 1)]), (6, 2, at(11, 20), "DELIVERED", [(1, 1), (2, 1)]),
              (7, 1, at(10, 31, 19), "DELIVERED", [(1, 1)])]
    price = {i: p for i, _, _, p, _ in goods}
    lines = []
    for order_id, customer, when, status, items in orders:
        for line_no, (product, quantity) in enumerate(items, start=1):
            lines.append({"order_id": order_id, "line_no": line_no, "order_number": f"RH-T-{order_id:04d}", "customer_id": customer,
                          "product_id": product, "variant_id": product, "sku": f"RH-{product:04d}-01", "quantity": quantity,
                          "unit_price": f"{price[product]:.2f}", "discount_per_unit": "0.00", "line_total": f"{price[product] * quantity:.2f}",
                          "order_status": status, "source_status": source[status], "shipping_city": people[customer - 1][2],
                          "order_timestamp": when, "updated_at": when})
    write_csv(folder / "orders.csv", COLUMNS["orders"], lines)
    attempts = [(1, "UPI", "SUCCESS", 450), (2, "CARD", "FAILED", 100), (2, "CARD", "SUCCESS", 100), (3, "COD", "FAILED", 500),
                (4, "UPI", "PENDING", 300), (5, "UPI", "REFUNDED", 250), (6, "WALLET", "SUCCESS", 350), (7, "UPI", "SUCCESS", 100)]
    when_of = {o[0]: o[2] for o in orders}
    write_csv(folder / "payments.csv", COLUMNS["payments"], [
        {"payment_id": f"PAY-{n:07d}", "order_id": order_id, "order_number": f"RH-T-{order_id:04d}", "payment_method": method,
         "payment_status": status, "amount": f"{amount:.2f}", "currency": "INR", "payment_timestamp": when_of[order_id],
         "updated_at": when_of[order_id]} for n, (order_id, method, status, amount) in enumerate(attempts, start=1)])
    with (folder / "events.jsonl").open("w", encoding="utf-8") as handle:
        for i in range(1, 4):
            handle.write(json.dumps({"event_id": f"pv-{i}", "event_type": "page_view", "user_id": 1, "session_id": "sim-000001",
                                     "product_id": None, "page_type": "home", "page_url": "/home", "search_query": None,
                                     "results_count": None, "device_type": "mobile", "browser": "Chrome", "utm_source": None,
                                     "duration_seconds": 5, "event_timestamp": at(10, i), "updated_at": at(10, i)}) + "\n")
    return folder
