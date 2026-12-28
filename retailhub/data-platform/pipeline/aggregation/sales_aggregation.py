"""Sales aggregates from enriched orders: daily, monthly, per product, per customer (phase B7).

Revenue everywhere is R14 (pipeline/common/revenue.py): line_total of PLACED, SHIPPED and
DELIVERED lines. Dates are Indian (IST) dates. Before anything is published the totals are
reconciled to the paisa:

    SUM(daily revenue) = revenue computed directly from enriched_orders
    SUM(monthly revenue) = SUM(daily revenue) = SUM(product revenue) = SUM(customer revenue)

and three days are recalculated by hand, in plain Python from the enriched rows, as a check that
does not share any code with the aggregation.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from pipeline.catalog import Catalog, load_catalog
from pipeline.common.gold import SHOP_TIME_ZONE, TIMESTAMP_FORMAT, GoldError, GoldResult, Input, ist_date, read_gold, scalar, write_gold
from pipeline.common.logging_utils import JobLogger
from pipeline.common.revenue import REVENUE_STATUSES, apply_revenue_filter, is_revenue_status

JOB = "sales_aggregation"
MONEY = "decimal(22,2)"


def revenue_lines(enriched: DataFrame) -> DataFrame:
    return apply_revenue_filter(enriched).withColumn("sale_date", ist_date(F.col("order_timestamp")))


def average(total: str, count: str) -> Column:
    return F.when(F.col(count) > 0, F.round(F.col(total) / F.col(count), 2)).cast(MONEY)


def totals(df: DataFrame, *keys: str) -> DataFrame:
    grouped = df.groupBy(*keys).agg(F.sum("line_total").cast(MONEY).alias("total_revenue"),
                                    F.countDistinct("order_id").alias("total_orders"),
                                    F.sum("quantity").alias("total_items_sold"))
    return grouped.withColumn("avg_order_value", average("total_revenue", "total_orders"))


def build_daily_sales(enriched: DataFrame) -> DataFrame:
    return totals(revenue_lines(enriched), "sale_date")


def build_monthly_sales(enriched: DataFrame) -> DataFrame:
    lines = revenue_lines(enriched).withColumn("sale_year", F.year("sale_date")).withColumn("sale_month", F.month("sale_date"))
    monthly = totals(lines, "sale_year", "sale_month")
    previous = F.lag("total_revenue").over(Window.orderBy("sale_year", "sale_month"))
    growth = F.when(previous > 0, F.round((F.col("total_revenue") - previous) / previous * 100, 2))
    return monthly.withColumn("revenue_growth_pct", growth.cast("double"))


def build_product_performance(enriched: DataFrame) -> DataFrame:
    return revenue_lines(enriched).groupBy("product_id", "product_name", "category").agg(
        F.sum("line_total").cast(MONEY).alias("total_revenue"), F.sum("quantity").alias("total_quantity_sold"),
        F.countDistinct("order_id").alias("order_count"), F.round(F.avg("unit_price"), 2).cast(MONEY).alias("avg_unit_price"))


def build_customer_analysis(enriched: DataFrame) -> DataFrame:
    grouped = revenue_lines(enriched).groupBy("customer_id", "customer_name", "city").agg(
        F.sum("line_total").cast(MONEY).alias("total_revenue"), F.countDistinct("order_id").alias("order_count"),
        F.min("sale_date").alias("first_order_date"), F.max("sale_date").alias("last_order_date"))
    return grouped.withColumn("avg_order_value", average("total_revenue", "order_count"))


def direct_revenue(spark: SparkSession, enriched: DataFrame) -> Decimal:
    """Revenue straight from enriched_orders, in SQL, as the reference the aggregates must match."""
    enriched.createOrReplaceTempView("enriched_orders")
    statuses = ", ".join(f"'{s}'" for s in REVENUE_STATUSES)
    value = spark.sql(f"SELECT SUM(line_total) AS r FROM enriched_orders WHERE order_status IN ({statuses})").first()
    return Decimal(value["r"] or 0) if value else Decimal(0)


def hand_check(enriched: DataFrame, daily: list[dict[str, Any]], days: list[date]) -> list[dict[str, Any]]:
    """Recalculate chosen days in plain Python: IST date, revenue rule, sums, from the raw rows."""
    ist = ZoneInfo(SHOP_TIME_ZONE)
    start, end = min(days) - timedelta(days=1), max(days) + timedelta(days=2)
    # The timestamp as UTC text, so Python's own time zone cannot shift it
    rows = (enriched.where((F.col("order_timestamp") >= F.lit(start)) & (F.col("order_timestamp") < F.lit(end)))
            .select("order_id", "quantity", "line_total", "order_status", F.date_format("order_timestamp", TIMESTAMP_FORMAT).alias("ts"))
            .collect())
    by_date = {r["sale_date"]: r for r in daily}
    results = []
    for day in days:
        lines = [r for r in rows if is_revenue_status(r["order_status"])
                 and datetime.strptime(r["ts"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC).astimezone(ist).date() == day]
        revenue = sum((Decimal(r["line_total"]) for r in lines), Decimal("0.00"))
        orders = len({r["order_id"] for r in lines})
        items = sum(int(r["quantity"]) for r in lines)
        got = by_date[day]
        results.append({"date": day.isoformat(), "revenue": str(revenue), "orders": orders, "items": items,
                        "daily_revenue": str(got["total_revenue"]), "daily_orders": got["total_orders"],
                        "daily_items": got["total_items_sold"],
                        "match": (revenue, orders, items) == (Decimal(got["total_revenue"]), got["total_orders"], got["total_items_sold"])})
    return results


def reconcile(spark: SparkSession, enriched: DataFrame, outputs: dict[str, DataFrame], log: JobLogger) -> list[str]:
    reference = direct_revenue(spark, enriched)
    sums = {name: Decimal(scalar(df, F.sum("total_revenue")) or 0) for name, df in outputs.items()}
    checks = [f"revenue (R14) from enriched_orders: ₹{reference:,.2f}"]
    problems = []
    for name, total in sums.items():
        ok = total == reference
        checks.append(f"SUM({name}.total_revenue) = ₹{total:,.2f} {'✓' if ok else '✗'}")
        if not ok:
            problems.append(f"{name} totals ₹{total:,.2f}, enriched_orders ₹{reference:,.2f}")
    daily = outputs["daily_sales"]
    for column, expression in (("total_orders", F.countDistinct("order_id")), ("total_items_sold", F.sum("quantity"))):
        direct = scalar(apply_revenue_filter(enriched), expression) or 0
        summed = scalar(daily, F.sum(column)) or 0
        checks.append(f"SUM(daily_sales.{column}) = {summed:,} vs {direct:,} {'✓' if summed == direct else '✗'}")
        if summed != direct:
            problems.append(f"daily {column} sums to {summed:,}, enriched_orders gives {direct:,}")

    rows = [r.asDict() for r in daily.orderBy("sale_date").collect()]
    if rows:
        days = sorted({rows[0]["sale_date"], rows[len(rows) // 2]["sale_date"], rows[-1]["sale_date"]})
        for result in hand_check(enriched, rows, days):
            log.info("Hand-calculated check", dataset="daily_sales", **result)
            checks.append(f"hand check {result['date']}: ₹{Decimal(result['revenue']):,.2f}, {result['orders']} orders, "
                          f"{result['items']} items {'✓' if result['match'] else '✗'}")
            if not result["match"]:
                problems.append(f"hand check failed for {result['date']}: {result}")
    if problems:
        raise GoldError("sales reconciliation: " + "; ".join(problems))
    return checks


def run(spark: SparkSession, analytics_dir: Path, output_dir: Path, run_id: str, log: JobLogger,
        catalog: Catalog | None = None) -> list[GoldResult]:
    catalog = catalog or load_catalog()
    enriched = read_gold(spark, analytics_dir, "enriched_orders", catalog)
    source = enriched.df.cache()
    outputs = {"daily_sales": build_daily_sales(source).cache(), "monthly_sales": build_monthly_sales(source).cache(),
               "product_performance": build_product_performance(source).cache(),
               "customer_analysis": build_customer_analysis(source).cache()}
    checks = reconcile(spark, source, outputs, log)
    log.info("Sales reconciled", dataset="sales", input_rows=enriched.rows, checks=checks)
    sort = {"daily_sales": ["sale_date"], "monthly_sales": ["sale_year", "sale_month"], "product_performance": ["product_id"],
            "customer_analysis": ["customer_id"]}
    inputs: dict[str, Input] = {"enriched_orders": enriched}
    results = []
    for name, df in outputs.items():
        rows = df.count()
        log.info(f"Aggregated {name}", dataset=name, input_rows=enriched.rows, output_rows=rows)
        results.append(write_gold(df.withColumn("run_id", F.lit(run_id)), output_dir, name, enriched.batch_id, run_id, JOB, inputs,
                                  expected_rows=rows, checks=checks, catalog=catalog, sort=sort[name]))
        df.unpersist()
    source.unpersist()
    return results
