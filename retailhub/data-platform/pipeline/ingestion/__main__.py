"""Land new data in the lake's raw layer: export files or MySQL, full or incremental (phase B11).

    docker compose run --rm pipeline python -m pipeline.ingestion --mode full
    docker compose run --rm pipeline python -m pipeline.ingestion --mode incremental
    docker compose run --rm pipeline python -m pipeline.ingestion --mode auto --source mysql

The watermark is the lake's (<lake>/state/watermarks.json): the newest updated_at processed per
dataset. This only lands data; it never moves the watermark. `python -m pipeline` moves it, once
the landed data has been cleaned, joined, aggregated and checked. Landing the same changes twice
is harmless: cleaning keeps one row per business key.

- mysql, incremental: SELECT … WHERE updated_at > watermark (orders: the greatest updated_at of
  the order and its items, as the export computes it). A dataset without a watermark: full.
- files, incremental: timestamped increments (orders_20261228T120000Z.csv) not landed yet; the
  export file itself only if it changed, and then whole (an overwritten file has no "new rows").
"""

import argparse
import sys
from pathlib import Path

from pipeline.common.config import load_settings
from pipeline.common.lake import ensure_lake
from pipeline.common.logging_utils import JobLogger
from pipeline.incremental.watermark import WatermarkStore
from pipeline.runner import MODES, SOURCES, resolve_mode


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=MODES, default="full")
    parser.add_argument("--source", choices=SOURCES, default="files")
    parser.add_argument("--source-dir", type=Path, default=settings.source_dir, help="with --source files")
    parser.add_argument("--lake-dir", type=Path, default=settings.lake_dir)
    args = parser.parse_args(argv)
    if args.lake_dir == settings.lake_dir:
        ensure_lake(settings.data_dir)
    mode = resolve_mode(args.mode, args.lake_dir)
    raw_dir = args.lake_dir / "raw"
    log = JobLogger(f"{args.source}_ingestion", log_dir=settings.logs_dir)
    try:
        if args.source == "files":
            from pipeline.catalog import load_catalog
            from pipeline.ingestion.file_ingestion import chosen_datasets, ingest
            from pipeline.ingestion.file_ingestion import render as render_files

            catalog = load_catalog()
            files = ingest(args.source_dir, raw_dir, chosen_datasets("all", args.source_dir, catalog), log, catalog,
                           incremental=mode == "incremental")
            print(render_files(files, raw_dir, False))
            failed = [r.dataset for r in files if r.status == "ERROR"]
        else:
            from pipeline.ingestion import mysql_extractor

            since = {k: v.last_watermark for k, v in WatermarkStore(args.lake_dir).load().items()}
            engine = mysql_extractor.make_engine(settings)
            try:
                pulled = mysql_extractor.extract(mysql_extractor.database_fetch(engine), mysql_extractor.NAMES, raw_dir, None,
                                                 mode == "incremental", log, since=since)
            finally:
                engine.dispose()
            print(mysql_extractor.render(pulled, raw_dir))
            failed = [r.dataset for r in pulled if r.status == "ERROR"]
    finally:
        log.close()
    print(f"\nMode: {mode}. The watermarks move when `python -m pipeline` has processed what landed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
