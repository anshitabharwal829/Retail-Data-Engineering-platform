"""Each cleaning job on a small raw batch with known defects: what is kept, what is rejected and why."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pyspark.sql import SparkSession

from pipeline.cleaning import CLEANERS, BaseCleaner, CleanResult
from pipeline.cleaning.__main__ import main
from pipeline.cleaning.base_cleaner import selected_batches
from pipeline.cleaning.clean_customers import CustomersCleaner
from pipeline.cleaning.clean_events import EventsCleaner
from pipeline.cleaning.clean_inventory import InventoryCleaner
from pipeline.cleaning.clean_orders import OrdersCleaner
from pipeline.cleaning.clean_payments import PaymentsCleaner
from pipeline.cleaning.clean_products import ProductsCleaner
from pipeline.tests.lake_fixtures import csv_text, land, read_rows
from scripts.export_data import COLUMNS

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
T1, T2, T3 = "2026-12-01T10:00:00.000000Z", "2026-12-01T11:00:00.000000Z", "2026-12-01T12:00:00.000000Z"


def run(spark: SparkSession, cleaner: type[BaseCleaner], tmp: Path, run_id: str = "run-1") -> tuple[CleanResult, list[dict[str, Any]], dict[int, dict[str, Any]]]:
    result = cleaner(now=NOW).run(spark, tmp / "raw", tmp / "processed", tmp / "rejected", run_id)
    assert result.status == "OK", result.error
    assert result.output_file is not None and result.reject_file is not None
    rejected = {int(r["source_row"]): r for r in read_rows(result.reject_file)}
    return result, read_rows(result.output_file), rejected


def customer(i: int | str | None, **change: Any) -> dict[str, Any]:
    return {"customer_id": i, "customer_name": f"Person {i}", "email": f"p{i}@example.com", "phone": "", "city": "Pune", "state": "MH",
            "pincode": "411001", "role": "customer", "is_active": 1, "created_at": T1, "updated_at": T2, **change}


def product(i: int, **change: Any) -> dict[str, Any]:
    return {"product_id": i, "product_name": f"Product {i}", "slug": f"p-{i}", "sku": f"RH-{i}", "brand": "B", "description": None,
            "category_id": 1, "category_name": "Fitness", "parent_category_name": None, "price": 100.0, "sale_price": None,
            "sale_start": None, "sale_end": "2027-03-01T00:00:00.000000Z", "active": True, "stock_quantity": 5, "variant_count": 1,
            "created_at": T1, "updated_at": T2, **change}


def order(order_id: int | str | None, line_no: int = 1, **change: Any) -> dict[str, Any]:
    return {"order_id": order_id, "line_no": line_no, "order_number": f"RH-{order_id}", "customer_id": 1, "product_id": 10,
            "variant_id": 100, "sku": "RH-10-01", "quantity": 2, "unit_price": "339.00", "discount_per_unit": "33.90",
            "line_total": "610.20", "order_status": "DELIVERED", "source_status": "delivered", "shipping_city": "delhi",
            "order_timestamp": T1, "updated_at": T2, **change}


def payment(order_id: int, **change: Any) -> dict[str, Any]:
    return {"payment_id": f"PAY-{order_id:07d}", "order_id": order_id, "order_number": f"RH-{order_id}", "payment_method": "UPI",
            "payment_status": "SUCCESS", "amount": "610.20", "currency": "INR", "payment_timestamp": T1, "updated_at": T2, **change}


def event(i: int, **change: Any) -> dict[str, Any]:
    return {"event_id": f"pv-{i}", "event_type": "page_view", "user_id": None, "session_id": "s-1", "product_id": None,
            "page_type": "home", "page_url": "/", "search_query": None, "results_count": None, "device_type": "mobile",
            "browser": "Chrome", "utm_source": None, "duration_seconds": 5, "event_timestamp": T1, "updated_at": T2, **change}


def land_references(raw: Path) -> None:
    land(raw, "customers", "customers.csv", csv_text(COLUMNS["customers"], [customer(1), customer(2)]))
    land(raw, "products", "products.json", json.dumps([product(10), product(11)]))


def test_customers(spark: SparkSession, tmp_path: Path) -> None:
    rows = [customer(1, city="bombay"), customer(None), customer("C-3"), customer(4, city="PunÃ©"), customer(5, city="LATIN1"),
            customer(6, created_at="1970-01-01T00:00:00.000000Z"), customer(7, email="real.person@gmail.com"),
            customer(8, role="admin"), customer(9, email=None), customer(10, city="  new delhi "),
            customer(10, city="DELHI", updated_at=T3), customer(12, city="Pun\ufffd", customer_name="Zoë Café")]
    text = csv_text(COLUMNS["customers"], rows).encode("utf-8").replace(b"LATIN1", "Puné".encode("latin-1"))
    land(tmp_path / "raw", "customers", "customers.csv", text)
    result, valid, rejected = run(spark, CustomersCleaner, tmp_path)

    by_id = {r["customer_id"]: r for r in valid}
    # R10, ENC01 repaired (mojibake and raw Latin-1 bytes), R08 kept the later row 10
    assert {k: (r["city"], r["encoding_repaired"]) for k, r in by_id.items()} == {
        "1": ("Mumbai", "false"), "4": ("Puné", "true"), "5": ("Puné", "true"), "10": ("Delhi", "false")}
    assert {row: r["rule_id"] for row, r in rejected.items()} == {
        1: "R01", 2: "SCH01", 5: "R07", 6: "R11", 7: "SCH03", 8: "SCH02", 11: "ENC01"}
    assert rejected[1]["reject_reason"] == "Missing customer_id"
    assert rejected[2]["reject_reason"] == "customer_id is not an integer: 'C-3'"
    assert rejected[11]["reject_reason"].startswith("Encoding damage in city that cannot be repaired")  # a real U+FFFD
    assert rejected[11]["customer_name"] == "Zoë Café"  # real UTF-8 survives the byte-safe read
    assert rejected[1]["source_file"].endswith("customers.csv") and rejected[1]["run_id"] == "run-1" and rejected[1]["rejected_at"]
    assert result.reconciliation is not None and result.reconciliation.as_dict() == {
        "dataset": "customers", "input_rows": 12, "valid_rows": 4, "rejected_rows": 7, "duplicates_removed": 1, "balanced": True}
    assert valid[0]["is_active"] == "true" and valid[0]["updated_at"] == T2 and valid[0]["run_id"] == "run-1"


def test_products(spark: SparkSession, tmp_path: Path) -> None:
    items = [product(1), product(2, price=-1.0), product(3, product_name="YÃ¶ga Mat"), product(4, stock_quantity=-2),
             product(5, price="free"), product(1, updated_at=T3, price=90.0)]
    land(tmp_path / "raw", "products", "products.json", json.dumps(items))
    result, valid, rejected = run(spark, ProductsCleaner, tmp_path)
    assert [(r["product_id"], r["price"], r["product_name"], r["encoding_repaired"]) for r in valid] == [
        ("1", "90.00", "Product 1", "false"), ("3", "100.00", "Yöga Mat", "true")]  # ENC01 repaired; Parquet values read as text
    assert {row: r["rule_id"] for row, r in rejected.items()} == {1: "R04", 3: "R12", 4: "SCH01"}
    assert valid[0]["sale_end"] == "2027-03-01T00:00:00.000000Z"  # a sale may end in the future: not R07


def test_orders_r09_and_the_other_rules(spark: SparkSession, tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    land_references(raw)
    rows = [order(1), order(2, line_total=None), order(3, line_total="0.00", unit_price=None), order(4, customer_id=999),
            order(5, order_status="PARTIAL"), order(6, order_status=None), order(7, quantity=0), order(8, unit_price="-5.00"),
            order(9, order_timestamp="2099-01-01T00:00:00.000000Z"), order(None), order(1, updated_at=T3),
            order(12, shipping_city="bombay", product_id=777), order(13, line_total="0.00", quantity=3, unit_price="99.99", discount_per_unit="0.00")]
    land(raw, "orders", "orders.csv", csv_text(COLUMNS["orders"], rows))
    result, valid, rejected = run(spark, OrdersCleaner, tmp_path)

    by_id = {r["order_id"]: r for r in valid}
    assert sorted(by_id) == ["1", "13", "2"]
    assert by_id["1"]["updated_at"] == T3 and by_id["1"]["amount_recalculated"] == "false"
    assert (by_id["2"]["line_total"], by_id["2"]["amount_recalculated"]) == ("610.20", "true")  # 2 × (339.00 − 33.90)
    assert (by_id["13"]["line_total"], by_id["13"]["amount_recalculated"]) == ("299.97", "true")
    assert by_id["1"]["shipping_city"] == "Delhi"
    assert {row: (r["rule_id"], r["reject_code"]) for row, r in rejected.items()} == {
        2: ("R09", "MISSING_AMOUNT"), 3: ("R02", "ORPHAN_ID"), 4: ("R05", "INVALID_STATUS"), 5: ("R05", "INVALID_STATUS"),
        6: ("R03", "BAD_QUANTITY"), 7: ("R04", "NEGATIVE_AMOUNT"), 8: ("R07", "BAD_TIMESTAMP"), 9: ("R01", "NULL_KEY"),
        11: ("R02", "ORPHAN_ID")}
    assert rejected[2]["line_total"] == "0.00" and rejected[2]["unit_price"] == ""  # rejected rows keep the raw values
    assert rejected[3]["reject_reason"] == "customer_id 999 does not exist in customers"
    assert rejected[11]["reject_reason"] == "product_id 777 does not exist in products"
    assert result.recalculated == 2
    assert result.reconciliation is not None and result.reconciliation.balanced and result.reconciliation.duplicates_removed == 1


def test_orders_without_references_skip_r02(spark: SparkSession, tmp_path: Path) -> None:
    land(tmp_path / "raw", "orders", "orders.csv", csv_text(COLUMNS["orders"], [order(1, customer_id=999)]))
    result, valid, rejected = run(spark, OrdersCleaner, tmp_path)
    assert len(valid) == 1 and not rejected
    assert any("R02 not checked for customer_id" in n for n in result.notes)


def test_payments(spark: SparkSession, tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    land(raw, "orders", "orders.csv", csv_text(COLUMNS["orders"], [order(1), order(2), order(3), order(4)]))
    rows = [payment(1), payment(2, amount=None), payment(3, amount="0.00"), payment(4, payment_status="UNKNOWN"),
            payment(9), payment(1, updated_at=T3, payment_status="REFUNDED"), payment(4, payment_id=None)]
    land(raw, "payments", "payments.csv", csv_text(COLUMNS["payments"], rows))
    result, valid, rejected = run(spark, PaymentsCleaner, tmp_path)
    assert [(r["payment_id"], r["payment_status"]) for r in valid] == [("PAY-0000001", "REFUNDED")]
    assert {row: r["rule_id"] for row, r in rejected.items()} == {1: "R09", 2: "R09", 3: "R06", 4: "R02", 6: "R01"}
    assert result.reconciliation is not None and result.reconciliation.balanced


def test_events_keep_late_arrivals(spark: SparkSession, tmp_path: Path) -> None:
    late = event(3, received_at="2026-12-06T09:00:00.000000Z")  # five days after it happened
    lines = [event(1, received_at=T1), event(2, event_type="add_to_cart"), late, event(4, event_timestamp="1970-01-01T00:00:00.000000Z"),
             event(1, event_timestamp="2026-12-01T10:00:00.250000Z", received_at=T2)]
    text = "\n".join(json.dumps(e) for e in lines[:2]) + '\n{"event_id": "pv-9", "event_ty\n' + "\n".join(json.dumps(e) for e in lines[2:]) + "\n"
    land(tmp_path / "raw", "events", "events.jsonl", text)
    result, valid, rejected = run(spark, EventsCleaner, tmp_path)
    kept = {e["event_id"]: e for e in valid}
    assert sorted(kept) == ["pv-1", "pv-3"]
    assert kept["pv-3"]["received_at"] == "2026-12-06T09:00:00.000000Z"  # late, and kept as it is
    assert kept["pv-1"]["received_at"] == T2  # R08: the later of the two copies
    assert {row: r["rule_id"] for row, r in rejected.items()} == {1: "R13", 2: "SCH01", 4: "R07"}
    assert rejected[2]["reject_code"] == "MALFORMED_RECORD"
    assert result.reconciliation is not None and result.reconciliation.as_dict()["duplicates_removed"] == 1


def test_events_without_received_at(spark: SparkSession, tmp_path: Path) -> None:
    land(tmp_path / "raw", "events", "events.jsonl", json.dumps(event(1)) + "\n")
    _, valid, rejected = run(spark, EventsCleaner, tmp_path)
    assert valid[0]["received_at"] is None and not rejected  # the column is always there, empty for the clean files


def test_inventory_maps_the_legacy_layout(spark: SparkSession, tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    current = [{"product_id": 1, "variant_id": 1, "sku": "A", "warehouse_id": "WH-001", "stock_quantity": 5, "low_stock_threshold": 2,
                "is_active": 1, "updated_at": T2},
               {"product_id": 2, "variant_id": 2, "sku": "B", "warehouse_id": "WH-001", "stock_quantity": -1, "low_stock_threshold": 2,
                "is_active": 1, "updated_at": T2}]
    legacy_columns = [c for c in COLUMNS["inventory"] if c != "warehouse_id"] + ["last_counted_by"]
    legacy = [{**{k: v for k, v in r.items() if k != "warehouse_id"}, "last_counted_by": "audit-team"} for r in current]
    legacy.append({"product_id": 3, "variant_id": 3, "sku": "C", "stock_quantity": 9, "low_stock_threshold": 2, "is_active": 1,
                   "updated_at": T1, "last_counted_by": "night-shift"})
    land(raw, "inventory", "inventory.csv", csv_text(COLUMNS["inventory"], current))
    land(raw, "inventory_legacy", "inventory_legacy.csv", csv_text(legacy_columns, legacy))
    result, valid, rejected = run(spark, InventoryCleaner, tmp_path)
    assert [(r["variant_id"], r["warehouse_id"]) for r in valid] == [("1", "WH-001"), ("3", "WH-001")]
    assert "last_counted_by" not in valid[0]
    assert result.reject_file is not None
    # variant 2 is negative in both files: both copies are rejected, each with its own file and row
    assert {(Path(r["source_file"]).name, r["source_row"], r["rule_id"]) for r in read_rows(result.reject_file)} == {
        ("inventory.csv", "1", "R12"), ("inventory_legacy.csv", "1", "R12")}
    assert result.reconciliation is not None and result.reconciliation.as_dict() == {
        "dataset": "inventory", "input_rows": 5, "valid_rows": 2, "rejected_rows": 2, "duplicates_removed": 1, "balanced": True}
    assert any("missing warehouse_id" in n and "dropped last_counted_by" in n for n in result.notes)


def test_rerun_replaces_its_partition(spark: SparkSession, tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    land_references(raw)
    land(raw, "orders", "orders.csv", csv_text(COLUMNS["orders"], [order(1), order(2, line_total=None), order(3, order_status="UNKNOWN")]))
    first, valid1, rejected1 = run(spark, OrdersCleaner, tmp_path, "run-1")
    second, valid2, rejected2 = run(spark, OrdersCleaner, tmp_path, "run-2")

    def strip(rows: Any) -> list[dict[str, Any]]:
        return [{k: v for k, v in r.items() if k not in ("run_id", "rejected_at")} for r in rows]

    assert strip(valid1) == strip(valid2) and strip(rejected1.values()) == strip(rejected2.values())
    assert first.partition == second.partition
    assert [p.name for p in (tmp_path / "processed" / "orders").iterdir()] == [first.partition]  # replaced, not added
    assert {r["run_id"] for r in valid2} == {"run-2"}
    assert json.loads((tmp_path / "processed" / "orders" / str(second.partition) / "_manifest.json").read_text())["run_id"] == "run-2"

    land(raw, "orders", "orders.csv", csv_text(COLUMNS["orders"], [order(1)]), batch="20261202T000000Z-bbbbbbbb")
    third, _, _ = run(spark, OrdersCleaner, tmp_path, "run-3")
    # processed/ keeps the current build only (it can be rebuilt from raw); rejected/ keeps one partition per input batch
    assert [p.name for p in (tmp_path / "processed" / "orders").iterdir()] == [third.partition]
    assert sorted(p.name for p in (tmp_path / "rejected" / "orders").iterdir()) == sorted([str(first.partition), str(third.partition)])
    assert [p.name for p in (tmp_path / "processed").iterdir()] == ["orders"]  # no staging folder left behind


def test_incremental_batches_are_merged(spark: SparkSession, tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    columns = COLUMNS["customers"]
    land(raw, "customers", "customers.csv", csv_text(columns, [customer(1), customer(2)]), batch="20261201T000000Z-aaaaaaaa", mode="full")
    land(raw, "customers", "customers.csv", csv_text(columns, [customer(1, city="Mumbai", updated_at=T3)]),
         batch="20261202T000000Z-bbbbbbbb", mode="incremental")
    assert len(selected_batches(raw / "customers")) == 2
    result, valid, _ = run(spark, CustomersCleaner, tmp_path)
    assert {r["customer_id"]: r["city"] for r in valid} == {"1": "Mumbai", "2": "Pune"}
    assert result.partition == "batch_id=20261202T000000Z-bbbbbbbb" and len(result.inputs) == 2
    assert result.reconciliation is not None and result.reconciliation.duplicates_removed == 1

    land(raw, "customers", "customers.csv", csv_text(columns, [customer(3)]), batch="20261203T000000Z-cccccccc", mode="full")
    assert [p.name for p in selected_batches(raw / "customers")] == ["batch_id=20261203T000000Z-cccccccc"]  # a new full load starts over


def test_unbalanced_counts_fail_and_publish_nothing(spark: SparkSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    land(tmp_path / "raw", "customers", "customers.csv", csv_text(COLUMNS["customers"], [customer(1), customer(2)]))
    # As if the processed write had lost a row: 2 in, 1 valid + 0 rejected + 0 duplicates
    monkeypatch.setattr(CustomersCleaner, "count_rows", lambda self, path: 1 if "processed" in str(path) else 0)
    result = CustomersCleaner(now=NOW).run(spark, tmp_path / "raw", tmp_path / "processed", tmp_path / "rejected", "run-1")
    assert result.status == "FAILED" and "unaccounted" in str(result.error)
    assert not list((tmp_path / "processed").iterdir())  # no build, no staging folder left
    assert not list((tmp_path / "rejected" / "customers").iterdir())


def test_nothing_landed_is_skipped(spark: SparkSession, tmp_path: Path) -> None:
    result = EventsCleaner(now=NOW).run(spark, tmp_path / "raw", tmp_path / "processed", tmp_path / "rejected", "run-1")
    assert result.status == "SKIPPED"


def test_cli(spark: SparkSession, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    land_references(tmp_path / "raw")
    args = ["--input-dir", str(tmp_path / "raw"), "--output-dir", str(tmp_path / "processed"), "--reject-dir", str(tmp_path / "rejected")]
    assert main([*args, "--dataset", "customers"]) == 0
    out = capsys.readouterr().out
    assert "clean_customers Reconciliation" in out and "= 2 ✓" in out and "Cleaning Summary" in out
    assert main(args) == 0  # orders, payments, inventory, events have no batch: skipped, not failed
    assert "clean_events: SKIPPED" in capsys.readouterr().out
    assert set(CLEANERS) == {"customers", "products", "orders", "payments", "inventory", "events"}
    runs = [json.loads(line) for line in (tmp_path / "data" / "logs" / "runs.jsonl").read_text().splitlines()]
    assert runs[-1]["job_name"] == "cleaning" and runs[-1]["datasets"]["customers"]["balanced"] is True
