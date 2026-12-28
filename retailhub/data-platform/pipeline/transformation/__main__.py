"""Run the B6 joins: processed → analytics (enriched orders, payment summary, star schema).

    docker compose run --rm pipeline python -m pipeline.transformation
    docker compose run --rm pipeline python -m pipeline.transformation \\
        --input-dir /data/test-lake/processed --output-dir /data/test-lake/analytics

Defaults: the lake's processed/ and analytics/. Exit code 1 if a check fails; nothing of the
failed step is published.
"""

import argparse
import sys
from pathlib import Path

from pipeline.common.config import load_settings
from pipeline.common.gold import GoldError, GoldResult, read_gold
from pipeline.common.lake import ensure_lake
from pipeline.common.logging_utils import JobLogger, record_run
from pipeline.common.report import summary_table
from pipeline.common.spark import get_spark
from pipeline.transformation import join_retail_data, star_schema

JOB = "transformation"


def run(processed_dir: Path, analytics_dir: Path, log: JobLogger) -> list[GoldResult]:
    spark = get_spark()
    results, inputs = join_retail_data.run(spark, processed_dir, analytics_dir, log.run_id, log)
    enriched = read_gold(spark, analytics_dir, "enriched_orders")
    results += star_schema.run(spark, analytics_dir, inputs, enriched, log.run_id, log)
    return results


def render(title: str, results: list[GoldResult]) -> str:
    rows = [[r.name, f"{r.rows:,}", ", ".join(f"{k} {v:,}" for k, v in r.input_rows.items()), r.partition] for r in results]
    table = summary_table(title, ["Output", "Rows", "Input rows", "Partition"], rows, right=(1,))
    checks: list[str] = []
    for r in results:  # outputs of one job share its checks: list each once
        checks += [f"  {r.name}: {c}" for c in r.checks if not any(line.endswith(f": {c}") for line in checks)]
    return table + ("\n\nChecks:\n" + "\n".join(checks) if checks else "")


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input-dir", type=Path, default=settings.lake_dir / "processed")
    parser.add_argument("--output-dir", type=Path, default=settings.lake_dir / "analytics")
    args = parser.parse_args(argv)
    if args.output_dir == settings.lake_dir / "analytics":
        ensure_lake(settings.data_dir)
    log = JobLogger(JOB, log_dir=settings.logs_dir)
    try:
        results = run(args.input_dir, args.output_dir, log)
    except GoldError as error:
        log.error(f"Transformation failed: {error}")
        record_run(settings.logs_dir, log, "FAILED", error=str(error))
        log.close()
        print(f"FAILED: {error}")
        return 1
    print(render("Join and Star Schema Summary (B6)", results))
    record_run(settings.logs_dir, log, "OK", input_dir=str(args.input_dir), output_dir=str(args.output_dir),
               outputs={r.name: {"rows": r.rows, "partition": r.partition, "checks": r.checks} for r in results})
    log.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
