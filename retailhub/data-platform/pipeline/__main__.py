"""The whole pipeline: (land →) clean → join → aggregate, with quality checks (phases B5-B7, B10, B11).

    docker compose run --rm pipeline python -m pipeline --all
    docker compose run --rm pipeline python -m pipeline --all --mode incremental      # only what changed (B11)
    docker compose run --rm pipeline python -m pipeline --all --mode auto --source files   # land the exports first
    docker compose run --rm pipeline python -m pipeline --all --raw-dir /data/test-lake/raw --lake-dir /data/test-lake
    docker compose run --rm pipeline python -m pipeline --from transformation       # processed/ as it is
    docker compose run --rm pipeline python -m pipeline --from quality              # only the checks
    docker compose run --rm pipeline python -m pipeline --reset-watermarks          # the next run is a full load

Each stage reads the one before it: raw/ → processed/ and rejected/ → analytics/, and the
quality checks run after each. A failure stops the run there; what earlier stages published
stays, so a rerun can start from the failed stage with --from. Logs: <lake>/logs/<run_id>.jsonl;
one audit record per run in <lake>/logs/audit.jsonl, the last one also in latest_run.json.

--mode full (default) reads every raw batch; incremental reads only the raw batches and rows after
each dataset's watermark (<lake>/state/watermarks.json) and merges them into processed/; auto is
full until a run has saved watermarks. The watermarks move only when the whole run succeeds.
--source files|mysql adds an ingestion stage before cleaning (without it, raw/ is used as it is).
Exit code 1 if the run failed.
"""

import argparse
import sys
from pathlib import Path

from pipeline.common.config import load_settings
from pipeline.common.lake import ensure_lake
from pipeline.incremental.watermark import WatermarkStore
from pipeline.runner import MODES, SOURCES, STAGES, run_pipeline, summary


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--all", action="store_true", help="every stage: (ingestion,) cleaning, transformation, aggregation")
    which.add_argument("--from", dest="from_stage", choices=STAGES, help="start at this stage (the ones before it are skipped)")
    which.add_argument("--reset-watermarks", action="store_true", help="forget the watermarks: the next run is a full load")
    parser.add_argument("--mode", choices=MODES, default="full", help="full (default), incremental, or auto")
    parser.add_argument("--source", choices=SOURCES, default=None, help="land new data first: export files or MySQL")
    parser.add_argument("--source-dir", type=Path, default=None, help="with --source files; default $DATA_DIR/exports")
    parser.add_argument("--raw-dir", type=Path, default=None, help="default: <lake-dir>/raw")
    parser.add_argument("--lake-dir", type=Path, default=settings.lake_dir)
    args = parser.parse_args(argv)
    if args.reset_watermarks:
        store = WatermarkStore(args.lake_dir)
        print(f"Watermarks removed: {store.path}" if store.reset() else f"No watermarks to remove: {store.path}")
        print("The next run is a full load.")
        return 0
    if args.lake_dir == settings.lake_dir:
        ensure_lake(settings.data_dir)
    try:
        report = run_pipeline(args.raw_dir or args.lake_dir / "raw", args.lake_dir, args.from_stage, mode=args.mode,
                              source=args.source, source_dir=args.source_dir)
    except ValueError as error:
        parser.error(str(error))
    print("\n" + summary(report))
    return 0 if report.status == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
