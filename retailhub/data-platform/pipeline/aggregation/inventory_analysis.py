"""Inventory aggregates from processed inventory and products: stock levels and low-stock alerts (phase B7).

    stock_level   OUT_OF_STOCK  stock_quantity = 0
                  LOW           1 … 10
                  NORMAL        11 … 100
                  HIGH          more than 100
    needs_reorder stock_quantity <= 10

The thresholds are fixed for the whole shop. (Each variant also has its own low_stock_threshold,
which the shop uses for its own warnings; it is kept in the output for comparison.)
"""

from pathlib import Path

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

from pipeline.catalog import Catalog, load_catalog
from pipeline.common.gold import GoldError, GoldResult, read_processed, write_gold
from pipeline.common.logging_utils import JobLogger

JOB = "inventory_analysis"
LOW_STOCK = 10
HIGH_STOCK = 100


def stock_level(quantity: Column) -> Column:
    return (F.when(quantity <= 0, "OUT_OF_STOCK").when(quantity <= LOW_STOCK, "LOW")
            .when(quantity <= HIGH_STOCK, "NORMAL").otherwise("HIGH"))


def stock_level_of(quantity: int) -> str:
    """The same classification in plain Python."""
    if quantity <= 0:
        return "OUT_OF_STOCK"
    if quantity <= LOW_STOCK:
        return "LOW"
    return "NORMAL" if quantity <= HIGH_STOCK else "HIGH"


def build_inventory_status(inventory: DataFrame, products: DataFrame) -> DataFrame:
    p = products.select("product_id", "product_name", F.col("category_name").alias("category"))
    joined = inventory.join(p, "product_id", "left")
    return joined.select(
        "product_id", "variant_id", "sku", F.coalesce("product_name", F.lit("Unknown")).alias("product_name"),
        F.coalesce("category", F.lit("Unknown")).alias("category"), "warehouse_id", "stock_quantity", "low_stock_threshold",
        stock_level(F.col("stock_quantity")).alias("stock_level"), (F.col("stock_quantity") <= LOW_STOCK).alias("needs_reorder"))


def build_low_stock_alerts(status: DataFrame) -> DataFrame:
    return status.where(F.col("needs_reorder")).select(
        "product_id", "variant_id", "sku", "product_name", "category", "warehouse_id", "stock_quantity",
        F.col("stock_level").alias("alert_level"))


def run(spark: SparkSession, processed_dir: Path, output_dir: Path, run_id: str, log: JobLogger,
        catalog: Catalog | None = None) -> list[GoldResult]:
    catalog = catalog or load_catalog()
    inventory = read_processed(spark, processed_dir, "inventory", catalog)
    products = read_processed(spark, processed_dir, "products", catalog)
    status = build_inventory_status(inventory.df, products.df).cache()
    alerts = build_low_stock_alerts(status).cache()
    rows, alert_rows = status.count(), alerts.count()
    low = inventory.df.where(F.col("stock_quantity") <= LOW_STOCK).count()
    if rows != inventory.rows or alert_rows != low:
        raise GoldError(f"inventory_status has {rows:,} rows (inventory {inventory.rows:,}); alerts {alert_rows:,} (expected {low:,})")
    checks = [f"rows: inventory_status {rows:,} = processed inventory {inventory.rows:,}",
              f"low_stock_alerts {alert_rows:,} = inventory rows with stock <= {LOW_STOCK}"]
    results = []
    for name, df, count in (("inventory_status", status, rows), ("low_stock_alerts", alerts, alert_rows)):
        log.info(f"Aggregated {name}", dataset=name, input_rows=inventory.rows, output_rows=count)
        results.append(write_gold(df.withColumn("run_id", F.lit(run_id)), output_dir, name, inventory.batch_id, run_id, JOB,
                                  {"inventory": inventory, "products": products}, expected_rows=count, checks=checks, catalog=catalog,
                                  sort=["product_id", "variant_id", "warehouse_id"]))
        df.unpersist()
    return results
