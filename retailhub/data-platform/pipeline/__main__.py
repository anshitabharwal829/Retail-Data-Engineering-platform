"""The whole pipeline after ingestion: clean → join → aggregate, with quality checks (phases B5-B7, B10).

    docker compose run --rm pipeline python -m pipeline --all
    docker compose run --rm pipeline python -m pipeline --all --raw-dir /data/test-lake/raw --lake-dir /data/test-lake
    docker compose run --rm pipeline python -m pipeline --from transformation       # processed/ as it is
    docker compose run --rm pipeline python -m pipeline --from quality              # only the checks

Each stage reads the one before it: raw/ → processed/ and rejected/ → analytics/, and the
quality checks run after each. A failure stops the run there; what earlier stages published
stays, so a rerun can start from the failed stage with --from. Logs: <lake>/logs/<run_id>.jsonl;
one audit record per run in <lake>/logs/audit.jsonl, the last one also in latest_run.json.
Exit code 1 if the run failed.
"""

import argparse
import sys
from pathlib import Path

from pipeline.common.config import load_settings
from pipeline.common.lake import ensure_lake
from pipeline.runner import STAGES, run_pipeline, summary


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--all", action="store_true", help="every stage: cleaning, transformation, aggregation")
    which.add_argument("--from", dest="from_stage", choices=STAGES, help="start at this stage (the ones before it are skipped)")
    parser.add_argument("--raw-dir", type=Path, default=None, help="default: <lake-dir>/raw")
    parser.add_argument("--lake-dir", type=Path, default=settings.lake_dir)
    args = parser.parse_args(argv)
    if args.lake_dir == settings.lake_dir:
        ensure_lake(settings.data_dir)
    report = run_pipeline(args.raw_dir or args.lake_dir / "raw", args.lake_dir, args.from_stage or "cleaning")
    print("\n" + summary(report))
    return 0 if report.status == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
