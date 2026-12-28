"""Run the B7 aggregations: analytics (and processed) → analytics.

    docker compose run --rm pipeline python -m pipeline.aggregation
    docker compose run --rm pipeline python -m pipeline.aggregation --job sales

    --job sales      daily-sales, monthly-sales, product-performance, customer-analysis   (from enriched-orders)
          payments   payment-analysis, payment-method-summary                             (from processed/payments)
          inventory  inventory-status, low-stock-alerts                                   (from processed/inventory, products)

Revenue is R14: line_total of PLACED, SHIPPED and DELIVERED order lines (pipeline/common/revenue.py).
Defaults: --input-dir and --output-dir are the lake's analytics/; --processed-dir is the processed/
folder next to --input-dir. Exit code 1 if a reconciliation fails; that job publishes nothing.
"""

import argparse
import sys
from pathlib import Path

from pipeline.aggregation import inventory_analysis, payment_analysis, sales_aggregation
from pipeline.common.config import load_settings
from pipeline.common.gold import GoldError, GoldResult
from pipeline.common.lake import ensure_lake
from pipeline.common.logging_utils import JobLogger, record_run
from pipeline.common.spark import get_spark
from pipeline.transformation.__main__ import render

JOB = "aggregation"
JOBS = ("sales", "payments", "inventory")


def run(analytics_dir: Path, output_dir: Path, processed_dir: Path, jobs: list[str], log: JobLogger) -> tuple[list[GoldResult], list[str]]:
    spark = get_spark()
    results: list[GoldResult] = []
    failures = []
    for job in jobs:
        try:
            if job == "sales":
                results += sales_aggregation.run(spark, analytics_dir, output_dir, log.run_id, log)
            elif job == "payments":
                results += payment_analysis.run(spark, processed_dir, output_dir, log.run_id, log)
            else:
                results += inventory_analysis.run(spark, processed_dir, output_dir, log.run_id, log)
        except GoldError as error:
            log.error(f"Aggregation {job} failed: {error}", dataset=job)
            failures.append(f"{job}: {error}")
    return results, failures


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input-dir", type=Path, default=settings.lake_dir / "analytics")
    parser.add_argument("--output-dir", type=Path, default=settings.lake_dir / "analytics")
    parser.add_argument("--processed-dir", type=Path, default=None)
    parser.add_argument("--job", choices=[*JOBS, "all"], default="all")
    args = parser.parse_args(argv)
    if args.output_dir == settings.lake_dir / "analytics":
        ensure_lake(settings.data_dir)
    log = JobLogger(JOB, log_dir=settings.logs_dir)
    jobs = list(JOBS) if args.job == "all" else [args.job]
    results, failures = run(args.input_dir, args.output_dir, args.processed_dir or args.input_dir.parent / "processed", jobs, log)
    if results:
        print(render("Aggregation Summary (B7)", results))
    for failure in failures:
        print(f"FAILED: {failure}")
    record_run(settings.logs_dir, log, "FAILED" if failures else "OK", jobs=jobs, failures=failures,
               outputs={r.name: {"rows": r.rows, "partition": r.partition} for r in results})
    log.close()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
