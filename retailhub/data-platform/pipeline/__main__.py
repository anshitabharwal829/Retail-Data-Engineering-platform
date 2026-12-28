"""The whole pipeline after ingestion: clean → join → aggregate (phases B5-B7).

    docker compose run --rm pipeline python -m pipeline --all
    docker compose run --rm pipeline python -m pipeline --all --raw-dir /data/test-lake/raw --lake-dir /data/test-lake

Each stage reads the one before it: raw/ → processed/ and rejected/ → analytics/. If a stage
fails, the later ones do not run. Exit code 1 if anything failed.
"""

import argparse
import sys
from pathlib import Path

from pipeline.aggregation.__main__ import main as aggregation_main
from pipeline.cleaning.__main__ import main as cleaning_main
from pipeline.common.config import load_settings
from pipeline.transformation.__main__ import main as transformation_main


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true", required=True, help="run cleaning, then joins, then aggregations")
    parser.add_argument("--raw-dir", type=Path, default=settings.raw_dir)
    parser.add_argument("--lake-dir", type=Path, default=settings.lake_dir)
    args = parser.parse_args(argv)
    lake = args.lake_dir
    stages = [
        ("cleaning", lambda: cleaning_main(["--input-dir", str(args.raw_dir), "--output-dir", str(lake / "processed"),
                                            "--reject-dir", str(lake / "rejected")])),
        ("transformation", lambda: transformation_main(["--input-dir", str(lake / "processed"), "--output-dir", str(lake / "analytics")])),
        ("aggregation", lambda: aggregation_main(["--input-dir", str(lake / "analytics"), "--output-dir", str(lake / "analytics"),
                                                  "--processed-dir", str(lake / "processed")])),
    ]
    for name, stage in stages:
        print(f"\n=== {name} ===\n", flush=True)
        if stage() != 0:
            print(f"\nStopped: {name} failed, so the later stages did not run.")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
