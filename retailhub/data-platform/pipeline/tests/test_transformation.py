"""B6: the join, the payment summary and the star schema."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pyspark.sql import DataFrame, SparkSession

from pipeline.common.gold import GoldError, Input, latest_partition, write_gold
from pipeline.common.logging_utils import JobLogger
from pipeline.transformation.join_retail_data import build_enriched_orders, build_order_payment_summary
from pipeline.transformation.star_schema import (
    UNKNOWN_KEY,
    build_dim_customer,
    build_dim_date,
    build_dim_product,
    build_fact_sales,
    check_schema,
)

ORDERS = ("order_id long, line_no long, customer_id long, product_id long, quantity long, unit_price decimal(12,2), "
          "discount_per_unit decimal(12,2), line_total decimal(12,2), amount_recalculated boolean, order_status string, "
          "order_timestamp timestamp, updated_at timestamp")
CUSTOMERS = "customer_id long, customer_name string, email string, city string"
PRODUCTS = "product_id long, product_name string, category_name string, price decimal(12,2), active boolean"
PAYMENTS = ("payment_id long, order_id long, payment_method string, payment_status string, amount decimal(12,2), "
            "payment_timestamp timestamp, updated_at timestamp")


def at(day: int, hour: int = 10, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, 0, tzinfo=UTC)


def order(order_id: int, line: int, customer: int, product: int, quantity: int = 1, price: str = "100.00",
          status: str = "DELIVERED", when: datetime | None = None) -> tuple:
    total = Decimal(price) * quantity
    when = when or at(10)
    return (order_id, line, customer, product, quantity, Decimal(price), Decimal("0.00"), total, False, status, when, when)


@pytest.fixture
def tables(spark: SparkSession) -> dict[str, DataFrame]:
    return {
        "orders": spark.createDataFrame([
            order(1, 1, 1, 10, 2), order(1, 2, 1, 11), order(2, 1, 2, 10, price="250.50"),
            order(3, 1, 99, 10), order(4, 1, 1, 77, status="CANCELLED"),  # unknown customer 99, unknown product 77
        ], ORDERS),
        "customers": spark.createDataFrame([(1, "Asha Rao", "a@example.com", "Pune"), (2, "Vikram", "v@example.com", None)], CUSTOMERS),
        "products": spark.createDataFrame([(10, "Tea", "Beverages", Decimal("100.00"), True),
                                           (11, "Mug", "Kitchen", Decimal("100.00"), False)], PRODUCTS),
    }


def test_left_join_keeps_every_line_and_marks_orphans(tables: dict[str, DataFrame]) -> None:
    enriched = build_enriched_orders(tables["orders"], tables["customers"], tables["products"])
    rows = {(r["order_id"], r["line_no"]): r for r in enriched.collect()}
    assert len(rows) == enriched.count() == tables["orders"].count() == 5

    line = rows[(1, 1)]
    assert (line["customer_name"], line["email"], line["city"], line["product_name"], line["category"], line["price"]) == (
        "Asha Rao", "a@example.com", "Pune", "Tea", "Beverages", Decimal("100.00"))
    assert (line["quantity"], line["line_total"], line["order_status"]) == (2, Decimal("200.00"), "DELIVERED")
    assert line["customer_found"] and line["product_found"]

    orphan_customer = rows[(3, 1)]
    assert (orphan_customer["customer_found"], orphan_customer["customer_name"], orphan_customer["city"], orphan_customer["email"]) == (
        False, "Unknown", "Unknown", None)
    assert orphan_customer["product_found"] and orphan_customer["product_name"] == "Tea"
    orphan_product = rows[(4, 1)]
    assert (orphan_product["product_found"], orphan_product["product_name"], orphan_product["category"], orphan_product["price"]) == (
        False, "Unknown", "Unknown", None)
    assert rows[(2, 1)]["customer_found"] and rows[(2, 1)]["city"] == "Unknown"  # a known customer without a city


def test_payment_summary_counts_only_successful_money(spark: SparkSession) -> None:
    payments = spark.createDataFrame([
        (1, 1, "CARD", "FAILED", Decimal("500.00"), at(1, 9), at(1, 9)),
        (2, 1, "UPI", "SUCCESS", Decimal("500.00"), at(1, 10), at(1, 10)),
        (3, 2, "COD", "PENDING", Decimal("80.00"), at(2), at(2)),
    ], PAYMENTS)
    rows = {r["order_id"]: r for r in build_order_payment_summary(payments).collect()}
    assert (rows[1]["total_paid"], rows[1]["payment_count"], rows[1]["successful_payment_count"]) == (Decimal("500.00"), 2, 1)
    assert (rows[1]["latest_payment_method"], rows[1]["latest_payment_status"]) == ("UPI", "SUCCESS")
    assert rows[1]["latest_payment_timestamp"] == at(1, 10).replace(tzinfo=None)
    assert (rows[2]["total_paid"], rows[2]["successful_payment_count"], rows[2]["latest_payment_status"]) == (Decimal("0.00"), 0, "PENDING")


def star(spark: SparkSession, tables: dict[str, DataFrame]) -> tuple[DataFrame, dict[str, DataFrame]]:
    enriched = build_enriched_orders(tables["orders"], tables["customers"], tables["products"])
    dims = {"dim_customer": build_dim_customer(tables["customers"]), "dim_product": build_dim_product(tables["products"]),
            "dim_date": build_dim_date(spark, enriched)}
    return build_fact_sales(enriched, dims["dim_customer"], dims["dim_product"]), dims


def test_dimensions_have_unique_keys_and_an_unknown_member(spark: SparkSession, tables: dict[str, DataFrame]) -> None:
    _, dims = star(spark, tables)
    customers = {r["customer_key"]: r for r in dims["dim_customer"].collect()}
    assert sorted(customers) == [UNKNOWN_KEY, 1, 2]
    assert (customers[UNKNOWN_KEY]["customer_id"], customers[UNKNOWN_KEY]["customer_name"]) == (None, "Unknown")
    assert (customers[1]["customer_id"], customers[2]["customer_id"]) == (1, 2)  # numbered in natural-key order
    products = {r["product_key"]: r for r in dims["dim_product"].collect()}
    assert sorted(products) == [UNKNOWN_KEY, 1, 2]
    assert (products[UNKNOWN_KEY]["category"], products[2]["product_id"], products[2]["active"]) == ("Unknown", 11, False)


def test_dim_date_covers_the_orders_with_30_days_either_side(spark: SparkSession, tables: dict[str, DataFrame]) -> None:
    orders = tables["orders"].unionByName(spark.createDataFrame([order(5, 1, 1, 10, when=at(3, 20)), order(6, 1, 1, 10, when=at(20))], ORDERS))
    days = {r["full_date"]: r for r in build_dim_date(spark, orders).collect()}
    # 2026-12-03 20:00 UTC is 2026-12-04 01:30 in India: the first order's date is the 4th, not the 3rd
    assert min(days) == date(2026, 11, 4) and max(days) == date(2027, 1, 19)
    assert len(days) == (date(2027, 1, 19) - date(2026, 11, 4)).days + 1
    monday = days[date(2026, 12, 28)]
    assert (monday["date_key"], monday["day_of_week"], monday["day_name"], monday["is_weekend"]) == (20261228, 1, "Monday", False)
    sunday = days[date(2027, 1, 3)]
    assert (sunday["day_of_week"], sunday["is_weekend"], sunday["year"], sunday["quarter"], sunday["month_name"]) == (7, True, 2027, 1, "January")


def test_every_fact_key_is_in_its_dimension(spark: SparkSession, tables: dict[str, DataFrame]) -> None:
    fact, dims = star(spark, tables)
    rows = {(r["order_id"], r["line_no"]): r for r in fact.collect()}
    assert sorted(r["sale_key"] for r in rows.values()) == [1, 2, 3, 4, 5]
    assert rows[(3, 1)]["customer_key"] == UNKNOWN_KEY and not rows[(3, 1)]["customer_found"]
    assert rows[(4, 1)]["product_key"] == UNKNOWN_KEY and not rows[(4, 1)]["product_found"]
    assert (rows[(1, 1)]["customer_key"], rows[(1, 2)]["product_key"], rows[(1, 1)]["date_key"]) == (1, 2, 20261210)
    assert (rows[(1, 1)]["unit_price"], rows[(1, 1)]["line_total"]) == (Decimal("100.00"), Decimal("200.00"))
    checks = check_schema(fact, dims, enriched_rows=5)
    assert "fact_sales.customer_key in dim_customer: 0 missing" in checks


def test_check_schema_fails_on_a_broken_star(spark: SparkSession, tables: dict[str, DataFrame]) -> None:
    fact, dims = star(spark, tables)
    with pytest.raises(GoldError, match="not unique"):
        check_schema(fact, {**dims, "dim_customer": dims["dim_customer"].unionByName(dims["dim_customer"])}, 5)
    with pytest.raises(GoldError, match="no Unknown member"):
        check_schema(fact, {**dims, "dim_product": dims["dim_product"].where("product_key <> -1")}, 5)
    with pytest.raises(GoldError, match="not in dim_date"):
        check_schema(fact, {**dims, "dim_date": dims["dim_date"].where("date_key <> 20261210")}, 5)
    with pytest.raises(GoldError, match="fact_sales has 5 rows"):
        check_schema(fact, dims, 6)


def test_write_gold_publishes_only_a_verified_count(spark: SparkSession, tmp_path: Path, tables: dict[str, DataFrame]) -> None:
    source = Input("orders", tables["orders"], "20261201T000000Z-aaaaaaaa", 5, tmp_path)
    with pytest.raises(GoldError, match="wrote 5 rows, expected 6"):
        write_gold(tables["orders"], tmp_path, "enriched_orders", "B1", "run-1", "test", {"orders": source}, expected_rows=6)
    folder = tmp_path / "enriched-orders"
    assert latest_partition(folder) is None and not list(tmp_path.iterdir())  # nothing published, no staging left behind

    for run in ("run-1", "run-2"):  # rerun on the same input replaces the build
        result = write_gold(tables["orders"], tmp_path, "enriched_orders", "B1", run, "test", {"orders": source}, expected_rows=5)
    # enriched-orders is partitioned by the IST month of order_timestamp; the batch is in the rows and the manifest
    assert sorted(p.name for p in folder.iterdir()) == ["_manifest.json", "order_year=2026"] and result.rows == 5
    assert [p.name for p in (folder / "order_year=2026").iterdir()] == ["order_month=12"]
    assert all(f.name.endswith(".snappy.parquet") for f in (folder / "order_year=2026/order_month=12").iterdir())
    assert json.loads((folder / "_manifest.json").read_text())["batch_id"] == "B1"
    back = spark.read.parquet(str(result.path))
    assert back.count() == 5 and {r["batch_id"] for r in back.select("batch_id").collect()} == {"B1"}


def test_orphans_are_logged(spark: SparkSession, tmp_path: Path, tables: dict[str, DataFrame], monkeypatch: pytest.MonkeyPatch) -> None:
    from pipeline.transformation import join_retail_data

    def fake_read(spark: SparkSession, folder: Path, name: str, catalog: object = None) -> Input:
        df = tables[name] if name in tables else spark.createDataFrame([], PAYMENTS)
        return Input(name, df, "B1", df.count(), folder)

    warnings: list[str] = []
    monkeypatch.setattr(join_retail_data, "read_processed", fake_read)
    log = JobLogger("test", log_dir=tmp_path / "logs")
    monkeypatch.setattr(log, "warning", lambda message, **fields: warnings.append(message))
    results, _ = join_retail_data.run(spark, tmp_path, tmp_path / "analytics", "run-1", log)
    log.close()
    assert [r.rows for r in results] == [5, 0]
    assert warnings == ["1 order lines refer to 1 customer_ids not in processed customers: kept as Unknown",
                        "1 order lines refer to 1 product_ids not in processed products: kept as Unknown"]
    assert (tmp_path / "analytics/enriched-orders/_manifest.json").exists()
    assert (tmp_path / "analytics/order-payment-summary/batch_id=B1/_manifest.json").exists()
