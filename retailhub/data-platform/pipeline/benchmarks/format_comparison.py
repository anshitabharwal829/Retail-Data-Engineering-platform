"""Compare file formats and compression on one dataset, and measure partition pruning (phase B8).

    docker compose run --rm -T pipeline python -m pipeline.benchmarks.format_comparison
    docker compose run --rm -T -v ./docs:/docs pipeline python -m pipeline.benchmarks.format_comparison --update-doc /docs/performance.md

It reads analytics/enriched-orders (every order line, ~20,000 rows), writes it once in each format
to --output-dir (data/benchmarks/ by default, a scratch folder outside the lake), and measures:

    size         bytes on disk (the data files only)
    write        seconds to write it with Spark
    read         seconds for spark.read.<format>(path).count()
    filter       seconds to read and keep one month (order_year = 2026, order_month = 11), counted
    schema       whether the files carry their own schema
    columnar     whether values are stored column by column

Each read is run --runs times on a new DataFrame and the median is kept. CSV and JSON are read with
the schema given (otherwise Spark reads them once more just to guess the types).

Partition pruning is measured with DuckDB on the lake's partitioned enriched-orders: the same
month asked for with a filter on order_timestamp (DuckDB cannot tell which folders hold it, so
it opens every file), and with a filter on the partition columns (it opens one folder). The
DuckDB profiler reports the files and rows it read.

Timings depend on the machine; at this size they are small and noisy. The sizes, file counts and
rows scanned are exact.
"""

import argparse
import json
import os
import platform
import shutil
import statistics
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from pipeline.common.config import load_settings
from pipeline.common.gold import read_gold
from pipeline.common.spark import get_spark
from pipeline.query.duckdb_engine import DuckDBEngine

MONTH = (2026, 11)


@dataclass
class Format:
    name: str
    format: str  # Spark's name for it
    compression: str
    schema_embedded: bool
    columnar: bool


FORMATS = [
    Format("CSV", "csv", "none", False, False),
    Format("JSON (lines)", "json", "none", False, False),
    Format("Parquet + Snappy", "parquet", "snappy", True, True),
    Format("Parquet + Gzip", "parquet", "gzip", True, True),
    Format("Parquet + Zstd", "parquet", "zstd", True, True),
    Format("ORC + Snappy", "orc", "snappy", True, True),
    Format("Avro + Snappy", "avro", "snappy", True, False),
]


@dataclass
class Result:
    name: str
    compression: str
    size_bytes: int
    files: int
    write_seconds: float
    read_seconds: float
    filter_seconds: float
    rows: int
    filter_rows: int
    schema_embedded: bool
    columnar: bool


@dataclass
class Pruning:
    query: str
    where: str
    files_read: int
    files_total: int
    rows_in_files_read: int
    bytes_in_files_read: int
    seconds: float
    rows: int
    revenue: str


def data_files(folder: Path) -> list[Path]:
    return [p for p in folder.rglob("*") if p.is_file() and not p.name.startswith((".", "_"))]


def median_time(action: Callable[[], Any], runs: int) -> tuple[float, Any]:
    times, value = [], None
    for _ in range(runs):
        started = time.perf_counter()
        value = action()
        times.append(time.perf_counter() - started)
    return statistics.median(times), value


def available(spark: SparkSession, fmt: Format, scratch: Path) -> bool:
    """Zstd and Avro need support the Spark build may lack: try a one-row write."""
    try:
        writer = spark.range(1).write.mode("overwrite")
        writer.option("compression", fmt.compression).format(fmt.format).save(str(scratch / f"_probe-{fmt.format}-{fmt.compression}"))
        return True
    except Exception:  # noqa: BLE001 - any failure means "not available here"
        return False
    finally:
        shutil.rmtree(scratch / f"_probe-{fmt.format}-{fmt.compression}", ignore_errors=True)


def measure(spark: SparkSession, df: DataFrame, fmt: Format, folder: Path, runs: int) -> Result:
    shutil.rmtree(folder, ignore_errors=True)
    writer = df.coalesce(1).write.mode("overwrite").format(fmt.format)
    if fmt.compression != "none":
        writer = writer.option("compression", fmt.compression)
    if fmt.format == "csv":
        writer = writer.option("header", True)
    started = time.perf_counter()
    writer.save(str(folder))
    write_seconds = time.perf_counter() - started
    files = data_files(folder)

    def reader() -> DataFrame:
        r = spark.read.format(fmt.format)
        if fmt.format in ("csv", "json"):
            r = r.schema(df.schema)
        if fmt.format == "csv":
            r = r.option("header", True)
        return r.load(str(folder))

    read_seconds, rows = median_time(lambda: reader().count(), runs)
    month = (F.col("order_year") == MONTH[0]) & (F.col("order_month") == MONTH[1])
    filter_seconds, filter_rows = median_time(lambda: reader().where(month).count(), runs)
    return Result(fmt.name, fmt.compression, sum(f.stat().st_size for f in files), len(files), write_seconds, read_seconds,
                  filter_seconds, rows, filter_rows, fmt.schema_embedded, fmt.columnar)


def pruning(lake_dir: Path, single_file: Path, runs: int) -> list[Pruning]:
    """The same month, three ways, with DuckDB's profiler on."""
    engine = DuckDBEngine(lake_dir)
    partitioned = f"read_parquet('{lake_dir}/analytics/enriched-orders/**/*.parquet', hive_partitioning = true)"
    unpartitioned = f"read_parquet('{single_file}')"
    year, month = MONTH
    by_time = f"date_trunc('month', order_timestamp) = TIMESTAMPTZ '{year}-{month:02d}-01 00:00:00+05:30'"  # IST month
    by_partition = f"order_year = {year} AND order_month = {month}"
    cases = [
        ("one file, not partitioned", unpartitioned, by_time),
        ("partitioned, filter on order_timestamp", partitioned, by_time),
        ("partitioned, filter on the partition columns", partitioned, by_partition),
    ]
    all_files = data_files(lake_dir / "analytics/enriched-orders")
    month_files = data_files(lake_dir / f"analytics/enriched-orders/order_year={year}/order_month={month}")
    out = []
    for label, source, where in cases:
        sql = f"SELECT count(*) AS n, sum(line_total) AS revenue FROM {source} WHERE {where}"
        profiles = [engine.profile(sql) for _ in range(runs)]
        profile = profiles[-1]
        rows, revenue = engine.conn.execute(sql).fetchone() or (0, 0)
        files = [single_file] if source == unpartitioned else (month_files if where == by_partition else all_files)
        if len(files) != profile.files_read:  # the profiler and the folders must agree on what was opened
            raise SystemExit(f"{label}: DuckDB read {profile.files_read} files, expected {len(files)}")
        # DuckDB's own rows_scanned counts the rows left after the filter it pushes into the scan, so
        # the data read is measured as the rows and bytes of the files it opened
        in_files = engine.conn.execute("SELECT count(*) FROM read_parquet(?)", [[str(f) for f in files]]).fetchone()
        out.append(Pruning(label, where, profile.files_read, profile.files_total, int(in_files[0]) if in_files else 0,
                           sum(f.stat().st_size for f in files), statistics.median(p.seconds for p in profiles), rows, str(revenue)))
    engine.close()
    return out


def kb(size: int) -> str:
    return f"{size / 1024:,.1f} KB" if size < 1024 * 1024 else f"{size / 1024 / 1024:,.2f} MB"


def markdown(results: list[Result], prune: list[Pruning], meta: dict[str, Any]) -> tuple[str, str]:
    csv_size = next((r.size_bytes for r in results if r.name == "CSV"), 0) or 1
    lines = [
        f"Measured {meta['measured_at']} on {meta['rows']:,} rows of `enriched-orders` ({meta['columns']} columns), "
        f"Spark {meta['spark']} `local[*]` on {meta['cpus']} CPUs, median of {meta['runs']} runs. "
        f"The filter keeps {MONTH[0]}-{MONTH[1]:02d} ({results[0].filter_rows:,} rows).",
        "",
        "| Format | Compression | Size | vs CSV | Write (s) | Read + count (s) | Filter one month (s) | Schema embedded | Columnar |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for r in results:
        yes_no = " | ".join("yes" if flag else "no" for flag in (r.schema_embedded, r.columnar))
        lines.append(f"| {r.name} | {r.compression} | {kb(r.size_bytes)} | {100 * r.size_bytes / csv_size:.0f}% | {r.write_seconds:.2f} | "
                     f"{r.read_seconds:.3f} | {r.filter_seconds:.3f} | {yes_no} |")
    skipped = meta.get("skipped") or []
    if skipped:
        lines += ["", f"Not available in this Spark build, so skipped: {', '.join(skipped)}."]
    formats = "\n".join(lines)
    total = prune[-1].files_total if prune else 0
    lines = [
        f"DuckDB, the same question three ways: order lines and revenue (R14 not applied: all statuses) for {MONTH[0]}-{MONTH[1]:02d}. "
        f"`enriched-orders` is partitioned by `order_year` / `order_month` ({total} files).",
        "",
        "| Data | Filter | Files read | Rows in the files read | Size of the files read | Time (s) | Rows found |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for p in prune:
        lines.append(f"| {p.query} | `{p.where}` | {p.files_read} of {p.files_total} | {p.rows_in_files_read:,} | "
                     f"{kb(p.bytes_in_files_read)} | {p.seconds:.4f} | {p.rows:,} |")
    return formats, "\n".join(lines)


def update_doc(path: Path, sections: dict[str, str]) -> None:
    text = path.read_text(encoding="utf-8")
    for name, body in sections.items():
        start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
        if start not in text or end not in text:
            raise SystemExit(f"{path} has no {start} … {end} markers")
        before, rest = text.split(start, 1)
        _, after = rest.split(end, 1)
        text = f"{before}{start}\n{body}\n{end}{after}"
    path.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-dir", type=Path, default=settings.lake_dir)
    parser.add_argument("--output-dir", type=Path, default=settings.data_dir / "benchmarks")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--update-doc", type=Path, help="write the tables into this file (docs/performance.md)")
    args = parser.parse_args(argv)
    spark = get_spark()
    enriched = read_gold(spark, args.lake_dir / "analytics", "enriched_orders")
    df = enriched.df.cache()
    rows = df.count()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    results, skipped = [], []
    for fmt in FORMATS:
        if not available(spark, fmt, args.output_dir):
            skipped.append(fmt.name)
            continue
        folder = args.output_dir / f"enriched-orders.{fmt.format}-{fmt.compression}"
        result = measure(spark, df, fmt, folder, args.runs)
        if result.rows != rows:
            raise SystemExit(f"{fmt.name}: read back {result.rows:,} rows, wrote {rows:,}")
        results.append(result)
        print(f"{fmt.name:18} {kb(result.size_bytes):>10}  write {result.write_seconds:6.2f}s  read {result.read_seconds:6.3f}s  "
              f"filter {result.filter_seconds:6.3f}s", flush=True)
    single = data_files(args.output_dir / "enriched-orders.parquet-snappy")[0]
    prune = pruning(args.lake_dir, single, args.runs)
    for p in prune:
        print(f"{p.query:46} files {p.files_read}/{p.files_total}  rows in them {p.rows_in_files_read:>7,}  {p.seconds:.4f}s")
    meta = {"measured_at": datetime.now(UTC).strftime("%Y-%m-%d"), "rows": rows, "columns": len(df.columns), "runs": args.runs,
            "spark": spark.version, "cpus": os.cpu_count(), "python": platform.python_version(), "skipped": skipped,
            "batch_id": enriched.batch_id}
    formats, pruned = markdown(results, prune, meta)
    report = {"meta": meta, "formats": [asdict(r) for r in results], "pruning": [asdict(p) for p in prune]}
    (args.output_dir / "format_comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (args.output_dir / "format_comparison.md").write_text(f"{formats}\n\n{pruned}\n", encoding="utf-8")
    print(f"\n{formats}\n\n{pruned}")
    if args.update_doc:
        update_doc(args.update_doc, {"format-comparison": formats, "partition-pruning": pruned})
        print(f"\nUpdated {args.update_doc}")
    df.unpersist()
    return 0


if __name__ == "__main__":
    sys.exit(main())
