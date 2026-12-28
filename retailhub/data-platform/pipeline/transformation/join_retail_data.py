"""Join the cleaned datasets: enriched orders and the per-order payment summary (phase B6).

    enriched_orders = orders LEFT JOIN customers ON customer_id
                             LEFT JOIN products  ON product_id          one row per order line

LEFT, not INNER: an order line that passed cleaning is never dropped because its customer or
product is missing. It keeps its row, with customer_found / product_found = false and the
missing fields set to "Unknown", and the job logs how many there are. A LEFT JOIN on a unique
key cannot change the row count, so enriched_orders must have exactly as many rows as processed
orders; if not, the job fails and publishes nothing.

Payments are per order, not per line: joining them in would repeat each payment on every line of
its order and inflate any sum. order_payment_summary has one row per order instead, to be joined
on order_id when a report needs it.
"""

from pathlib import Path

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

from pipeline.catalog import Catalog, load_catalog
from pipeline.common.gold import GoldError, GoldResult, Input, read_processed, scalar, write_gold
from pipeline.common.logging_utils import JobLogger

JOB = "join_retail_data"
UNKNOWN = "Unknown"


def build_enriched_orders(orders: DataFrame, customers: DataFrame, products: DataFrame) -> DataFrame:
    c = customers.select("customer_id", "customer_name", "email", "city", F.lit(True).alias("_customer"))
    p = products.select("product_id", "product_name", F.col("category_name").alias("category"), "price", F.lit(True).alias("_product"))
    joined = orders.join(c, "customer_id", "left").join(p, "product_id", "left")
    customer_found = F.coalesce(F.col("_customer"), F.lit(False))
    product_found = F.coalesce(F.col("_product"), F.lit(False))

    def known(found: Column, name: str) -> Column:
        """The dimension's value, or "Unknown" when the key had no match (a known customer without a city: "Unknown" too)."""
        value = F.when(found, F.col(name))
        return F.coalesce(value, F.lit(UNKNOWN)) if name in ("city", "category") else F.when(found, F.col(name)).otherwise(F.lit(UNKNOWN))

    return joined.select(
        "order_id", "line_no", "customer_id", "product_id", "quantity", "unit_price", "discount_per_unit", "line_total",
        "amount_recalculated", "order_status", "order_timestamp", "updated_at",
        known(customer_found, "customer_name").alias("customer_name"),
        F.when(customer_found, F.col("email")).alias("email"),
        known(customer_found, "city").alias("city"),
        known(product_found, "product_name").alias("product_name"),
        known(product_found, "category").alias("category"),
        F.col("price"),
        customer_found.alias("customer_found"), product_found.alias("product_found"),
    )


def build_order_payment_summary(payments: DataFrame) -> DataFrame:
    """One row per order. total_paid counts successful payments only."""
    latest = F.struct("payment_timestamp", "updated_at", "payment_id")
    success = F.col("payment_status") == "SUCCESS"
    return payments.groupBy("order_id").agg(
        F.coalesce(F.sum(F.when(success, F.col("amount"))), F.lit(0).cast("decimal(22,2)")).alias("total_paid"),
        F.count("*").alias("payment_count"),
        F.count(F.when(success, True)).alias("successful_payment_count"),
        F.max_by("payment_method", latest).alias("latest_payment_method"),
        F.max_by("payment_status", latest).alias("latest_payment_status"),
        F.max("payment_timestamp").alias("latest_payment_timestamp"),
    )


def run(spark: SparkSession, processed_dir: Path, analytics_dir: Path, run_id: str, log: JobLogger,
        catalog: Catalog | None = None) -> tuple[list[GoldResult], dict[str, Input]]:
    catalog = catalog or load_catalog()
    inputs = {name: read_processed(spark, processed_dir, name, catalog) for name in ("orders", "customers", "products", "payments")}
    orders = inputs["orders"]

    enriched = build_enriched_orders(orders.df, inputs["customers"].df, inputs["products"].df).cache()
    enriched_rows = enriched.count()
    if enriched_rows != orders.rows:
        raise GoldError(f"enriched_orders has {enriched_rows:,} rows but processed orders has {orders.rows:,}: "
                        "a dimension key is not unique, so the LEFT JOIN repeated order lines")
    orphan_customers = enriched.where(~F.col("customer_found")).count()
    orphan_products = enriched.where(~F.col("product_found")).count()
    for dimension, count, key in (("customers", orphan_customers, "customer_id"), ("products", orphan_products, "product_id")):
        if count:
            keys = enriched.where(~F.col(f"{dimension[:-1]}_found")).select(key).distinct().count()
            log.warning(f"{count:,} order lines refer to {keys:,} {key}s not in processed {dimension}: kept as Unknown",
                        dataset="enriched_orders", orphan_lines=count, orphan_keys=keys)
    checks = [f"rows: enriched {enriched_rows:,} = processed orders {orders.rows:,}",
              f"orphans: customer {orphan_customers:,}, product {orphan_products:,}"]
    log.info("Joined orders", dataset="enriched_orders", input_orders=orders.rows, enriched_rows=enriched_rows,
             orphan_customer_lines=orphan_customers, orphan_product_lines=orphan_products)
    results = [write_gold(enriched.withColumn("run_id", F.lit(run_id)), analytics_dir, "enriched_orders", orders.batch_id, run_id, JOB,
                          {k: inputs[k] for k in ("orders", "customers", "products")}, expected_rows=orders.rows, checks=checks,
                          catalog=catalog, sort=["order_id", "line_no"])]
    results[0].metrics = {"input": orders.rows, "orphan_customer_lines": orphan_customers, "orphan_product_lines": orphan_products}

    payments = inputs["payments"]
    summary = build_order_payment_summary(payments.df).cache()
    orders_paid = payments.df.select("order_id").distinct().count()
    counted = scalar(summary, F.sum("payment_count")) or 0
    if counted != payments.rows:
        raise GoldError(f"order_payment_summary counts {counted:,} payments, processed payments has {payments.rows:,}")
    checks = [f"rows: {orders_paid:,} orders with payments", f"payments counted: {counted:,} = processed payments {payments.rows:,}"]
    log.info("Summarised payments", dataset="order_payment_summary", input_payments=payments.rows, orders=orders_paid)
    results.append(write_gold(summary.withColumn("run_id", F.lit(run_id)), analytics_dir, "order_payment_summary", payments.batch_id,
                              run_id, JOB, {"payments": payments}, expected_rows=orders_paid, checks=checks, catalog=catalog,
                              sort=["order_id"]))
    enriched.unpersist()
    summary.unpersist()
    return results, inputs
