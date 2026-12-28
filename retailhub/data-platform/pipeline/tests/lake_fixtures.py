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
