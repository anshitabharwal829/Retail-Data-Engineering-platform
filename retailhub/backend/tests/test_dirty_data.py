"""The dirty-data generator works on files only, so these tests need no database."""

import csv
import json

import pytest

from scripts.generate_dirty_data import generate, mojibake
from scripts.verify_exports import verify

CUSTOMERS = ["customer_id", "customer_name", "email", "phone", "city", "state", "pincode", "role", "is_active", "created_at", "updated_at"]
ORDERS = ["order_id", "line_no", "order_number", "customer_id", "product_id", "variant_id", "sku", "quantity", "unit_price",
          "discount_per_unit", "line_total", "order_status", "source_status", "shipping_city", "order_timestamp", "updated_at"]
PAYMENTS = ["payment_id", "order_id", "order_number", "payment_method", "payment_status", "amount", "currency", "payment_timestamp", "updated_at"]
INVENTORY = ["product_id", "variant_id", "sku", "warehouse_id", "stock_quantity", "low_stock_threshold", "is_active", "updated_at"]
TS = "2026-10-01T10:00:00.000000Z"


def write_csv(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def exports(tmp_path):
    """A small, clean export: 200 customers, 20 products, 400 orders of 2 lines, 3,000 events."""
    src = tmp_path / "exports"
    src.mkdir()
    write_csv(src / "customers.csv", CUSTOMERS, [
        {"customer_id": c, "customer_name": f"Person {c}", "email": f"p{c}@example.com", "phone": "", "city": "Pune",
         "state": "Maharashtra", "pincode": "411001", "role": "customer", "is_active": 1, "created_at": TS, "updated_at": TS}
        for c in range(1, 201)])
    products = [{"product_id": p, "product_name": f"Product {p}", "price": 100.0, "active": True} for p in range(1, 21)]
    (src / "products.json").write_text(json.dumps(products), encoding="utf-8")
    lines = [
        {"order_id": o, "line_no": n, "order_number": f"RH-{o}", "customer_id": o % 200 + 1, "product_id": (o + n) % 20 + 1,
         "variant_id": 1, "sku": "S", "quantity": 2, "unit_price": "100.00", "discount_per_unit": "0.00", "line_total": "200.00",
         "order_status": "DELIVERED", "source_status": "delivered", "shipping_city": "Pune", "order_timestamp": TS, "updated_at": TS}
        for o in range(1, 401) for n in (1, 2)]
    write_csv(src / "orders.csv", ORDERS, lines)
    write_csv(src / "payments.csv", PAYMENTS, [
        {"payment_id": f"PAY-{o:07d}", "order_id": o, "order_number": f"RH-{o}", "payment_method": "UPI", "payment_status": "SUCCESS",
         "amount": "400.00", "currency": "INR", "payment_timestamp": TS, "updated_at": TS} for o in range(1, 401)])
    write_csv(src / "inventory.csv", INVENTORY, [
        {"product_id": p, "variant_id": p, "sku": "S", "warehouse_id": "WH-001", "stock_quantity": 5, "low_stock_threshold": 2,
         "is_active": 1, "updated_at": TS} for p in range(1, 21)])
    with (src / "events.jsonl").open("w", encoding="utf-8") as handle:
        for e in range(3000):
            handle.write(json.dumps({"event_id": f"pv-{e}", "event_type": "page_view", "user_id": None, "session_id": "s",
                                     "product_id": None, "event_timestamp": f"2026-10-01T10:{e // 60 % 60:02d}:{e % 60:02d}.000000Z"}) + "\n")
    return src


def test_clean_files_pass_and_dirty_files_fail_the_check(exports, tmp_path):
    assert verify(exports)[1]
    generate(exports, tmp_path / "dirty", 0.05, 42)
    report, ok = verify(tmp_path / "dirty")
    assert not ok
    assert "Orphan customer_ids (orders)" in report


def test_answer_key_matches_the_files(exports, tmp_path):
    dirty = tmp_path / "dirty"
    key = generate(exports, dirty, 0.05, 42)
    by_type = key["summary"]["by_type"]
    # 800 order lines, 400 payments, 3,000 events at 5%
    assert by_type["duplicate_row"] == 16 + 8 + 60
    assert by_type["late_event"] == 60
    assert by_type["orphan_id"] == 8 + 4
    assert by_type["encoding"] == 2  # 200 customers; 20 products round to 0
    assert by_type["schema_drift"] == 1

    with (dirty / "orders.csv").open(newline="", encoding="utf-8") as handle:
        orders = list(csv.DictReader(handle))
    assert len(orders) == 800 + 16 + 8
    for change in key["injections"]:
        if change["file"] == "orders.csv":
            row = orders[change["row_index"]]
            expected = change["dirty_value"]
            assert row[change["column"]] == ("" if expected is None else str(expected))
            assert int(row["order_id"]) == change["business_key"]["order_id"]


def test_same_seed_same_output_and_other_seed_differs(exports, tmp_path):
    generate(exports, tmp_path / "a", 0.05, 42)
    generate(exports, tmp_path / "b", 0.05, 42)
    generate(exports, tmp_path / "c", 0.05, 7)
    for name in ("orders.csv", "events.jsonl", "answer_key.json"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    assert (tmp_path / "a" / "orders.csv").read_bytes() != (tmp_path / "c" / "orders.csv").read_bytes()


def test_rate_zero_changes_nothing_but_adds_received_at(exports, tmp_path):
    key = generate(exports, tmp_path / "dirty", 0.0, 42)
    assert key["summary"]["by_type"] == {"schema_drift": 1}
    assert (tmp_path / "dirty" / "orders.csv").read_bytes() == (exports / "orders.csv").read_bytes()
    first = json.loads((tmp_path / "dirty" / "events.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert first["received_at"] >= first["event_timestamp"]


def test_late_events_come_last_and_keep_their_real_time(exports, tmp_path):
    key = generate(exports, tmp_path / "dirty", 0.05, 42)
    late = [c for c in key["injections"] if c["noise_type"] == "late_event"]
    # 3,000 rows - 60 late + 60 duplicate copies are written first, then the late ones
    assert min(c["row_index"] for c in late) == 3000
    events = (tmp_path / "dirty" / "events.jsonl").read_text(encoding="utf-8").splitlines()
    last = json.loads(events[-1])
    assert last["event_timestamp"].startswith("2026-10-01")
    assert last["received_at"] >= "2026-10-02"


def test_encoding_damage_and_legacy_layout(exports, tmp_path):
    dirty = tmp_path / "dirty"
    generate(exports, dirty, 0.05, 42)
    with pytest.raises(UnicodeDecodeError):
        (dirty / "customers.csv").read_text(encoding="utf-8")  # one row holds Latin-1 bytes
    assert mojibake("Pune") == "PunÃ©"
    assert mojibake("VADODARA") == "VADÃ–DARA"
    header = (dirty / "inventory_legacy.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
    assert "warehouse_id" not in header
    assert header[-1] == "last_counted_by"


def test_rate_out_of_range(exports, tmp_path):
    with pytest.raises(ValueError):
        generate(exports, tmp_path / "dirty", 0.9, 42)
