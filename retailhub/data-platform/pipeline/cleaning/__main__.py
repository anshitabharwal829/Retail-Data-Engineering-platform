"""Run the cleaning jobs: raw → processed and rejected (phase B5).

    docker compose run --rm pipeline python -m pipeline.cleaning
    docker compose run --rm pipeline python -m pipeline.cleaning --dataset customers
    docker compose run --rm pipeline python -m pipeline.cleaning --input-dir /data/test-lake/raw \\
        --output-dir /data/test-lake/processed --reject-dir /data/test-lake/rejected

Defaults: the lake's raw/, processed/ and rejected/. Each dataset prints its reconciliation
(input = valid + rejected + duplicates); a job whose counts do not add up fails, publishes
nothing, and makes the exit code 1. The other datasets still run.
"""

import argparse
import sys
from pathlib import Path

from pipeline.cleaning import CLEANERS
from pipeline.cleaning.base_cleaner import CleanResult
from pipeline.common.config import load_settings
from pipeline.common.lake import ensure_lake
from pipeline.common.logging_utils import JobLogger, new_run_id, record_run
from pipeline.common.reconciliation import render_summary
from pipeline.common.report import duration
from pipeline.common.spark import get_spark
from pipeline.incremental.watermark import Watermark

JOB = "cleaning"


def run(input_dir: Path, output_dir: Path, reject_dir: Path, names: list[str], log: JobLogger,
        since: dict[str, Watermark] | None = None) -> list[CleanResult]:
    """since: per dataset, the watermark of an incremental run (a dataset without one gets a full load)."""
    spark = get_spark()
    results = []
    for name in names:
        cleaner = CLEANERS[name](log=log)
        mark = (since or {}).get(name)
        log.info("Cleaning started", dataset=name, input_dir=str(input_dir), mode="incremental" if mark else "full",
                 watermark=mark.last_watermark if mark else None)
        result = cleaner.run(spark, input_dir, output_dir, reject_dir, log.run_id, since=mark)
        if result.status == "UNCHANGED":
            log.info("Nothing new since the watermark", dataset=name, incremental_input=0, watermark=result.watermark)
        elif result.status == "FAILED":
            log.error(f"Cleaning failed: {result.error}", dataset=name)
        elif result.status == "SKIPPED":
            log.warning("Nothing to clean: " + "; ".join(result.notes), dataset=name)
        else:
            r = result.reconciliation
            assert r is not None
            log.info("Cleaned", dataset=name, input_rows=r.input_rows, valid_rows=r.valid_rows, rejected_rows=r.rejected_rows,
                     duplicates_removed=r.duplicates_removed, amount_recalculated=result.recalculated, rule_counts=result.rule_counts,
                     partition=result.partition, duration_seconds=round(result.seconds, 2))
            if result.incremental:
                log.info("Merged into processed", dataset=name, **result.incremental)
            for note in result.notes:
                log.warning(note, dataset=name)
        results.append(result)
    return results


def render(results: list[CleanResult]) -> str:
    parts = []
    for result in results:
        if result.reconciliation is not None:
            rules = ", ".join(f"{k} {v:,}" for k, v in sorted(result.rule_counts.items())) or "none"
            extra = [f"  rejected by rule: {rules}"]
            if result.recalculated:
                extra.append(f"  amounts recalculated (R09): {result.recalculated:,}")
            extra += [f"  note: {note}" for note in result.notes]
            if result.incremental:
                i = result.incremental
                extra.append(f"  incremental: {i['incremental_input']:,} read, {i['new_valid']:,} new, {i['updated']:,} updated, "
                             f"{i['unchanged']:,} unchanged → {i['merged_output']:,} rows")
            extra.append(f"  partition: {result.partition} ({duration(result.seconds)})")
            parts.append(result.reconciliation.render() + "\n" + "\n".join(extra))
        else:
            parts.append(f"clean_{result.dataset}: {result.status}: {result.error or '; '.join(result.notes)}")
    done = [r.reconciliation for r in results if r.reconciliation is not None]
    if done:
        parts.append(render_summary("Cleaning Summary", done))
    return "\n\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input-dir", type=Path, default=settings.raw_dir)
    parser.add_argument("--output-dir", type=Path, default=settings.lake_dir / "processed")
    parser.add_argument("--reject-dir", type=Path, default=settings.lake_dir / "rejected")
    parser.add_argument("--dataset", choices=[*CLEANERS, "all"], default="all")
    args = parser.parse_args(argv)

    if args.input_dir == settings.raw_dir:
        ensure_lake(settings.data_dir)
    log = JobLogger(JOB, run_id=new_run_id(), log_dir=settings.logs_dir)
    names = list(CLEANERS) if args.dataset == "all" else [args.dataset]
    results = run(args.input_dir, args.output_dir, args.reject_dir, names, log)
    print(render(results))
    failed = [r.dataset for r in results if r.status == "FAILED"]
    record_run(settings.logs_dir, log, "FAILED" if failed else "OK", input_dir=str(args.input_dir),
               output_dir=str(args.output_dir), reject_dir=str(args.reject_dir),
               datasets={r.dataset: {"status": r.status, "partition": r.partition, "error": r.error,
                                     **(r.reconciliation.as_dict() if r.reconciliation else {})} for r in results})
    log.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
