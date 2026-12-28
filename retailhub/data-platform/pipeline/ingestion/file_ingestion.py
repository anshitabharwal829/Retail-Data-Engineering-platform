"""Land the exported files, unchanged, in the lake's raw layer (phases B2, B3).

    docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion
    docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion --source-dir /data/dirty --output-dir /tmp/lake/raw
    docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion --dataset customers --show-types

Defaults: --source-dir $DATA_DIR/exports, --output-dir $DATA_DIR/lake/raw.

For each dataset in the catalog it reads the file once to check it against the catalog entry
(columns or fields, types, broken lines, encoding), then copies the bytes as they are to
raw/<dataset>/ingest_date=…/batch_id=…/<file>, with a _manifest.json. Findings are reported,
never fixed: cleaning is phase B5's job. A file is only refused (ERROR) if it cannot be read.
Lake rule 1: a landed file is never overwritten; every run is a new batch_id folder.
"""

import argparse
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pipeline.catalog import Catalog, DatasetEntry, load_catalog
from pipeline.common.config import load_settings
from pipeline.common.lake import ensure_lake
from pipeline.common.landing import batch_dir, iso, sha256, utc_now, write_manifest
from pipeline.common.logging_utils import JobLogger, record_run
from pipeline.common.profiling import profile_file
from pipeline.common.report import duration, summary_table

JOB = "file_ingestion"


@dataclass
class Result:
    dataset: str
    status: str  # OK, WARN or ERROR
    rows: int = 0
    columns: int = 0
    path: Path | None = None
    seconds: float = 0.0
    findings: list[str] = field(default_factory=list)
    types: dict[str, dict[str, Any]] = field(default_factory=dict)


def ingest_dataset(entry: DatasetEntry, source_dir: Path, output_dir: Path, log: JobLogger,
                   run_started: datetime | None = None) -> Result:
    started_at = utc_now()
    started = time.monotonic()
    source = source_dir / entry.file
    if not source.is_file():
        log.error(f"Source file not found: {source}", dataset=entry.name, path=str(source))
        return Result(entry.name, "ERROR", findings=[f"source file not found: {source}"])

    try:
        profile = profile_file(source, entry)
    except OSError as error:
        log.error(f"Cannot read {source}: {error}", dataset=entry.name)
        return Result(entry.name, "ERROR", findings=[f"cannot read: {error}"])

    # Land the bytes exactly as they are; rename last, so a half-copied file is never seen
    target_dir = batch_dir(output_dir, entry.name, run_started or started_at, log.run_id)  # one batch_id per run
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / entry.file
    partial = target.with_name(target.name + ".partial")
    shutil.copyfile(source, partial)
    checksum = sha256(partial)
    if checksum != sha256(source):
        partial.unlink()
        raise OSError(f"{source} changed while it was being landed")
    partial.replace(target)

    status = "ERROR" if profile.errors else "WARN" if profile.warnings else "OK"
    seconds = time.monotonic() - started
    write_manifest(target_dir, {
        "job_name": JOB, "run_id": log.run_id, "dataset": entry.name, "mode": "file",
        "source": str(source), "file": entry.file, "format": entry.format,
        "rows": profile.rows, "columns": profile.columns, "bytes": target.stat().st_size, "sha256": checksum,
        "status": status, "errors": profile.errors, "warnings": profile.warnings, "types": profile.types(),
        "started_at": iso(started_at), "finished_at": iso(utc_now()),
    })
    for problem in profile.errors:
        log.error(problem, dataset=entry.name)
    for warning in profile.warnings:
        log.warning(warning, dataset=entry.name)
    log.info(f"Landed {profile.rows:,} rows", dataset=entry.name, rows=profile.rows, columns=len(profile.columns),
             duration_seconds=round(seconds, 2), path=str(target), sha256=checksum, status=status)
    return Result(entry.name, status, profile.rows, len(profile.columns), target, seconds,
                  profile.errors + profile.warnings, profile.types())


def ingest(source_dir: Path, output_dir: Path, names: list[str], log: JobLogger, catalog: Catalog | None = None) -> list[Result]:
    catalog = catalog or load_catalog()
    log.info("File ingestion started", source_dir=str(source_dir), output_dir=str(output_dir), datasets=names)
    run_started = utc_now()
    return [ingest_dataset(catalog.dataset(name), source_dir, output_dir, log, run_started) for name in names]


def file_datasets(catalog: Catalog) -> list[str]:
    """Datasets that arrive as export files (not through the API)."""
    return [name for name, entry in catalog.datasets.items() if entry.source == "export"]


def chosen_datasets(choice: str, source_dir: Path, catalog: Catalog) -> list[str]:
    if choice != "all":
        return [choice]
    names = file_datasets(catalog)
    return [n for n in names if not catalog.datasets[n].optional_dataset or (source_dir / catalog.datasets[n].file).is_file()]


def render(results: list[Result], output_dir: Path, show_types: bool) -> str:
    def where(result: Result) -> str:
        if result.path is None:
            return "-"
        return str(result.path.relative_to(output_dir)) if result.path.is_relative_to(output_dir) else str(result.path)

    rows = [[r.dataset, f"{r.rows:,}", str(r.columns), r.status, where(r), duration(r.seconds)] for r in results]
    headers = ["Dataset", "Rows", "Cols", "Status", "Output path", "Duration"]
    parts = [summary_table("File Ingestion Summary", headers, rows, right=(1, 2, 5))]
    findings = [f"  {r.dataset}: {f}" for r in results for f in r.findings]
    if findings:
        parts.append("Findings (landed as they are; cleaning is phase B5):\n" + "\n".join(findings))
    if show_types:
        for r in results:
            lines = [f"  {'column':<24}{'expected':<11}{'inferred':<11}{'nulls':>9}{'mismatches':>12}"]
            lines += [f"  {c:<24}{t['expected'] or '-':<11}{t['inferred']:<11}{t['nulls']:>9,}{t['type_mismatches']:>12,}"
                      for c, t in r.types.items()]
            parts.append(f"{r.dataset}: expected vs inferred types\n" + "\n".join(lines))
    return "\n\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    catalog = load_catalog()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source-dir", type=Path, default=settings.source_dir)
    parser.add_argument("--output-dir", type=Path, default=settings.raw_dir)
    parser.add_argument("--dataset", choices=[*file_datasets(catalog), "all"], default="all")
    parser.add_argument("--show-types", action="store_true", help="print expected vs inferred type for every column")
    args = parser.parse_args(argv)

    if args.output_dir == settings.raw_dir:
        ensure_lake(settings.data_dir, catalog)
    log = JobLogger(JOB, log_dir=settings.logs_dir)
    results = ingest(args.source_dir, args.output_dir, chosen_datasets(args.dataset, args.source_dir, catalog), log, catalog)
    print(render(results, args.output_dir, args.show_types))
    failed = [r.dataset for r in results if r.status == "ERROR"]
    rows = sum(r.rows for r in results)
    log.info("File ingestion finished", datasets=len(results), failed=failed, rows=rows)
    record_run(settings.logs_dir, log, "FAILED" if failed else "OK", source_dir=str(args.source_dir), output_dir=str(args.output_dir),
               rows=rows,
               datasets={r.dataset: {"rows": r.rows, "status": r.status, "path": str(r.path) if r.path else None} for r in results})
    log.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
