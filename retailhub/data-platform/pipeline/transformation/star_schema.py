"""The star schema: fact_sales and its customer, product and date dimensions (phase B6).

                     dim_date (date_key)
                          │
    dim_customer ─── fact_sales ─── dim_product
    (customer_key)   one row per    (product_key)
                     order line

Surrogate keys (customer_key, product_key, sale_key) are numbered 1, 2, 3, … in natural-key
order each time the schema is built, so the same input always gives the same keys. Each
dimension has an "Unknown" member with key -1; a fact row whose customer or product was not found
points at it, so a join from the fact to a dimension never loses a row. date_key is the IST date
as an integer, YYYYMMDD.
"""

from datetime import timedelta
from pathlib import Path

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import BooleanType, DecimalType, IntegerType, LongType, StringType, StructField, StructType

from pipeline.catalog import Catalog, load_catalog
from pipeline.common.gold import GoldError, GoldResult, Input, ist_date, scalar, write_gold
from pipeline.common.logging_utils import JobLogger

JOB = "star_schema"
UNKNOWN_KEY = -1
DATE_BUFFER_DAYS = 30


def numbered(df: DataFrame, key: str, *order: str) -> DataFrame:
    """A surrogate key: 1, 2, 3, … in natural-key order."""
    return df.withColumn(key, F.row_number().over(Window.orderBy(*order)).cast("long"))


def build_dim_customer(customers: DataFrame) -> DataFrame:
    dim = numbered(customers, "customer_key", "customer_id").select(
        "customer_key", "customer_id", "customer_name", "email", F.coalesce("city", F.lit("Unknown")).alias("city"))
    unknown = dim.sparkSession.createDataFrame(
        [(UNKNOWN_KEY, None, "Unknown", None, "Unknown")],
        StructType([StructField("customer_key", LongType()), StructField("customer_id", LongType()),
                    StructField("customer_name", StringType()), StructField("email", StringType()), StructField("city", StringType())]))
    return unknown.unionByName(dim)


def build_dim_product(products: DataFrame) -> DataFrame:
    dim = numbered(products, "product_key", "product_id").select(
        "product_key", "product_id", "product_name", F.col("category_name").alias("category"), "price", "active")
    unknown = dim.sparkSession.createDataFrame(
        [(UNKNOWN_KEY, None, "Unknown", "Unknown", None, None)],
        StructType([StructField("product_key", LongType()), StructField("product_id", LongType()),
                    StructField("product_name", StringType()), StructField("category", StringType()),
                    StructField("price", DecimalType(12, 2)), StructField("active", BooleanType())]))
    return unknown.unionByName(dim)


def date_key(date_column: str = "full_date") -> Column:
    return F.date_format(F.col(date_column), "yyyyMMdd").cast(IntegerType())


def build_dim_date(spark: SparkSession, orders: DataFrame) -> DataFrame:
    """Every IST day from 30 days before the first order to 30 days after the last."""
    day = ist_date(F.col("order_timestamp"))
    bounds = orders.select(F.min(day).alias("first"), F.max(day).alias("last")).first()
    if bounds is None or bounds["first"] is None:
        raise GoldError("no orders: cannot build dim_date")
    first, last = bounds["first"] - timedelta(days=DATE_BUFFER_DAYS), bounds["last"] + timedelta(days=DATE_BUFFER_DAYS)
    days = spark.createDataFrame([(first, last)], ["first", "last"]).select(
        F.explode(F.sequence("first", "last", F.expr("interval 1 day"))).alias("full_date"))
    day_of_week = F.expr("weekday(full_date) + 1")  # 1 = Monday … 7 = Sunday (ISO 8601)
    return days.select(
        date_key().alias("date_key"), "full_date",
        F.year("full_date").alias("year"), F.month("full_date").alias("month"), F.dayofmonth("full_date").alias("day"),
        day_of_week.alias("day_of_week"), F.date_format("full_date", "EEEE").alias("day_name"),
        F.date_format("full_date", "MMMM").alias("month_name"), (day_of_week >= 6).alias("is_weekend"),
        F.quarter("full_date").alias("quarter"))


def build_fact_sales(enriched: DataFrame, dim_customer: DataFrame, dim_product: DataFrame) -> DataFrame:
    customers = dim_customer.where(F.col("customer_key") != UNKNOWN_KEY).select("customer_id", "customer_key")
    products = dim_product.where(F.col("product_key") != UNKNOWN_KEY).select("product_id", "product_key")
    facts = enriched.join(customers, "customer_id", "left").join(products, "product_id", "left")
    return numbered(facts, "sale_key", "order_id", "line_no").select(
        "sale_key", "order_id", "line_no",
        F.coalesce("customer_key", F.lit(UNKNOWN_KEY).cast("long")).alias("customer_key"),
        F.coalesce("product_key", F.lit(UNKNOWN_KEY).cast("long")).alias("product_key"),
        F.date_format(ist_date(F.col("order_timestamp")), "yyyyMMdd").cast(IntegerType()).alias("date_key"),
        "quantity", "unit_price", "line_total", "discount_per_unit",
        "customer_found", "product_found", "order_status", "order_timestamp")


def missing_keys(fact: DataFrame, dim: DataFrame, key: str) -> int:
    return fact.select(key).distinct().join(dim.select(key), key, "left_anti").count()


def check_schema(fact: DataFrame, dims: dict[str, DataFrame], enriched_rows: int) -> list[str]:
    """Referential integrity: unique keys, Unknown members, every fact key found in its dimension."""
    problems, checks = [], []
    for name, dim, key in (("dim_customer", dims["dim_customer"], "customer_key"), ("dim_product", dims["dim_product"], "product_key"),
                           ("dim_date", dims["dim_date"], "date_key"), ("fact_sales", fact, "sale_key")):
        rows, distinct = dim.count(), dim.select(key).distinct().count()
        if rows != distinct:
            problems.append(f"{name}.{key} is not unique ({rows:,} rows, {distinct:,} keys)")
    for name, key in (("dim_customer", "customer_key"), ("dim_product", "product_key")):
        if not dims[name].where(F.col(key) == UNKNOWN_KEY).count():
            problems.append(f"{name} has no Unknown member")
    for name, key in (("dim_customer", "customer_key"), ("dim_product", "product_key"), ("dim_date", "date_key")):
        missing = missing_keys(fact, dims[name], key)
        checks.append(f"fact_sales.{key} in {name}: {missing:,} missing")
        if missing:
            problems.append(f"{missing:,} fact_sales.{key} values are not in {name}")
    facts = fact.count()
    checks.append(f"rows: fact_sales {facts:,} = enriched_orders {enriched_rows:,}")
    if facts != enriched_rows:
        problems.append(f"fact_sales has {facts:,} rows, enriched_orders {enriched_rows:,}")
    if problems:
        raise GoldError("star schema: " + "; ".join(problems))
    return checks


def run(spark: SparkSession, analytics_dir: Path, inputs: dict[str, Input], enriched: Input, run_id: str, log: JobLogger,
        catalog: Catalog | None = None) -> list[GoldResult]:
    catalog = catalog or load_catalog()
    dims = {"dim_customer": build_dim_customer(inputs["customers"].df).cache(),
            "dim_product": build_dim_product(inputs["products"].df).cache(),
            "dim_date": build_dim_date(spark, enriched.df).cache()}
    fact = build_fact_sales(enriched.df, dims["dim_customer"], dims["dim_product"]).cache()
    checks = check_schema(fact, dims, enriched.rows)
    unknown = {k: scalar(fact, F.sum(F.when(F.col(k) == UNKNOWN_KEY, 1).otherwise(0))) or 0 for k in ("customer_key", "product_key")}
    log.info("Built the star schema", dataset="fact_sales", rows=enriched.rows, unknown_customer=unknown["customer_key"],
             unknown_product=unknown["product_key"], dim_date_days=dims["dim_date"].count())
    batch = enriched.batch_id
    results = []
    for name, df, key, source in (("dim_customer", dims["dim_customer"], "customer_key", "customers"),
                                  ("dim_product", dims["dim_product"], "product_key", "products"),
                                  ("dim_date", dims["dim_date"], "date_key", "enriched_orders")):
        src = {source: inputs.get(source, enriched)}
        results.append(write_gold(df, analytics_dir, name, batch, run_id, JOB, src, expected_rows=df.count(), catalog=catalog, sort=[key]))
    results.append(write_gold(fact, analytics_dir, "fact_sales", batch, run_id, JOB, {"enriched_orders": enriched},
                              expected_rows=enriched.rows, checks=checks, catalog=catalog, sort=["sale_key"]))
    for df in (*dims.values(), fact):
        df.unpersist()
    return results
