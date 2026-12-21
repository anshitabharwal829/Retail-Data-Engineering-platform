"""Seeded synthetic data generator for the retail platform (fictional data only).

Usage:
    python -m datasets.generate_data --customers 1000 --products 200 --orders 5000 \
        --dirty-rate 0.05 --seed 42 [--load-mysql]
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ingestion.common import get_logger, load_env, require_env

log = get_logger("generate_data")

# country -> cities, and relative customer weight (US/India heavy, like the dashboard reference)
GEO: dict[str, tuple[list[str], int]] = {
    "United States": (["New York", "Chicago", "Austin", "Seattle"], 38),
    "India": (["Delhi", "Mumbai", "Bengaluru", "Chennai", "Pune"], 28),
    "United Kingdom": (["London", "Manchester", "Leeds"], 12),
    "Germany": (["Berlin", "Munich", "Hamburg"], 11),
    "Brazil": (["Sao Paulo", "Rio de Janeiro"], 11),
}
COUNTRIES = list(GEO)
COUNTRY_W = [GEO[c][1] for c in COUNTRIES]
CATEGORIES = ["Electronics", "Books", "Home", "Clothing", "Toys", "Sports", "Grocery"]
ORDER_STATUS = ["PLACED", "SHIPPED", "DELIVERED", "CANCELLED", "RETURNED"]
ORDER_W = [10, 20, 55, 10, 5]
PAY_STATUS = ["SUCCESS", "FAILED", "PENDING", "REFUNDED"]
PAY_METHODS = ["CARD", "UPI", "NETBANKING", "COD", "WALLET"]
EVENT_TYPES = ["page_view", "search", "add_to_cart", "remove_from_cart", "purchase"]
FIRST = ["Aarav", "Diya", "Vihaan", "Anaya", "Kabir", "Isha", "Rohan", "Meera", "Arjun", "Sara"]
LAST = ["Sharma", "Verma", "Iyer", "Khan", "Patel", "Nair", "Singh", "Das", "Reddy", "Gupta"]
NOUNS = ["Headphones", "Notebook", "Lamp", "T-Shirt", "Puzzle", "Yoga Mat", "Coffee", "Speaker", "Backpack", "Bottle"]
ORPHAN_ID = 9_000_000


@dataclass
class GenConfig:
    customers: int = 1000
    products: int = 200
    orders: int = 5000
    dirty_rate: float = 0.05
    seed: int = 42
    out_dir: Path = Path("datasets")
    start_year: int = 2024
    years: int = 3

    def validate(self) -> None:
        if min(self.customers, self.products, self.orders) < 1:
            raise ValueError("customers, products and orders must be >= 1")
        if not 0.0 <= self.dirty_rate <= 1.0:
            raise ValueError("dirty_rate must be between 0 and 1")
        if self.years < 1:
            raise ValueError("years must be >= 1")


def _ts(rng: random.Random, start: datetime, days: int = 330) -> datetime:
    return start + timedelta(seconds=rng.randint(0, days * 86400))


def _span_ts(rng: random.Random, cfg: "GenConfig") -> datetime:
    """Random timestamp spread across cfg.years calendar years from Jan 1 of start_year."""
    start = datetime(cfg.start_year, 1, 1)
    end = datetime(cfg.start_year + cfg.years, 1, 1) - timedelta(seconds=1)
    return start + timedelta(seconds=rng.randint(0, int((end - start).total_seconds())))


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _mangle_city(rng: random.Random, city: str) -> str:
    return rng.choice([city.lower(), city.upper(), city])


def generate(cfg: GenConfig) -> dict[str, list[dict[str, Any]]]:
    """Generate all six datasets in memory. Deterministic for a given config."""
    cfg.validate()
    rng = random.Random(cfg.seed)
    dirty = lambda: rng.random() < cfg.dirty_rate  # noqa: E731

    base = datetime(cfg.start_year, 1, 1)
    customers = []
    for cid in range(1, cfg.customers + 1):
        country = rng.choices(COUNTRIES, COUNTRY_W)[0]
        city = rng.choice(GEO[country][0])
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        customers.append({
            "customer_id": cid,
            "customer_name": name,
            "email": f"user{cid}@example.com",
            "city": _mangle_city(rng, city) if dirty() else city,
            "country": country,
            "created_at": _fmt(_ts(rng, base - timedelta(days=365))),
        })

    products = []
    for pid in range(1, cfg.products + 1):
        products.append({
            "product_id": pid,
            "product_name": f"{rng.choice(NOUNS)} {pid}",
            "category": rng.choice(CATEGORIES),
            "price": round(rng.uniform(50, 5000), 2),
            "active": rng.random() > 0.05,
        })
    price = {p["product_id"]: p["price"] for p in products}

    orders = []
    for oid in range(1, cfg.orders + 1):
        pid = rng.randint(1, cfg.products)
        qty = rng.randint(1, 5)
        row: dict[str, Any] = {
            "order_id": oid,
            "customer_id": rng.randint(1, cfg.customers),
            "product_id": pid,
            "quantity": qty,
            "order_amount": round(price[pid] * qty, 2),
            "order_status": rng.choices(ORDER_STATUS, ORDER_W)[0],
            "order_timestamp": _fmt(_span_ts(rng, cfg)),
        }
        if dirty():
            row["order_amount"] = None
        if dirty():
            row["order_timestamp"] = rng.choice(["2026-13-45 99:00:00", "not-a-date", "31/02/2026"])
        if dirty():
            row["customer_id"] = ORPHAN_ID + rng.randint(0, 99)
        if dirty():
            row["product_id"] = ORPHAN_ID + rng.randint(0, 99)
        orders.append(row)
    # duplicate order IDs: re-emit some rows (true duplicates and conflicting ones)
    dups = []
    for row in orders:
        if dirty():
            d = dict(row)
            if rng.random() < 0.5:
                d["order_amount"] = None if d["order_amount"] is None else round(d["order_amount"] * 1.1, 2)
            dups.append(d)
    orders.extend(dups)
    rng.shuffle(orders)

    payments = []
    pay_id = 1
    seen: set[int] = set()
    for row in orders:
        if row["order_id"] in seen:
            continue
        seen.add(row["order_id"])
        if rng.random() < 0.08:  # some orders have no payment yet
            continue
        status = rng.choices(PAY_STATUS, [75, 10, 10, 5])[0]
        amount = row["order_amount"] if row["order_amount"] is not None else round(rng.uniform(50, 5000), 2)
        ts = _span_ts(rng, cfg)
        payments.append({
            "payment_id": pay_id,
            "order_id": row["order_id"],
            "payment_method": rng.choice(PAY_METHODS),
            "payment_status": status,
            "payment_amount": amount if not dirty() else None,
            "payment_timestamp": _fmt(ts) if not dirty() else "bad-timestamp",
        })
        pay_id += 1
    for _ in range(int(len(payments) * cfg.dirty_rate)):  # orphan payments
        payments.append({
            "payment_id": pay_id, "order_id": ORPHAN_ID + rng.randint(0, 999),
            "payment_method": rng.choice(PAY_METHODS), "payment_status": "SUCCESS",
            "payment_amount": round(rng.uniform(50, 5000), 2),
            "payment_timestamp": _fmt(_span_ts(rng, cfg)),
        })
        pay_id += 1

    inventory = []
    for pid in range(1, cfg.products + 1):
        for wh in range(1, rng.randint(1, 3) + 1):
            qty = rng.randint(0, 500)
            inventory.append({
                "product_id": pid,
                "stock_quantity": -rng.randint(1, 20) if dirty() else qty,
                "warehouse_id": f"WH{wh}",
                "updated_at": _fmt(_span_ts(rng, cfg)),
            })

    events = []
    for eid in range(1, cfg.orders * 2 + 1):
        events.append({
            "event_id": f"evt-{eid}",
            "user_id": rng.randint(1, cfg.customers) if not dirty() else None,
            "event_type": rng.choice(EVENT_TYPES),
            "product_id": rng.randint(1, cfg.products) if not dirty() else ORPHAN_ID,
            "event_timestamp": _fmt(_span_ts(rng, cfg)),
        })

    return {"customers": customers, "products": products, "orders": orders,
            "payments": payments, "inventory": inventory, "website-events": events}


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


ORDERS_DDL = """CREATE TABLE IF NOT EXISTS orders (
  order_id INT NOT NULL,
  customer_id INT NULL,
  product_id INT NULL,
  quantity INT NULL,
  order_amount DECIMAL(12,2) NULL,
  order_status VARCHAR(20) NULL,
  order_timestamp VARCHAR(32) NULL,
  KEY idx_order_id (order_id)
) ENGINE=InnoDB;"""


def _sql_val(v: Any) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def write_mysql_seed(path: Path, orders: list[dict[str, Any]]) -> None:
    cols = list(orders[0].keys())
    with path.open("w", encoding="utf-8") as fh:
        fh.write("DROP TABLE IF EXISTS orders;\n" + ORDERS_DDL + "\n")
        for i in range(0, len(orders), 500):
            vals = ",\n".join("(" + ",".join(_sql_val(r[c]) for c in cols) + ")" for r in orders[i:i + 500])
            fh.write(f"INSERT INTO orders ({','.join(cols)}) VALUES\n{vals};\n")


def write_all(data: dict[str, list[dict[str, Any]]], out: Path) -> None:
    _write_csv(out / "customers" / "customers.csv", data["customers"])
    _write_csv(out / "payments" / "payments.csv", data["payments"])
    _write_csv(out / "inventory" / "inventory.csv", data["inventory"])
    (out / "products").mkdir(parents=True, exist_ok=True)
    (out / "products" / "products.json").write_text(json.dumps(data["products"], indent=2), encoding="utf-8")
    (out / "website-events").mkdir(parents=True, exist_ok=True)
    with (out / "website-events" / "events.jsonl").open("w", encoding="utf-8") as fh:
        for e in data["website-events"]:
            fh.write(json.dumps(e) + "\n")
    _write_csv(out / "orders" / "orders.csv", data["orders"])  # file copy; mysql_extractor can overwrite it
    write_mysql_seed(out / "mysql_seed.sql", data["orders"])
    for name, rows in data.items():
        log.info("wrote %-15s %6d rows", name, len(rows))


def load_mysql(orders: list[dict[str, Any]]) -> None:
    """Create and fill the orders table in the MySQL from .env settings."""
    import mysql.connector

    load_env()
    c = require_env("MYSQL_HOST", "MYSQL_PORT", "MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD")
    conn = mysql.connector.connect(host=c["MYSQL_HOST"], port=int(c["MYSQL_PORT"]),
                                   database=c["MYSQL_DATABASE"], user=c["MYSQL_USER"],
                                   password=c["MYSQL_PASSWORD"])
    try:
        cur = conn.cursor()
        cur.execute("DROP TABLE IF EXISTS orders")
        cur.execute(ORDERS_DDL)
        cols = list(orders[0].keys())
        sql = f"INSERT INTO orders ({','.join(cols)}) VALUES ({','.join(['%s'] * len(cols))})"
        cur.executemany(sql, [tuple(r[c] for c in cols) for r in orders])
        conn.commit()
        log.info("loaded %d orders into MySQL", len(orders))
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--customers", type=int, default=1000)
    p.add_argument("--products", type=int, default=200)
    p.add_argument("--orders", type=int, default=5000)
    p.add_argument("--dirty-rate", type=float, default=0.05)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--start-year", type=int, default=2024)
    p.add_argument("--years", type=int, default=3, help="number of calendar years of history")
    p.add_argument("--out-dir", type=Path, default=Path("datasets"))
    p.add_argument("--load-mysql", action="store_true", help="also load orders into MySQL")
    a = p.parse_args(argv)
    cfg = GenConfig(a.customers, a.products, a.orders, a.dirty_rate, a.seed, a.out_dir, a.start_year, a.years)
    try:
        data = generate(cfg)
        write_all(data, cfg.out_dir)
        if a.load_mysql:
            load_mysql(data["orders"])
    except Exception as exc:  # noqa: BLE001
        log.error("generation failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
