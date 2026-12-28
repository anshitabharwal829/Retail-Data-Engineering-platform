"""Simulate a day of changes in the shop, as incremental raw batches (phase B11).

    docker compose run --rm pipeline python -m pipeline.incremental.simulate_changes --lake-dir /data/lake
    docker compose run --rm pipeline python -m pipeline.incremental.simulate_changes --lake-dir /data/test-lake --seed 7

What it changes, starting from the current raw data (the newest full batch and the incremental
batches after it, latest version of each row):

1. 5 customers move: a new city (and the state that goes with it), updated_at = now
2. 3 products cost 10% more, updated_at = now
3. 10 new orders (PLACED, one line each) by existing customers for existing products: the
   variant, SKU, price and discount copied from an earlier line of the same product, shipped to
   the customer's (new) city, placed just after the newest order so far
4. 2 new customers, with example.com addresses

It writes customers, products and orders as new raw batches (raw/<dataset>/ingest_date=…/
batch_id=…/<file> + _manifest.json, mode "incremental"), the way an incremental extract lands
them: only the changed and new rows, in the same format as the full batch. Lake rule 1 holds:
nothing landed before is changed.
"""

import argparse
import csv
import io
import json
import random
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from pipeline.catalog import Catalog, load_catalog
from pipeline.cleaning.base_cleaner import selected_batches
from pipeline.common.config import load_settings
from pipeline.common.landing import batch_dir, iso, sha256, write_manifest
from pipeline.common.logging_utils import new_run_id
from pipeline.incremental.watermark import TS

JOB = "simulate_changes"
CENT = Decimal("0.01")


@dataclass
class Changes:
    run_id: str
    moved_customers: dict[int, tuple[str, str]] = field(default_factory=dict)  # id -> (old city, new city)
    repriced_products: dict[int, tuple[str, str]] = field(default_factory=dict)  # id -> (old price, new price)
    new_orders: list[int] = field(default_factory=list)
    new_customers: list[int] = field(default_factory=list)
    batches: dict[str, Path] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"moved_customers": {str(k): list(v) for k, v in self.moved_customers.items()},
                "repriced_products": {str(k): list(v) for k, v in self.repriced_products.items()},
                "new_orders": self.new_orders, "new_customers": self.new_customers}


def read_raw(path: Path) -> tuple[list[dict[str, Any]], list[str] | None]:
    """(rows, CSV header) of a raw file; JSON has no header."""
    if path.suffix == ".csv":
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            return list(reader), list(reader.fieldnames or [])
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()], None
    return json.loads(path.read_text(encoding="utf-8")), None


def current_rows(raw_dir: Path, catalog: Catalog, dataset: str) -> tuple[dict[tuple[str, ...], dict[str, Any]], list[str] | None]:
    """The latest version of each row (by business key) in the batches cleaning would read now."""
    entry = catalog.dataset(dataset)
    rows: dict[tuple[str, ...], dict[str, Any]] = {}
    header: list[str] | None = None
    for batch in selected_batches(raw_dir / dataset):
        if (batch / entry.file).is_file():
            found, header = read_raw(batch / entry.file)
            for row in found:
                rows[tuple(str(row[k]) for k in entry.business_key)] = row
    if not rows:
        raise SystemExit(f"no {dataset} in {raw_dir}: land the data first")
    return rows, header


def write_batch(raw_dir: Path, catalog: Catalog, dataset: str, rows: list[dict[str, Any]], header: list[str] | None,
                run_id: str, now: datetime, changes: Changes) -> Path:
    entry = catalog.dataset(dataset)
    landed_at = datetime.now(UTC)  # the folder says when it landed (the real clock), the rows say when they changed
    folder = batch_dir(raw_dir, dataset, landed_at, run_id)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / entry.file
    if entry.file.endswith(".csv"):
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=header or list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        text = out.getvalue()
    else:
        text = json.dumps(rows, ensure_ascii=False, indent=1) + "\n"
    partial = target.with_name(target.name + ".partial")
    partial.write_text(text, encoding="utf-8")
    partial.replace(target)
    write_manifest(folder, {
        "job_name": JOB, "run_id": run_id, "dataset": dataset, "mode": "incremental", "source": JOB, "file": entry.file,
        "rows": len(rows), "bytes": target.stat().st_size, "sha256": sha256(target), "status": "OK",
        "changes": changes.as_dict(), "changed_at": iso(now), "started_at": iso(landed_at), "finished_at": iso(datetime.now(UTC)),
    })
    return folder


def money(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(CENT, ROUND_HALF_UP)


def simulate(lake_dir: Path, seed: int | None = None, now: datetime | None = None, catalog: Catalog | None = None) -> Changes:
    catalog = catalog or load_catalog()
    rng = random.Random(seed)
    now = (now or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
    raw_dir = lake_dir / "raw"
    changes = Changes(new_run_id())

    def stamp(offset_seconds: int) -> str:
        return (now - timedelta(seconds=offset_seconds)).replace(tzinfo=None).strftime(TS)

    customers, customer_header = current_rows(raw_dir, catalog, "customers")
    products, _ = current_rows(raw_dir, catalog, "products")
    orders, order_header = current_rows(raw_dir, catalog, "orders")

    # 1. Five customers move to another city (with its state)
    people = sorted((r for r in customers.values() if r.get("city")), key=lambda r: int(r["customer_id"]))
    places = sorted({(r["city"], r["state"], r["pincode"]) for r in people if r["city"] == r["city"].strip().title()})  # well spelled
    customer_rows = []
    for n, person in enumerate(rng.sample(people, min(5, len(people)))):
        elsewhere = [p for p in places if p[0].lower() != person["city"].strip().lower()]
        if not elsewhere:
            continue
        city, state, pincode = rng.choice(elsewhere)
        moved = {**person, "city": city, "state": state, "pincode": pincode, "updated_at": stamp(60 - n)}
        changes.moved_customers[int(person["customer_id"])] = (person["city"], city)
        customer_rows.append(moved)

    # 4. Two new customers
    next_customer = max(int(r["customer_id"]) for r in customers.values()) + 1  # every customer, with a city or not
    template = people[0]
    for n in range(2):
        city, state, pincode = rng.choice(places)
        cid = next_customer + n
        customer_rows.append({**template, "customer_id": str(cid), "customer_name": f"New Customer {cid}",
                              "email": f"new.customer{cid}@example.com", "phone": "", "city": city, "state": state,
                              "pincode": pincode, "role": "customer", "is_active": "1", "created_at": stamp(50 - n),
                              "updated_at": stamp(50 - n)})
        changes.new_customers.append(cid)

    # 2. Three products cost 10% more
    product_rows = []
    sold = sorted({int(r["product_id"]) for r in orders.values()})
    catalogue = sorted(products.values(), key=lambda r: int(r["product_id"]))
    for n, product in enumerate(rng.sample(catalogue, min(3, len(catalogue)))):
        old = money(product["price"])
        new = (old * Decimal("1.10")).quantize(CENT, ROUND_HALF_UP)
        product_rows.append({**product, "price": float(new), "updated_at": stamp(40 - n)})
        changes.repriced_products[int(product["product_id"])] = (str(old), str(new))

    # 3. Ten new orders by existing customers for products that have sold before
    lines_by_product: dict[int, dict[str, Any]] = {}
    for line in sorted(orders.values(), key=lambda r: (int(r["order_id"]), int(r["line_no"]))):
        lines_by_product.setdefault(int(line["product_id"]), line)
    cities = {int(r["customer_id"]): r["city"] for r in [*people, *customer_rows]}
    newest_order = max(datetime.strptime(r["order_timestamp"], TS) for r in orders.values())
    next_order = max(int(r["order_id"]) for r in orders.values()) + 1
    order_rows = []
    existing_customers = sorted(int(r["customer_id"]) for r in people)
    for n in range(10):
        line = lines_by_product[rng.choice(sold)]
        customer = rng.choice(existing_customers)
        quantity = rng.randint(1, 3)
        unit, discount = money(line["unit_price"]), money(line["discount_per_unit"])
        placed = min(newest_order + timedelta(minutes=5 * (n + 1)), now.replace(tzinfo=None) - timedelta(minutes=1))
        order_id = next_order + n
        order_rows.append({**line, "order_id": str(order_id), "line_no": "1", "order_number": f"RH-{placed:%Y%m%d}-S{n + 1:03d}",
                           "customer_id": str(customer), "quantity": str(quantity), "unit_price": str(unit),
                           "discount_per_unit": str(discount), "line_total": str((unit - discount) * quantity),
                           "order_status": "PLACED", "source_status": "processing",
                           "shipping_city": cities.get(customer, line["shipping_city"]),
                           "order_timestamp": placed.strftime(TS), "updated_at": stamp(30 - n)})
        changes.new_orders.append(order_id)

    changes.batches["customers"] = write_batch(raw_dir, catalog, "customers", customer_rows, customer_header, changes.run_id, now, changes)
    changes.batches["products"] = write_batch(raw_dir, catalog, "products", product_rows, None, changes.run_id, now, changes)
    changes.batches["orders"] = write_batch(raw_dir, catalog, "orders", order_rows, order_header, changes.run_id, now, changes)
    return changes


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-dir", type=Path, default=settings.lake_dir)
    parser.add_argument("--seed", type=int, default=None, help="the same seed makes the same choices")
    args = parser.parse_args(argv)
    changes = simulate(args.lake_dir, args.seed)
    print("Simulated changes (landed as incremental raw batches):")
    for cid, (old, new) in changes.moved_customers.items():
        print(f"  customer {cid}: {old} → {new}")
    for pid, (old, new) in changes.repriced_products.items():
        print(f"  product {pid}: ₹{old} → ₹{new}")
    print(f"  new customers: {', '.join(map(str, changes.new_customers))}")
    print(f"  new orders: {', '.join(map(str, changes.new_orders))}")
    for dataset, folder in changes.batches.items():
        print(f"  {dataset}: {folder}")
    print("\nNext: python -m pipeline --all --mode incremental")
    return 0


if __name__ == "__main__":
    sys.exit(main())
