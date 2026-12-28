"""Extract the six datasets straight from MySQL into the lake's raw layer (phases B2, B3).

    docker compose run --rm pipeline python -m pipeline.ingestion.mysql_extractor                 # full load
    docker compose run --rm pipeline python -m pipeline.ingestion.mysql_extractor --incremental   # only changes
    docker compose run --rm pipeline python -m pipeline.ingestion.mysql_extractor --dataset orders --incremental

- **Read-only user.** It connects as PIPELINE_DB_USER, which has SELECT and nothing else, and
  every session is also set READ ONLY. A bug here can be slow; it cannot change the shop's data.
- **Same queries as the export.** It runs the SQL and row shaping of backend/scripts/export_data.py,
  so a full load writes byte-for-byte the files `scripts.export_data` writes.
- **Incremental by watermark.** Run by the pipeline (`python -m pipeline.ingestion --source mysql`,
  phase B11), the watermark is the lake's: <lake>/state/watermarks.json, the newest updated_at
  processed, moved only when the whole pipeline run succeeds. Run on its own, data/watermarks.json holds, per dataset, the newest updated_at
  landed so far. An incremental run selects only rows with a later updated_at. A dataset without
  a watermark gets a full load. The watermark moves only after the file and its manifest are
  safely written, so a failed run is simply repeated next time.
- **Retries** transient errors (lost connection, deadlock, timeout) with 1 s, 2 s, 4 s waits;
  the whole dataset starts again, so a retry never lands half a file.
"""

import argparse
import csv
import json
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, text

from pipeline.common.config import Settings, load_settings
from pipeline.common.lake import ensure_lake
from pipeline.common.landing import batch_dir, iso, sha256, utc_now, write_json_atomic, write_manifest
from pipeline.common.logging_utils import JobLogger, record_run
from pipeline.common.report import duration, summary_table
from pipeline.common.retry import call_with_retry
from scripts.export_data import COLUMNS, ORDER_BY  # the backend's export definitions
from scripts.export_data import DATASETS as EXPORTS

JOB = "mysql_extractor"
NAMES = list(EXPORTS)
TS = "%Y-%m-%dT%H:%M:%S.%fZ"

Row = dict[str, Any]
# (dataset, watermark or None) -> raw rows as the database returns them
Fetch = Callable[[str, datetime | None], Iterator[Row]]


def make_engine(settings: Settings) -> Engine:
    engine = create_engine(
        settings.database_url,
        pool_size=2,  # one job runs one query at a time; a spare for retries
        max_overflow=2,
        pool_pre_ping=True,  # test a pooled connection before use: survives a MySQL restart
        pool_recycle=1800,
        connect_args={"connect_timeout": 10, "read_timeout": 900},
    )

    @event.listens_for(engine, "connect")
    def read_only(connection: Any, _: Any) -> None:
        with connection.cursor() as cursor:
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
            cursor.execute("SET time_zone = '+00:00'")  # DATETIMEs are UTC

    return engine


def query_for(name: str, watermark: datetime | None) -> tuple[str, dict[str, Any]]:
    """The export's query, wrapped in an updated_at filter for incremental runs.

    Wrapping (rather than adding WHERE inside) keeps derived columns right: line_no is numbered
    over the whole order before lines are filtered, and updated_at is the computed GREATEST(...).
    """
    sql = EXPORTS[name][1]
    if watermark is None:
        return sql, {}
    return f"SELECT * FROM ({sql}) AS src WHERE src.updated_at > :watermark ORDER BY {ORDER_BY[name]}", {"watermark": watermark}


def database_fetch(engine: Engine) -> Fetch:
    def fetch(name: str, watermark: datetime | None) -> Iterator[Row]:
        sql, params = query_for(name, watermark)
        with engine.connect() as connection:
            # One consistent snapshot per dataset, streamed (not loaded into memory)
            connection.exec_driver_sql("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
            result = connection.execution_options(stream_results=True, max_row_buffer=5000).execute(text(sql), params)
            for row in result.mappings():
                yield dict(row)
            connection.rollback()

    return fetch


# --- writing: the same formats as scripts.export_data ----------------------------------------


def write_rows(name: str, path: Path, rows: Iterator[Row]) -> int:
    filename = EXPORTS[name][0]
    count = 0
    with path.open("w", newline="", encoding="utf-8") as handle:
        if filename.endswith(".csv"):
            writer = csv.DictWriter(handle, fieldnames=COLUMNS[name], lineterminator="\n")
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
                count += 1
        elif filename.endswith(".jsonl"):
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                count += 1
        else:  # a JSON array (products: small)
            items = list(rows)
            json.dump(items, handle, ensure_ascii=False, indent=1)
            handle.write("\n")
            count = len(items)
    return count


# --- watermarks -------------------------------------------------------------------------------


def load_watermarks(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    data: dict[str, dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return data


def parse_watermark(value: str | None) -> datetime | None:
    return None if not value else datetime.strptime(value, TS)


@dataclass
class Result:
    dataset: str
    status: str  # OK, WARN (0 rows on a full load), ERROR
    mode: str  # full or incremental
    rows: int = 0
    path: Path | None = None
    seconds: float = 0.0
    watermark_from: str | None = None
    watermark_to: str | None = None
    message: str = ""


def extract_dataset(name: str, fetch: Fetch, output_dir: Path, watermark_file: Path | None, incremental: bool,
                    log: JobLogger, run_started: datetime, sleep: Callable[[float], None] | None = None,
                    since: dict[str, str | None] | None = None) -> Result:
    """watermark_file: the extractor's own watermarks (moved after each dataset lands). None: the pipeline's
    store (B11) gives `since`, and moves it itself, only once the whole run has succeeded."""
    started_at = utc_now()
    started = time.monotonic()
    if watermark_file is not None:
        previous = load_watermarks(watermark_file).get(name, {}).get("last_updated_at") if incremental else None
    else:
        previous = (since or {}).get(name) if incremental else None
    mode = "incremental" if previous else "full"
    if incremental and not previous:
        log.info("No watermark yet: full load", dataset=name)

    filename = EXPORTS[name][0]
    target_dir = batch_dir(output_dir, name, run_started, log.run_id)
    target = target_dir / filename
    partial = target.with_name(target.name + ".partial")
    shape = EXPORTS[name][2]

    def attempt() -> tuple[int, str | None]:
        newest: list[str | None] = [previous]

        def shaped() -> Iterator[Row]:
            for raw in fetch(name, parse_watermark(previous)):
                row = shape(raw)
                if row["updated_at"] and (newest[0] is None or row["updated_at"] > newest[0]):
                    newest[0] = row["updated_at"]  # ISO strings in one format sort like times
                yield row

        target_dir.mkdir(parents=True, exist_ok=True)
        try:
            count = write_rows(name, partial, shaped())
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        return count, newest[0]

    def on_retry(attempt_no: int, delay: float, error: BaseException) -> None:
        log.warning(f"Transient error, retry {attempt_no} of 3 in {delay:.0f}s: {error.__class__.__name__}: {error}",
                    dataset=name, attempt=attempt_no, delay_seconds=delay)

    try:
        rows, newest = call_with_retry(attempt, on_retry=on_retry, sleep=sleep)
    except Exception as error:
        log.error(f"Extraction failed; watermark unchanged: {error.__class__.__name__}: {error}", dataset=name, exc_info=True)
        _remove_if_empty(target_dir)
        return Result(name, "ERROR", mode, watermark_from=previous, watermark_to=previous, message=str(error),
                      seconds=time.monotonic() - started)

    seconds = time.monotonic() - started
    if mode == "incremental" and rows == 0:
        partial.unlink(missing_ok=True)
        _remove_if_empty(target_dir)
        log.info(f"Extracted 0 new/updated rows for {name} (watermark unchanged: {previous})", dataset=name, rows=0,
                 mode=mode, watermark=previous, duration_seconds=round(seconds, 2))
        return Result(name, "OK", mode, 0, None, seconds, previous, previous, "no changes")

    # The file is complete: put it in place, describe it, and only then move the watermark
    partial.replace(target)
    status = "WARN" if rows == 0 else "OK"
    write_manifest(target_dir, {
        "job_name": JOB, "run_id": log.run_id, "dataset": name, "mode": mode, "source": "mysql",
        "file": filename, "rows": rows, "bytes": target.stat().st_size, "sha256": sha256(target),
        "watermark_from": previous, "watermark_to": newest, "status": status,
        "started_at": iso(started_at), "finished_at": iso(utc_now()),
    })
    if watermark_file is not None:
        marks = load_watermarks(watermark_file)  # re-read: other datasets may have moved meanwhile
        marks[name] = {"last_updated_at": newest, "last_run": iso(utc_now()), "last_rows": rows, "last_mode": mode,
                       "last_batch": str(target_dir)}
        write_json_atomic(watermark_file, marks)

    if mode == "incremental":
        message = f"Extracted {rows:,} new/updated rows for {name} (watermark: {previous} → {newest})"
    else:
        message = f"Extracted {rows:,} rows for {name} (full load; watermark set to {newest})"
    if rows == 0:
        log.warning(f"0 rows extracted for {name}", dataset=name)
    log.info(message, dataset=name, rows=rows, mode=mode, watermark_from=previous, watermark_to=newest,
             path=str(target), duration_seconds=round(seconds, 2))
    return Result(name, status, mode, rows, target, seconds, previous, newest)


def _remove_if_empty(directory: Path) -> None:
    for folder in (directory, directory.parent):
        try:
            folder.rmdir()  # only succeeds when empty
        except OSError:
            break


def extract(fetch: Fetch, names: list[str], output_dir: Path, watermark_file: Path | None, incremental: bool, log: JobLogger,
            sleep: Callable[[float], None] | None = None, since: dict[str, str | None] | None = None) -> list[Result]:
    log.info("MySQL extraction started", mode="incremental" if incremental else "full", datasets=names, output_dir=str(output_dir))
    run_started = utc_now()
    return [extract_dataset(n, fetch, output_dir, watermark_file, incremental, log, run_started, sleep, since) for n in names]


def render(results: list[Result], output_dir: Path) -> str:
    def where(result: Result) -> str:
        if result.path is None:
            return result.message or "-"
        return str(result.path.relative_to(output_dir)) if result.path.is_relative_to(output_dir) else str(result.path)

    rows = [[r.dataset, r.mode, f"{r.rows:,}", r.status, r.watermark_to or "-", where(r), duration(r.seconds)] for r in results]
    return summary_table("MySQL Extraction Summary", ["Dataset", "Mode", "Rows", "Status", "Watermark", "Output path", "Duration"],
                         rows, right=(2, 6))


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output-dir", type=Path, default=settings.raw_dir)
    parser.add_argument("--watermark-file", type=Path, default=settings.watermark_file)
    parser.add_argument("--dataset", choices=[*NAMES, "all"], default="all")
    parser.add_argument("--incremental", action="store_true", help="only rows changed since the last run")
    args = parser.parse_args(argv)

    if args.output_dir == settings.raw_dir:
        ensure_lake(settings.data_dir)
    log = JobLogger(JOB, log_dir=settings.logs_dir)
    engine = make_engine(settings)
    try:
        names = NAMES if args.dataset == "all" else [args.dataset]
        results = extract(database_fetch(engine), names, args.output_dir, args.watermark_file, args.incremental, log)
    finally:
        engine.dispose()
    print(render(results, args.output_dir))
    failed = [r.dataset for r in results if r.status == "ERROR"]
    rows = sum(r.rows for r in results)
    log.info("MySQL extraction finished", failed=failed, rows=rows)
    record_run(settings.logs_dir, log, "FAILED" if failed else "OK", mode="incremental" if args.incremental else "full",
               output_dir=str(args.output_dir), rows=rows,
               datasets={r.dataset: {"rows": r.rows, "status": r.status, "mode": r.mode, "watermark_from": r.watermark_from,
                                     "watermark_to": r.watermark_to, "path": str(r.path) if r.path else None} for r in results})
    log.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
