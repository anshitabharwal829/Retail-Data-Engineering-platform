"""Land the exported files, unchanged, in the landing zone (phase B2).

    docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion
    docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion --source-dir /data/dirty
    docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion --dataset customers --show-types

Defaults: --source-dir $DATA_DIR/exports, --output-dir $DATA_DIR/landing.

For each dataset it reads the file once to check it (header or fields against the expected
schema, types, broken lines, encoding), then copies the bytes as they are to
landing/<dataset>/ingest_date=…/batch_id=…/<file>, with a _manifest.json. Findings are reported,
never fixed: cleaning is phase B5's job. A file is only refused (ERROR) if it cannot be read.
"""

import argparse
import csv
import json
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pipeline.common.config import load_settings
from pipeline.common.landing import batch_dir, iso, sha256, utc_now, write_manifest
from pipeline.common.logging_utils import JobLogger
from pipeline.common.report import duration, summary_table
from pipeline.common.schemas import CORE, DATASETS, ColumnProfile, Dataset

JOB = "file_ingestion"
# Bytes that are not UTF-8 come back as lone surrogates with errors="surrogateescape"
_NOT_UTF8 = re.compile("[\udc80-\udcff]")
# UTF-8 read as Windows-1252: "é" becomes "Ã©", "’" becomes "â€™"
_MOJIBAKE = re.compile("Ã[\u00a0-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc"
                       "\u2013\u2014\u2018-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122]|â€")


@dataclass
class Profile:
    rows: int = 0
    columns: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    column_profiles: dict[str, ColumnProfile] = field(default_factory=dict)
    not_utf8_rows: int = 0
    mojibake_rows: int = 0

    def text_checks(self, text: str) -> None:
        if _NOT_UTF8.search(text):
            self.not_utf8_rows += 1
        elif _MOJIBAKE.search(text):
            self.mojibake_rows += 1

    def add_values(self, spec: Dataset, values: dict[str, Any]) -> None:
        for column, value in values.items():
            profile = self.column_profiles.get(column)
            if profile is None:
                profile = self.column_profiles[column] = ColumnProfile(spec.columns.get(column))
            profile.add(value)

    def finish(self, spec: Dataset) -> None:
        if self.not_utf8_rows:
            self.warnings.append(f"{self.not_utf8_rows:,} rows hold bytes that are not UTF-8 (landed as they are)")
        if self.mojibake_rows:
            self.warnings.append(f"{self.mojibake_rows:,} rows look like mojibake (UTF-8 read as Windows-1252)")
        for column, profile in self.column_profiles.items():
            if profile.expected and profile.mismatches:
                self.warnings.append(f"{column}: {profile.mismatches:,} values are not {profile.expected} "
                                     f"(the data looks like {profile.inferred})")

    def types(self) -> dict[str, dict[str, Any]]:
        return {column: {"expected": p.expected, "inferred": p.inferred, "values": p.values, "nulls": p.nulls,
                         "type_mismatches": p.mismatches} for column, p in self.column_profiles.items()}


def compare_columns(spec: Dataset, found: list[str], profile: Profile, noun: str) -> None:
    missing = [c for c in spec.columns if c not in found]
    extra = [c for c in found if c not in spec.columns]
    if missing:
        profile.warnings.append(f"missing {noun}: {', '.join(missing)}")
    if extra:
        profile.warnings.append(f"unexpected {noun}: {', '.join(extra)}")


def profile_csv(path: Path, spec: Dataset) -> Profile:
    profile = Profile()
    with path.open(encoding="utf-8", errors="surrogateescape", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header is None:
            profile.warnings.append("empty file: no header row")
            return profile
        profile.columns = header
        compare_columns(spec, header, profile, "columns")
        wrong_width = 0
        for row in reader:
            profile.rows += 1
            if len(row) != len(header):
                wrong_width += 1
            profile.text_checks(",".join(row))
            profile.add_values(spec, dict(zip(header, row, strict=False)))
    if wrong_width:
        profile.warnings.append(f"{wrong_width:,} rows have a different number of fields from the header")
    if profile.rows == 0:
        profile.warnings.append("no data rows (header only)")
    profile.finish(spec)
    return profile


def _record_fields(spec: Dataset, records_missing: dict[str, int], fields: set[str], record: dict[str, Any]) -> None:
    fields.update(record)
    for column in spec.columns:
        if column not in record:
            records_missing[column] = records_missing.get(column, 0) + 1


def _field_findings(spec: Dataset, profile: Profile, records_missing: dict[str, int], fields: set[str]) -> None:
    extra = sorted(f for f in fields if f not in spec.columns)
    profile.columns = [c for c in spec.columns if c in fields] + extra
    if extra:
        profile.warnings.append(f"unexpected fields: {', '.join(extra)}")
    for column, count in records_missing.items():
        profile.warnings.append(f"{count:,} records have no {column} field")


def profile_json(path: Path, spec: Dataset) -> Profile:
    profile = Profile()
    text = path.read_text(encoding="utf-8", errors="surrogateescape")
    if not text.strip():
        profile.warnings.append("empty file")
        return profile
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        profile.errors.append(f"not valid JSON: {error}")
        return profile
    if not isinstance(data, list):
        profile.errors.append(f"expected a JSON array of objects, found {type(data).__name__}")
        return profile
    records_missing: dict[str, int] = {}
    fields: set[str] = set()
    not_objects = 0
    for record in data:
        if not isinstance(record, dict):
            not_objects += 1
            continue
        profile.rows += 1
        _record_fields(spec, records_missing, fields, record)
        profile.text_checks(json.dumps(record, ensure_ascii=False))
        profile.add_values(spec, record)
    if not_objects:
        profile.warnings.append(f"{not_objects:,} array items are not objects")
    if profile.rows == 0:
        profile.warnings.append("no records (empty array)")
    _field_findings(spec, profile, records_missing, fields)
    profile.finish(spec)
    return profile


def profile_jsonl(path: Path, spec: Dataset) -> Profile:
    profile = Profile()
    records_missing: dict[str, int] = {}
    fields: set[str] = set()
    bad_lines: list[int] = []
    last = ""
    with path.open(encoding="utf-8", errors="surrogateescape") as handle:
        for number, line in enumerate(handle, start=1):
            last = line
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                bad_lines.append(number)
                continue
            if not isinstance(record, dict):
                bad_lines.append(number)
                continue
            profile.rows += 1
            _record_fields(spec, records_missing, fields, record)
            profile.text_checks(line)
            profile.add_values(spec, record)
    if bad_lines:
        shown = ", ".join(map(str, bad_lines[:5])) + (" …" if len(bad_lines) > 5 else "")
        profile.warnings.append(f"{len(bad_lines):,} lines are not a JSON object (truncated or broken), lines {shown}")
    if last and not last.endswith("\n"):
        profile.warnings.append("the last line has no newline: the file may have been cut off")
    if profile.rows == 0 and not bad_lines:
        profile.warnings.append("empty file")
    _field_findings(spec, profile, records_missing, fields)
    profile.finish(spec)
    return profile


PROFILERS = {"csv": profile_csv, "json": profile_json, "jsonl": profile_jsonl}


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


def ingest_dataset(spec: Dataset, source_dir: Path, output_dir: Path, log: JobLogger, run_started: datetime | None = None) -> Result:
    started_at = utc_now()
    started = time.monotonic()
    source = source_dir / spec.filename
    if not source.is_file():
        log.error(f"Source file not found: {source}", dataset=spec.name, path=str(source))
        return Result(spec.name, "ERROR", findings=[f"source file not found: {source}"])

    try:
        profile = PROFILERS[spec.format](source, spec)
    except OSError as error:
        log.error(f"Cannot read {source}: {error}", dataset=spec.name)
        return Result(spec.name, "ERROR", findings=[f"cannot read: {error}"])

    # Land the bytes exactly as they are; rename last, so a half-copied file is never seen
    target_dir = batch_dir(output_dir, spec.name, run_started or started_at, log.run_id)  # one batch_id per run
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / spec.filename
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
        "job_name": JOB, "run_id": log.run_id, "dataset": spec.name, "mode": "file",
        "source": str(source), "file": spec.filename, "format": spec.format,
        "rows": profile.rows, "columns": profile.columns, "bytes": target.stat().st_size, "sha256": checksum,
        "status": status, "errors": profile.errors, "warnings": profile.warnings, "types": profile.types(),
        "started_at": iso(started_at), "finished_at": iso(utc_now()),
    })
    for problem in profile.errors:
        log.error(problem, dataset=spec.name)
    for warning in profile.warnings:
        log.warning(warning, dataset=spec.name)
    log.info(f"Landed {profile.rows:,} rows", dataset=spec.name, rows=profile.rows, columns=len(profile.columns),
             duration_seconds=round(seconds, 2), path=str(target), sha256=checksum, status=status)
    return Result(spec.name, status, profile.rows, len(profile.columns), target, seconds,
                  profile.errors + profile.warnings, profile.types())


def ingest(source_dir: Path, output_dir: Path, names: list[str], log: JobLogger) -> list[Result]:
    log.info("File ingestion started", source_dir=str(source_dir), output_dir=str(output_dir), datasets=names)
    run_started = utc_now()
    return [ingest_dataset(DATASETS[name], source_dir, output_dir, log, run_started) for name in names]


def chosen_datasets(choice: str, source_dir: Path) -> list[str]:
    if choice != "all":
        return [choice]
    extras = [name for name, spec in DATASETS.items() if spec.optional and (source_dir / spec.filename).is_file()]
    return CORE + extras


def render(results: list[Result], output_dir: Path, show_types: bool) -> str:
    def where(result: Result) -> str:
        if result.path is None:
            return "-"
        try:
            return str(result.path.relative_to(output_dir))
        except ValueError:
            return str(result.path)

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
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source-dir", type=Path, default=settings.source_dir)
    parser.add_argument("--output-dir", type=Path, default=settings.landing_dir)
    parser.add_argument("--dataset", choices=[*DATASETS, "all"], default="all")
    parser.add_argument("--show-types", action="store_true", help="print expected vs inferred type for every column")
    args = parser.parse_args(argv)

    log = JobLogger(JOB)
    results = ingest(args.source_dir, args.output_dir, chosen_datasets(args.dataset, args.source_dir), log)
    print(render(results, args.output_dir, args.show_types))
    failed = [r.dataset for r in results if r.status == "ERROR"]
    log.info("File ingestion finished", datasets=len(results), failed=failed,
             rows=sum(r.rows for r in results))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
