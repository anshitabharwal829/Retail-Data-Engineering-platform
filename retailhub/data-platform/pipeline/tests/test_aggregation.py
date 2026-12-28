"""B7: the revenue rule, sales, payments and inventory aggregates, and their reconciliation."""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pyspark.sql import DataFrame, SparkSession

from pipeline.__main__ import main as pipeline_main
from pipeline.aggregation.inventory_analysis import build_inventory_status, build_low_stock_alerts, stock_level_of
from pipeline.aggregation.payment_analysis import build_payment_analysis, build_payment_method_summary
from pipeline.aggregation.sales_aggregation import (
    build_customer_analysis,
    build_daily_sales,
    build_monthly_sales,
    build_product_performance,
    reconcile,
)
from pipeline.common.gold import GoldError, latest_partition
from pipeline.common.logging_utils import JobLogger
from pipeline.common.revenue import apply_revenue_filter, is_revenue_status
from pipeline.ingestion.file_ingestion import ingest
from pipeline.tests.lake_fixtures import make_export
from pipeline.tests.test_transformation import PAYMENTS

ENRICHED = ("order_id long, line_no long, customer_id long, product_id long, quantity long, unit_price decimal(12,2), "
            "line_total decimal(12,2), order_status string, order_timestamp timestamp, customer_name string, city string, "
            "product_name string, category string")


def utc(month: int, day: int, hour: int = 10, minute: int = 0) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


def line(order_id: int, line_no: int, when: datetime, total: str, quantity: int = 1, status: str = "DELIVERED",
         customer: int = 1, product: int = 10) -> tuple:
    return (order_id, line_no, customer, product, quantity, Decimal(total) / quantity, Decimal(total), status, when,
            f"Customer {customer}", "Pune", f"Product {product}", "Tea")


@pytest.fixture
def enriched(spark: SparkSession) -> DataFrame:
    return spark.createDataFrame([
        # 1 December (IST): two orders, three lines; a cancelled one that is not revenue
        line(1, 1, utc(12, 1), "100.10", 2), line(1, 2, utc(12, 1), "50.05"), line(2, 1, utc(12, 1, 15), "200.00", customer=2),
        line(3, 1, utc(12, 1), "999.00", status="CANCELLED"),
        # 18:45 UTC on 1 December is 00:15 on 2 December in India: it counts for the 2nd
        line(4, 1, utc(12, 1, 18, 45), "300.00", 3, status="SHIPPED", product=11),
        line(5, 1, utc(12, 2), "10.00", status="RETURNED"),
        # 3 December: one placed order
        line(6, 1, utc(12, 3), "75.25", status="PLACED", customer=2, product=11),
        # November and October, for monthly growth
        line(7, 1, utc(11, 15), "400.00"), line(8, 1, utc(10, 15), "200.00"),
    ], ENRICHED)


def test_revenue_rule_keeps_placed_shipped_delivered(spark: SparkSession) -> None:
    statuses = ["PLACED", "SHIPPED", "DELIVERED", "CANCELLED", "RETURNED"]
    df = spark.createDataFrame([(s,) for s in statuses], "order_status string")
    assert sorted(r["order_status"] for r in apply_revenue_filter(df).collect()) == ["DELIVERED", "PLACED", "SHIPPED"]
    assert [is_revenue_status(s) for s in [*statuses, None]] == [True, True, True, False, False, False]


def test_daily_sales_match_a_hand_calculation(enriched: DataFrame) -> None:
    days = {r["sale_date"]: r for r in build_daily_sales(enriched).collect()}
    # 1 Dec: 100.10 + 50.05 + 200.00 = 350.15 over orders 1 and 2; 3 items; AOV 175.075 -> 175.08
    assert tuple(days[date(2026, 12, 1)][c] for c in ("total_revenue", "total_orders", "total_items_sold", "avg_order_value")) == (
        Decimal("350.15"), 2, 4, Decimal("175.08"))
    # 2 Dec: order 4 (shipped, IST next day); order 5 is RETURNED
    assert tuple(days[date(2026, 12, 2)][c] for c in ("total_revenue", "total_orders", "total_items_sold", "avg_order_value")) == (
        Decimal("300.00"), 1, 3, Decimal("300.00"))
    assert tuple(days[date(2026, 12, 3)][c] for c in ("total_revenue", "total_orders", "total_items_sold")) == (Decimal("75.25"), 1, 1)
    assert sorted(days) == [date(2026, 10, 15), date(2026, 11, 15), date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)]


def test_monthly_growth_is_null_for_the_first_month(enriched: DataFrame) -> None:
    months = [(r["sale_year"], r["sale_month"], r["total_revenue"], r["revenue_growth_pct"])
              for r in build_monthly_sales(enriched).orderBy("sale_year", "sale_month").collect()]
    # December: 350.15 + 300.00 + 75.25 = 725.40; growth vs 400.00 = 81.35 %
    assert months == [(2026, 10, Decimal("200.00"), None), (2026, 11, Decimal("400.00"), 100.0), (2026, 12, Decimal("725.40"), 81.35)]


def test_product_and_customer_totals(enriched: DataFrame) -> None:
    products = {r["product_id"]: r for r in build_product_performance(enriched).collect()}
    assert (products[11]["total_revenue"], products[11]["total_quantity_sold"], products[11]["order_count"]) == (Decimal("375.25"), 4, 2)
    assert products[11]["avg_unit_price"] == Decimal("87.63")  # (100.00 + 75.25) / 2
    customers = {r["customer_id"]: r for r in build_customer_analysis(enriched).collect()}
    assert (customers[2]["total_revenue"], customers[2]["order_count"], customers[2]["avg_order_value"]) == (
        Decimal("275.25"), 2, Decimal("137.63"))
    assert (customers[1]["first_order_date"], customers[1]["last_order_date"]) == (date(2026, 10, 15), date(2026, 12, 2))


def test_revenue_cross_check(spark: SparkSession, enriched: DataFrame, tmp_path: Path) -> None:
    log = JobLogger("test", log_dir=tmp_path)
    outputs = {"daily_sales": build_daily_sales(enriched), "monthly_sales": build_monthly_sales(enriched),
               "product_performance": build_product_performance(enriched), "customer_analysis": build_customer_analysis(enriched)}
    checks = reconcile(spark, enriched, outputs, log)
    assert "revenue (R14) from enriched_orders: ₹1,325.40" in checks
    assert sum("hand check" in c and c.endswith("✓") for c in checks) == 3

    off_by_a_paisa = outputs["daily_sales"].selectExpr("sale_date", "CAST(total_revenue + 0.01 AS decimal(22,2)) AS total_revenue",
                                                       "total_orders", "total_items_sold", "avg_order_value")
    with pytest.raises(GoldError, match="daily_sales totals ₹1,325.45"):  # 5 days, 1 paisa each
        reconcile(spark, enriched, {**outputs, "daily_sales": off_by_a_paisa}, log)
    log.close()


def test_payment_success_rate_handles_zero_payments(spark: SparkSession) -> None:
    payments = spark.createDataFrame([
        (1, 1, "UPI", "SUCCESS", Decimal("100.00"), utc(12, 1), utc(12, 1)), (2, 2, "UPI", "FAILED", Decimal("50.00"), utc(12, 1), utc(12, 1)),
        (3, 3, "UPI", "SUCCESS", Decimal("20.00"), utc(12, 1), utc(12, 1)), (4, 4, "COD", "PENDING", Decimal("80.00"), utc(12, 1), utc(12, 1)),
        (5, 5, "COD", "REFUNDED", Decimal("30.00"), utc(12, 1, 20), utc(12, 1, 20)),
    ], PAYMENTS)
    daily = {(r["payment_date"], r["payment_method"]): r for r in build_payment_analysis(payments).collect()}
    upi = daily[(date(2026, 12, 1), "UPI")]
    assert (upi["total_payments"], upi["successful_count"], upi["failed_count"], upi["success_rate"], upi["total_amount_successful"]) == (
        3, 2, 1, 0.6667, Decimal("120.00"))
    assert daily[(date(2026, 12, 2), "COD")]["refunded_count"] == 1  # 20:00 UTC is the next day in India
    assert daily[(date(2026, 12, 1), "COD")]["success_rate"] == 0.0

    methods = {r["payment_method"]: r for r in build_payment_method_summary(payments, ["CARD", "COD", "UPI", "WALLET"]).collect()}
    assert sorted(methods) == ["CARD", "COD", "UPI", "WALLET"]
    assert (methods["CARD"]["total_count"], methods["CARD"]["success_rate"], methods["CARD"]["total_amount"], methods["CARD"]["avg_amount"]) == (
        0, None, Decimal("0.00"), None)  # nobody paid by card: no rate, no error
    assert (methods["UPI"]["success_rate"], methods["UPI"]["total_amount"], methods["UPI"]["avg_amount"]) == (0.6667, Decimal("170.00"), Decimal("56.67"))


@pytest.mark.parametrize(("stock", "level", "reorder"), [
    (0, "OUT_OF_STOCK", True), (1, "LOW", True), (10, "LOW", True), (11, "NORMAL", False), (100, "NORMAL", False), (101, "HIGH", False)])
def test_stock_level_boundaries(spark: SparkSession, stock: int, level: str, reorder: bool) -> None:
    inventory = spark.createDataFrame([(1, 5, "SKU-1", "WH-001", stock, 5)],
                                      "product_id long, variant_id long, sku string, warehouse_id string, stock_quantity long, low_stock_threshold long")
    products = spark.createDataFrame([(1, "Tea", "Beverages")], "product_id long, product_name string, category_name string")
    status = build_inventory_status(inventory, products)
    row = status.first()
    assert row is not None and (row["stock_level"], row["needs_reorder"], row["product_name"]) == (level, reorder, "Tea")
    assert stock_level_of(stock) == level
    alerts = build_low_stock_alerts(status).collect()
    assert [a["alert_level"] for a in alerts] == ([level] if reorder else [])


def test_whole_pipeline_from_raw(spark: SparkSession, tmp_path: Path, log: JobLogger, monkeypatch: pytest.MonkeyPatch) -> None:
    """clean → join → aggregate on a small synthetic export, through the CLI."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    lake = tmp_path / "data" / "lake"
    ingest(make_export(tmp_path / "exports"), lake / "raw", ["customers", "products", "orders", "payments", "inventory", "events"], log)
    assert pipeline_main(["--all", "--raw-dir", str(lake / "raw"), "--lake-dir", str(lake)]) == 0

    analytics = lake / "analytics"
    for folder in ("enriched-orders", "order-payment-summary", "star-schema/fact_sales", "star-schema/dim_customer", "star-schema/dim_product",
                   "star-schema/dim_date", "daily-sales", "monthly-sales", "product-performance", "customer-analysis",
                   "payment-analysis", "payment-method-summary", "inventory-status", "low-stock-alerts"):
        assert latest_partition(analytics / folder) is not None, folder
    orders = sum(1 for _ in (latest_partition(lake / "processed/orders") or tmp_path).glob("orders.csv"))
    assert orders == 1
    enriched = spark.read.parquet(str(latest_partition(analytics / "enriched-orders")))
    revenue = apply_revenue_filter(enriched).agg({"line_total": "sum"}).first()
    daily = spark.read.parquet(str(latest_partition(analytics / "daily-sales"))).agg({"total_revenue": "sum"}).first()
    assert revenue is not None and daily is not None and revenue[0] == daily[0]
