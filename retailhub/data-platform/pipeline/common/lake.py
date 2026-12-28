"""The data lake's layers, and the rules every job follows (phase B3).

    data/lake/raw/        Bronze: data exactly as it arrived, one folder per ingestion batch
    data/lake/processed/  Silver: cleaned, validated, standardised, deduplicated
    data/lake/analytics/  Gold: joined datasets and aggregates for reporting
    data/lake/rejected/   rows that failed a rule, with rule_id, reason, source and run_id

Where each dataset lives in each layer comes from the catalog (pipeline/catalog/schemas.yaml).

The lake rules. These are conventions the jobs are written to follow, not checks the code enforces:

1. Never overwrite raw files. Each ingestion writes a new
   <dataset>/ingest_date=YYYY-MM-DD/batch_id=<time>-<run>/ folder, and a landed file is never
   changed, replaced or deleted. A rerun lands beside the earlier batch.
2. Write each layer only from the layer before it: raw → processed (and rejected) → analytics.
   No job reads a source system and writes processed/; no job reads raw/ and writes analytics/.
   So every number in analytics/ can be traced back through processed/ to a raw batch.
3. Every output carries the run_id: in its manifest, and in every log line about it
   (data/logs/). The audit trail (data/logs/runs.jsonl) has one line per run.
4. Processed and analytics outputs are idempotent: running a job again for the same input
   replaces that run's output partition (written to a temporary folder, then swapped in), never
   the whole dataset and never appended twice. Raw is the exception: it only ever grows (rule 1).
   (The processed and analytics jobs arrive in phase B5 onwards.)
"""

from pathlib import Path

from pipeline.catalog import Catalog, load_catalog


def ensure_lake(data_dir: Path, catalog: Catalog | None = None) -> list[Path]:
    """Create every layer folder the catalog names, plus logs/. Returns the folders it made."""
    catalog = catalog or load_catalog()
    wanted = [data_dir / root for root in catalog.layers.values()]
    for entry in catalog.datasets.values():
        wanted += [data_dir / location for location in entry.locations.values()]
    wanted += [data_dir / item.location for item in catalog.analytics.values()]
    wanted.append(data_dir / "logs")
    made = []
    for folder in wanted:
        if not folder.is_dir():
            folder.mkdir(parents=True, exist_ok=True)
            made.append(folder)
    return made


def latest_batch(dataset_dir: Path) -> Path | None:
    """The newest ingest_date=…/batch_id=… folder (batch ids start with their UTC time, so they sort)."""
    batches = sorted(dataset_dir.glob("ingest_date=*/batch_id=*"), key=lambda p: (p.parent.name, p.name))
    return batches[-1] if batches else None


def main() -> None:
    from pipeline.common.config import load_settings

    settings = load_settings()
    made = ensure_lake(settings.data_dir)
    print(f"Lake ready under {settings.lake_dir}: {len(made)} folders created")


if __name__ == "__main__":
    main()
