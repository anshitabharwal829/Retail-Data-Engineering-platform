"""Data layer for the storefront: catalog (products.json), stock (inventory.csv) and
order storage (SQLite by default, MySQL when STORE_BACKEND=mysql)."""
from __future__ import annotations

import csv
import json
import random
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ingestion.common import get_logger, require_env

log = get_logger("webshop.store")

SQLITE_DDL = [
    """CREATE TABLE IF NOT EXISTS customers_web (
        customer_id INTEGER PRIMARY KEY, customer_name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
        city TEXT NOT NULL, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS orders (
        order_id INTEGER NOT NULL, customer_id INTEGER, product_id INTEGER, quantity INTEGER,
        order_amount REAL, order_status TEXT, order_timestamp TEXT)""",
    """CREATE TABLE IF NOT EXISTS payments_web (
        payment_id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, payment_method TEXT,
        payment_status TEXT, payment_amount REAL, payment_timestamp TEXT)""",
]
MYSQL_DDL = [
    """CREATE TABLE IF NOT EXISTS customers_web (
        customer_id INT AUTO_INCREMENT PRIMARY KEY, customer_name VARCHAR(120) NOT NULL,
        email VARCHAR(190) NOT NULL UNIQUE, city VARCHAR(80) NOT NULL, created_at VARCHAR(32) NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS orders (
        order_id INT NOT NULL, customer_id INT NULL, product_id INT NULL, quantity INT NULL,
        order_amount DECIMAL(12,2) NULL, order_status VARCHAR(20) NULL, order_timestamp VARCHAR(32) NULL,
        KEY idx_order_id (order_id))""",
    """CREATE TABLE IF NOT EXISTS payments_web (
        payment_id INT AUTO_INCREMENT PRIMARY KEY, order_id INT NOT NULL, payment_method VARCHAR(20),
        payment_status VARCHAR(20), payment_amount DECIMAL(12,2), payment_timestamp VARCHAR(32))""",
]
WEB_CUSTOMER_ID_BASE = 100_000  # keeps web customers clear of generated IDs (1..N)


def now_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


class Catalog:
    """Read-only product catalog backed by the generated dataset files."""

    def __init__(self, products_file: Path, inventory_file: Path | None = None) -> None:
        if not products_file.is_file():
            raise FileNotFoundError(
                f"{products_file} not found. Run: python -m datasets.generate_data")
        items = json.loads(products_file.read_text(encoding="utf-8"))
        self.products = [p for p in items if p.get("active", True)]
        self.by_id = {p["product_id"]: p for p in self.products}
        self.stock: dict[int, int] = {}
        if inventory_file and inventory_file.is_file():
            with inventory_file.open(newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    try:
                        q = int(r["stock_quantity"])
                    except ValueError:
                        continue
                    self.stock[int(r["product_id"])] = self.stock.get(int(r["product_id"]), 0) + max(q, 0)
        self.categories = sorted({p["category"] for p in self.products})

    def stock_for(self, product_id: int) -> int | None:
        return self.stock.get(product_id) if self.stock else None

    def search(self, q: str = "", category: str = "", sort: str = "", page: int = 1,
               per_page: int = 12) -> tuple[list[dict[str, Any]], int]:
        items = self.products
        if category:
            items = [p for p in items if p["category"] == category]
        if q:
            ql = q.lower()
            items = [p for p in items if ql in p["product_name"].lower()]
        if sort == "price_asc":
            items = sorted(items, key=lambda p: p["price"])
        elif sort == "price_desc":
            items = sorted(items, key=lambda p: -p["price"])
        total = len(items)
        start = (max(page, 1) - 1) * per_page
        return items[start:start + per_page], total


class OrderStore:
    """Persists customers, orders and payments; schema matches the plan's orders table."""

    def __init__(self, backend: str = "sqlite", sqlite_path: str = "data_out/webshop.db") -> None:
        self.backend = backend
        self._lock = threading.Lock()
        if backend == "sqlite":
            Path(sqlite_path).parent.mkdir(parents=True, exist_ok=True)
            self._sqlite_path = sqlite_path
            self.ph = "?"
            ddl = SQLITE_DDL
        elif backend == "mysql":
            self.ph = "%s"
            ddl = MYSQL_DDL
        else:
            raise ValueError(f"Unknown STORE_BACKEND {backend!r} (use sqlite or mysql)")
        with self.conn() as c:
            cur = c.cursor()
            for stmt in ddl:
                cur.execute(stmt)
            cur.close()

    @contextmanager
    def conn(self) -> Iterator[Any]:
        if self.backend == "sqlite":
            c = sqlite3.connect(self._sqlite_path)
        else:
            import mysql.connector
            e = require_env("MYSQL_HOST", "MYSQL_PORT", "MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD")
            c = mysql.connector.connect(host=e["MYSQL_HOST"], port=int(e["MYSQL_PORT"]),
                                        database=e["MYSQL_DATABASE"], user=e["MYSQL_USER"],
                                        password=e["MYSQL_PASSWORD"])
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def place_order(self, name: str, email: str, city: str, lines: list[tuple[dict[str, Any], int]],
                    method: str, fail_rate: float = 0.1, rng: random.Random | None = None) -> dict[str, Any]:
        """Create/find the customer, one order row per cart line, and one payment per order."""
        rng = rng or random.Random()
        ph = self.ph
        ts = now_utc()
        with self._lock, self.conn() as c:
            cur = c.cursor()
            cur.execute(f"SELECT customer_id FROM customers_web WHERE email = {ph}", (email,))
            row = cur.fetchone()
            if row:
                customer_id = row[0]
            else:
                if self.backend == "sqlite":
                    cur.execute(
                        f"SELECT COALESCE(MAX(customer_id), {int(WEB_CUSTOMER_ID_BASE)}) + 1 FROM customers_web")
                    customer_id = cur.fetchone()[0]
                    cur.execute(f"INSERT INTO customers_web VALUES ({','.join([ph]*5)})",
                                (customer_id, name, email, city, ts))
                else:
                    cur.execute(f"INSERT INTO customers_web (customer_name,email,city,created_at) "
                                f"VALUES ({ph},{ph},{ph},{ph})", (name, email, city, ts))
                    customer_id = cur.lastrowid + WEB_CUSTOMER_ID_BASE
            cur.execute("SELECT COALESCE(MAX(order_id), 1000000) FROM orders")
            next_id = cur.fetchone()[0] + 1  # web orders start at 1,000,001, clear of generated IDs
            status = "PLACED" if rng.random() >= fail_rate else "FAILED"
            order_ids, total = [], 0.0
            for product, qty in lines:
                amount = round(product["price"] * qty, 2)
                total += amount
                order_status = "PLACED" if status == "PLACED" else "CANCELLED"
                cur.execute(f"INSERT INTO orders VALUES ({','.join([ph]*7)})",
                            (next_id, customer_id, product["product_id"], qty, amount, order_status, ts))
                pay_status = "SUCCESS" if status == "PLACED" else "FAILED"
                cur.execute(f"INSERT INTO payments_web (order_id,payment_method,payment_status,"
                            f"payment_amount,payment_timestamp) VALUES ({','.join([ph]*5)})",
                            (next_id, method, pay_status, amount, ts))
                order_ids.append(next_id)
                next_id += 1
            cur.close()
        log.info("order(s) %s placed for customer %s, total %.2f, payment %s",
                 order_ids, customer_id, total, "SUCCESS" if status == "PLACED" else "FAILED")
        return {"order_ids": order_ids, "customer_id": customer_id, "total": round(total, 2),
                "paid": status == "PLACED"}

    def orders_for(self, order_ids: list[int]) -> list[tuple]:
        if not order_ids:
            return []
        with self.conn() as c:
            cur = c.cursor()
            cur.execute(f"SELECT order_id, product_id, quantity, order_amount, order_status FROM orders "
                        f"WHERE order_id IN ({','.join([self.ph]*len(order_ids))}) ORDER BY order_id", tuple(order_ids))
            rows = cur.fetchall()
            cur.close()
            return rows


class EventLog:
    """Append-only JSONL web-event log (matches the website-events dataset)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, event_type: str, user_id: Any, product_id: int | None = None) -> None:
        import uuid
        rec = {"event_id": f"web-{uuid.uuid4().hex[:12]}", "user_id": user_id, "event_type": event_type,
               "product_id": product_id, "event_timestamp": now_utc()}
        with self._lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
