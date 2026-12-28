"""Payment aggregates from processed payments: per day and method, and per method (phase B7).

A payment is not revenue (R14 is about order lines); these tables answer how customers pay and
how often payments fail. success_rate = successful / total; it is NULL, not an error, when there
were no payments (a method that nobody used in the period still gets a row in the method summary).
"""

from pathlib import Path

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

from pipeline.catalog import Catalog, load_catalog
from pipeline.common.gold import GoldError, GoldResult, ist_date, read_processed, scalar, write_gold
from pipeline.common.logging_utils import JobLogger

JOB = "payment_analysis"
MONEY = "decimal(22,2)"


def status_count(status: str) -> Column:
    return F.count(F.when(F.col("payment_status") == status, True))


def rate(part: str, whole: str) -> Column:
    return F.when(F.col(whole) > 0, F.round(F.col(part) / F.col(whole), 4))


def build_payment_analysis(payments: DataFrame) -> DataFrame:
    grouped = payments.withColumn("payment_date", ist_date(F.col("payment_timestamp"))).groupBy("payment_date", "payment_method").agg(
        F.count("*").alias("total_payments"), status_count("SUCCESS").alias("successful_count"),
        status_count("FAILED").alias("failed_count"), status_count("PENDING").alias("pending_count"),
        status_count("REFUNDED").alias("refunded_count"),
        F.coalesce(F.sum(F.when(F.col("payment_status") == "SUCCESS", F.col("amount"))), F.lit(0)).cast(MONEY)
        .alias("total_amount_successful"))
    return grouped.withColumn("success_rate", rate("successful_count", "total_payments")).select(
        "payment_date", "payment_method", "total_payments", "successful_count", "failed_count", "pending_count", "refunded_count",
        "success_rate", "total_amount_successful")


def build_payment_method_summary(payments: DataFrame, methods: list[str]) -> DataFrame:
    """One row per payment method the catalog knows, used or not. total_amount is every attempt's amount."""
    known = payments.sparkSession.createDataFrame([(m,) for m in methods], ["payment_method"])
    stats = payments.groupBy("payment_method").agg(
        F.count("*").alias("total_count"), status_count("SUCCESS").alias("successful_count"), status_count("FAILED").alias("failed_count"),
        F.sum("amount").cast(MONEY).alias("total_amount"), F.round(F.avg("amount"), 2).cast(MONEY).alias("avg_amount"))
    joined = known.join(stats, "payment_method", "full")
    return joined.select(
        "payment_method",
        *[F.coalesce(F.col(c), F.lit(0)).cast("long").alias(c) for c in ("total_count", "successful_count", "failed_count")],
        F.coalesce("total_amount", F.lit(0)).cast(MONEY).alias("total_amount"), "avg_amount").withColumn(
        "success_rate", rate("successful_count", "total_count")).select(
        "payment_method", "total_count", "successful_count", "failed_count", "success_rate", "total_amount", "avg_amount")


def run(spark: SparkSession, processed_dir: Path, output_dir: Path, run_id: str, log: JobLogger,
        catalog: Catalog | None = None) -> list[GoldResult]:
    catalog = catalog or load_catalog()
    payments = read_processed(spark, processed_dir, "payments", catalog)
    column = catalog.dataset("payments").column("payment_method")
    methods = list(column.allowed or []) if column else []
    daily = build_payment_analysis(payments.df).cache()
    by_method = build_payment_method_summary(payments.df, methods).cache()
    checks = []
    for name, df, count_column in (("payment_analysis", daily, "total_payments"), ("payment_method_summary", by_method, "total_count")):
        counted = scalar(df, F.sum(count_column)) or 0
        mark = "✓" if counted == payments.rows else "✗"
        checks.append(f"SUM({name}.{count_column}) = {counted:,} = processed payments {payments.rows:,} {mark}")
        if counted != payments.rows:
            raise GoldError(f"{name} counts {counted:,} payments, processed payments has {payments.rows:,}")
    parts = scalar(daily, F.sum(F.col("successful_count") + F.col("failed_count") + F.col("pending_count") + F.col("refunded_count"))) or 0
    if parts != payments.rows:
        raise GoldError(f"payment_analysis status counts add up to {parts:,}, not {payments.rows:,}")
    results = []
    for name, df, sort in (("payment_analysis", daily, ["payment_date", "payment_method"]),
                           ("payment_method_summary", by_method, ["payment_method"])):
        rows = df.count()
        log.info(f"Aggregated {name}", dataset=name, input_rows=payments.rows, output_rows=rows)
        results.append(write_gold(df.withColumn("run_id", F.lit(run_id)), output_dir, name, payments.batch_id, run_id, JOB,
                                  {"payments": payments}, expected_rows=rows, checks=checks, catalog=catalog, sort=sort))
        df.unpersist()
    return results
