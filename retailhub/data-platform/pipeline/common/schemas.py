"""What each source file should look like (docs/data-dictionary.md), and type checks for it.

Ingestion only reports differences; it never changes the data.
"""

import re
from dataclasses import dataclass, field
from typing import Any

# Type names used in the expected schemas and in what is inferred from the data
BOOLEAN, INTEGER, DECIMAL, TIMESTAMP, STRING = "boolean", "integer", "decimal", "timestamp", "string"
NARROWEST_FIRST = [BOOLEAN, INTEGER, DECIMAL, TIMESTAMP, STRING]

_INTEGER = re.compile(r"-?\d+")
_DECIMAL = re.compile(r"-?\d+(\.\d+)?")
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})")
_BOOLEAN = {"0", "1", "true", "false"}


@dataclass(frozen=True)
class Dataset:
    name: str
    filename: str
    format: str  # csv, json (array of objects) or jsonl
    columns: dict[str, str]  # column -> expected type
    key: list[str]
    optional: bool = False  # only some source folders have it


def matches(value: Any, kind: str) -> bool:
    """Does a non-empty value fit the type? CSV values are text; JSON ones keep their own types."""
    if kind == STRING:
        return True
    if isinstance(value, bool):
        return kind == BOOLEAN
    if isinstance(value, int):
        return kind in (INTEGER, DECIMAL) or (kind == BOOLEAN and value in (0, 1))
    if isinstance(value, float):
        return kind == DECIMAL
    if not isinstance(value, str):
        return False
    if kind == BOOLEAN:
        return value.lower() in _BOOLEAN
    if kind == INTEGER:
        return _INTEGER.fullmatch(value) is not None
    if kind == DECIMAL:
        return _DECIMAL.fullmatch(value) is not None
    if kind == TIMESTAMP:
        return _TIMESTAMP.fullmatch(value) is not None
    return False


@dataclass
class ColumnProfile:
    """Counts what a column holds, to infer its type and spot values of the wrong type."""

    expected: str | None
    values: int = 0
    nulls: int = 0
    mismatches: int = 0
    candidates: set[str] = field(default_factory=lambda: set(NARROWEST_FIRST))

    def add(self, value: Any) -> None:
        if value is None or value == "":
            self.nulls += 1
            return
        self.values += 1
        if len(self.candidates) > 1:
            self.candidates = {kind for kind in self.candidates if matches(value, kind)} | {STRING}
        if self.expected and not matches(value, self.expected):
            self.mismatches += 1

    @property
    def inferred(self) -> str:
        if not self.values:
            return "empty"
        return next(kind for kind in NARROWEST_FIRST if kind in self.candidates)


CUSTOMERS = {"customer_id": INTEGER, "customer_name": STRING, "email": STRING, "phone": STRING, "city": STRING,
             "state": STRING, "pincode": STRING, "role": STRING, "is_active": BOOLEAN, "created_at": TIMESTAMP,
             "updated_at": TIMESTAMP}
PRODUCTS = {"product_id": INTEGER, "product_name": STRING, "slug": STRING, "sku": STRING, "brand": STRING,
            "description": STRING, "category_id": INTEGER, "category_name": STRING, "parent_category_name": STRING,
            "price": DECIMAL, "sale_price": DECIMAL, "sale_start": TIMESTAMP, "sale_end": TIMESTAMP, "active": BOOLEAN,
            "stock_quantity": INTEGER, "variant_count": INTEGER, "created_at": TIMESTAMP, "updated_at": TIMESTAMP}
ORDERS = {"order_id": INTEGER, "line_no": INTEGER, "order_number": STRING, "customer_id": INTEGER, "product_id": INTEGER,
          "variant_id": INTEGER, "sku": STRING, "quantity": INTEGER, "unit_price": DECIMAL, "discount_per_unit": DECIMAL,
          "line_total": DECIMAL, "order_status": STRING, "source_status": STRING, "shipping_city": STRING,
          "order_timestamp": TIMESTAMP, "updated_at": TIMESTAMP}
PAYMENTS = {"payment_id": STRING, "order_id": INTEGER, "order_number": STRING, "payment_method": STRING,
            "payment_status": STRING, "amount": DECIMAL, "currency": STRING, "payment_timestamp": TIMESTAMP,
            "updated_at": TIMESTAMP}
INVENTORY = {"product_id": INTEGER, "variant_id": INTEGER, "sku": STRING, "warehouse_id": STRING,
             "stock_quantity": INTEGER, "low_stock_threshold": INTEGER, "is_active": BOOLEAN, "updated_at": TIMESTAMP}
EVENTS = {"event_id": STRING, "event_type": STRING, "user_id": INTEGER, "session_id": STRING, "product_id": INTEGER,
          "page_type": STRING, "page_url": STRING, "search_query": STRING, "results_count": INTEGER,
          "device_type": STRING, "browser": STRING, "utm_source": STRING, "duration_seconds": INTEGER,
          "event_timestamp": TIMESTAMP, "updated_at": TIMESTAMP}

DATASETS: dict[str, Dataset] = {
    d.name: d
    for d in [
        Dataset("customers", "customers.csv", "csv", CUSTOMERS, ["customer_id"]),
        Dataset("products", "products.json", "json", PRODUCTS, ["product_id"]),
        Dataset("orders", "orders.csv", "csv", ORDERS, ["order_id", "line_no"]),
        Dataset("payments", "payments.csv", "csv", PAYMENTS, ["payment_id"]),
        Dataset("inventory", "inventory.csv", "csv", INVENTORY, ["variant_id", "warehouse_id"]),
        Dataset("events", "events.jsonl", "jsonl", EVENTS, ["event_id"]),
        # Only in data/dirty: the inventory in an older layout, checked against today's schema
        Dataset("inventory_legacy", "inventory_legacy.csv", "csv", INVENTORY, ["variant_id", "warehouse_id"], optional=True),
    ]
}
CORE = [name for name, d in DATASETS.items() if not d.optional]
