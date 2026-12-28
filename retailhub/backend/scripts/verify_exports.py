"""Check that the six exported files agree with each other (phase B1).

    docker compose exec backend python -m scripts.verify_exports                  # $DATA_DIR/exports
    docker compose exec backend python -m scripts.verify_exports --input-dir /data/dirty

Standard library only. Exits with 1 if a check fails, so it also shows how much is wrong with
the dirty files.
"""

import argparse
import csv
import json
import os
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))

# R11: real mail providers. Exports rewrite these to example.com; the simulator's typo domains
# (gmai.com, yahoo.co, ...) are not real providers and stay, so the pipeline can find them.
REAL_EMAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "ymail.com", "rocketmail.com",
    "outlook.com", "outlook.in", "hotmail.com", "live.com", "msn.com", "rediffmail.com", "protonmail.com",
    "proton.me", "icloud.com", "me.com", "mac.com", "aol.com", "zoho.com", "gmx.com", "mail.com",
    "yandex.com", "mailinator.com",
})
# Domains a person can keep: the reserved example domains and the simulator's deliberate typos
SAFE_EMAIL_DOMAINS = frozenset({
    "example.com", "example.org", "example.net",
    "gmai.com", "gmial.com", "gmail.con", "gmaill.com", "yaho.com", "yahooo.com", "yahoo.co",
    "rediffmai.com", "redifmail.com", "outlok.com", "outlook.cm", "hotmial.com", "hotmail.co",
})


def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].strip().lower() if "@" in email else ""


def read_csv(path: Path) -> Iterator[dict[str, str]]:
    # errors="replace": a dirty file may hold bytes that are not UTF-8; count them, don't crash
    with path.open(newline="", encoding="utf-8", errors="replace") as handle:
        yield from csv.DictReader(handle)


def read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def as_id(value: Any) -> str | None:
    """IDs compared as text, so 57 (JSON) and "57" (CSV) match. Empty means missing."""
    return None if value in (None, "") else str(value)


def verify(input_dir: Path) -> tuple[str, bool]:
    customer_rows = list(read_csv(input_dir / "customers.csv"))
    customers = {as_id(r["customer_id"]) for r in customer_rows}
    real_emails = sum(email_domain(r["email"]) in REAL_EMAIL_DOMAINS for r in customer_rows)
    with (input_dir / "products.json").open(encoding="utf-8", errors="replace") as handle:
        products = json.load(handle)
    product_ids = {as_id(p["product_id"]) for p in products}

    order_lines = 0
    order_ids: set[str | None] = set()
    line_keys: Counter[tuple[str | None, str | None]] = Counter()
    orphan_customers = orphan_products = 0
    for r in read_csv(input_dir / "orders.csv"):
        order_lines += 1
        order_ids.add(as_id(r["order_id"]))
        line_keys[(as_id(r["order_id"]), as_id(r["line_no"]))] += 1
        orphan_customers += as_id(r["customer_id"]) not in customers
        orphan_products += as_id(r["product_id"]) not in product_ids

    payments = 0
    payment_keys: Counter[str | None] = Counter()
    orphan_orders = 0
    for r in read_csv(input_dir / "payments.csv"):
        payments += 1
        payment_keys[as_id(r["payment_id"])] += 1
        orphan_orders += as_id(r["order_id"]) not in order_ids

    inventory = 0
    inventory_orphans = 0
    for r in read_csv(input_dir / "inventory.csv"):
        inventory += 1
        inventory_orphans += as_id(r["product_id"]) not in product_ids

    events = 0
    event_keys: Counter[str | None] = Counter()
    event_orphan_products = event_orphan_users = 0
    for e in read_jsonl(input_dir / "events.jsonl"):
        events += 1
        event_keys[as_id(e["event_id"])] += 1
        product, user = as_id(e.get("product_id")), as_id(e.get("user_id"))
        event_orphan_products += product is not None and product not in product_ids
        event_orphan_users += user is not None and user not in customers

    def duplicates(counter: Counter[Any]) -> int:
        return sum(n - 1 for n in counter.values() if n > 1)

    # (label, problem count) -- each must be 0
    checks = [
        ("Real email domains (R11)", real_emails),
        ("Orphan customer_ids (orders)", orphan_customers),
        ("Orphan product_ids (orders)", orphan_products),
        ("Orphan order_ids (payments)", orphan_orders),
        ("Orphan product_ids (inventory)", inventory_orphans),
        ("Orphan product_ids (events)", event_orphan_products),
        ("Orphan user_ids (events)", event_orphan_users),
        ("Duplicate order lines", duplicates(line_keys)),
        ("Duplicate payment_ids", duplicates(payment_keys)),
        ("Duplicate event_ids", duplicates(event_keys)),
    ]
    # (label, holds) -- shape of the data
    sanity = [
        ("More order lines than orders", order_lines >= len(order_ids)),
        ("One payment per order", payments == len(order_ids)),
        ("More events than orders", events > len(order_ids)),
    ]

    lines = [
        "Dataset Consistency Check",
        "=========================",
        f"{'customers.csv':<31}: {len(customers):,} rows",
        f"{'products.json':<31}: {len(products):,} rows",
        f"{'orders.csv':<31}: {order_lines:,} rows ({len(order_ids):,} unique orders)",
        f"{'payments.csv':<31}: {payments:,} rows",
        f"{'inventory.csv':<31}: {inventory:,} rows",
        f"{'events.jsonl':<31}: {events:,} rows",
    ]
    lines += [f"{label:<31}: {count:,} {'✓' if count == 0 else '✗'}" for label, count in checks]
    lines += [f"{label:<31}: {'✓' if holds else '✗'}" for label, holds in sanity]
    ok = all(count == 0 for _, count in checks) and all(holds for _, holds in sanity)
    lines.append("All checks passed" if ok else "Some checks FAILED")
    return "\n".join(lines), ok


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input-dir", type=Path, default=DATA_DIR / "exports")
    args = parser.parse_args()
    report, ok = verify(args.input_dir)
    print(report)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
