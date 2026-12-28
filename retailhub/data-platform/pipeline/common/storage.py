"""How processed/ and analytics/ datasets are stored: Snappy Parquet, partitioned by date where it pays (phase B8).

Two layouts, chosen per dataset by `partition_by` in the catalog:

    not partitioned (small tables)          <dataset>/batch_id=<B>/part-00000-….snappy.parquet
                                            <dataset>/batch_id=<B>/_manifest.json

    partitioned by date (large tables)      <dataset>/order_year=2026/order_month=11/part-….snappy.parquet
                                            <dataset>/_manifest.json        (batch_id in it, and in every row)

A partitioned dataset has no batch_id level: date folders inside batch folders would multiply the
number of small files, and a query that filters on the date would still open every batch. Either
way a dataset folder holds one build, the current one: publishing a new build removes the previous
one. raw/ keeps every batch, so any earlier build can be made again from it.

Every write goes to a staging folder next to the dataset (`_staging-<dataset>-<run>`), is counted
back from the Parquet files with DuckDB (not with Spark, which wrote them), and is only then
renamed into place (stage → commit). A failed check leaves the published build untouched.
"""

import json
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from pipeline.common.landing import write_json_atomic

SHOP_TIME_ZONE = "Asia/Kolkata"  # business dates (a sale's day, month) are Indian dates, not UTC ones
MANIFEST = "_manifest.json"


def ist_date(column: Column) -> Column:
    """The Indian calendar date of a UTC timestamp."""
    return F.to_date(F.from_utc_timestamp(column, SHOP_TIME_ZONE))


def with_partition_columns(df: DataFrame, partition_by: Iterable[str], source: str | None) -> DataFrame:
    """Add <prefix>year / <prefix>month columns from a timestamp (its IST date) or a date column.

    `order_year`, `order_month` from order_timestamp; `year`, `month` from sale_date. A partition
    column the data already has (monthly-sales' sale_year) is left as it is.
    """
    for name in partition_by:
        if name in df.columns:
            continue
        if source is None:
            raise ValueError(f"partition column {name} is not in the data and the catalog names no partition_source")
        kind = dict(df.dtypes)[source]
        day = ist_date(F.col(source)) if kind == "timestamp" else F.col(source)
        if name.endswith("year"):
            df = df.withColumn(name, F.year(day))
        elif name.endswith("month"):
            df = df.withColumn(name, F.month(day))
        else:
            raise ValueError(f"cannot derive partition column {name}: only …year and …month are derived")
    return df


def current_build(dataset_dir: Path) -> Path | None:
    """The folder holding a dataset's current build: the dataset folder itself if it is partitioned, else its batch_id=… folder."""
    if (dataset_dir / MANIFEST).is_file():
        return dataset_dir
    builds = sorted(p for p in dataset_dir.glob("batch_id=*") if p.is_dir())
    return builds[-1] if builds else None


def parquet_files(folder: Path) -> list[Path]:
    return sorted(folder.rglob("*.parquet"))


def count_parquet(folder: Path) -> int:
    """Rows in every Parquet file under folder, from the files' own metadata."""
    files = parquet_files(folder)
    if not files:
        return 0
    with duckdb.connect() as conn:
        row = conn.execute("SELECT count(*) FROM read_parquet(?)", [[str(f) for f in files]]).fetchone()
    return int(row[0]) if row else 0


@dataclass
class Staged:
    dataset_dir: Path
    staging: Path
    batch_id: str
    partition_by: tuple[str, ...]
    rows: int

    @property
    def final(self) -> Path:
        return self.dataset_dir if self.partition_by else self.dataset_dir / f"batch_id={self.batch_id}"


def stage(df: DataFrame, dataset_dir: Path, batch_id: str, run_id: str, partition_by: Iterable[str] = (),
          sort: Iterable[str] = ()) -> Staged:
    """Write df as Snappy Parquet into a staging folder and count it back. Nothing is published yet."""
    partition_by, sort = tuple(partition_by), list(sort)
    dataset_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = dataset_dir.parent / f"_staging-{dataset_dir.name}-{run_id}"
    if staging.exists():
        shutil.rmtree(staging)
    if partition_by:
        # One file per partition, rows in a stable order inside it
        out = df.repartition(*partition_by).sortWithinPartitions(*sort) if sort else df.repartition(*partition_by)
        out.write.mode("overwrite").option("compression", "snappy").partitionBy(*partition_by).parquet(str(staging))
    else:
        out = df.orderBy(*sort) if sort else df
        out.coalesce(1).write.mode("overwrite").option("compression", "snappy").parquet(str(staging))
    staging.mkdir(parents=True, exist_ok=True)  # Spark writes nothing at all for an empty partitioned result
    for crc in staging.rglob(".*.crc"):
        crc.unlink()
    return Staged(dataset_dir, staging, batch_id, partition_by, count_parquet(staging))


def commit(staged: Staged, manifest: dict[str, Any]) -> Path:
    """Write the manifest and swap the staged build into place; the previous build of the dataset goes."""
    write_json_atomic(staged.staging / MANIFEST, {
        **manifest, "batch_id": staged.batch_id, "format": "parquet", "compression": "snappy",
        "partition_by": list(staged.partition_by), "rows": staged.rows,
        "files": len(parquet_files(staged.staging)),
    })
    final = staged.final
    final.parent.mkdir(parents=True, exist_ok=True)
    old = final.parent / f"_replaced-{final.name}-{staged.staging.name}"
    if final.exists():
        final.rename(old)
    staged.staging.rename(final)
    if old.exists():
        shutil.rmtree(old)
    if not staged.partition_by:  # earlier builds of a batch-folder dataset; a layout from before B8 (files at the top)
        for other in staged.dataset_dir.iterdir():
            if other != final and not other.name.startswith("_staging-"):
                shutil.rmtree(other) if other.is_dir() else other.unlink()
    return final


def discard(staged: Staged | None) -> None:
    if staged is not None and staged.staging.exists():
        shutil.rmtree(staged.staging)


def read_manifest(build: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((build / MANIFEST).read_text(encoding="utf-8"))
    return data


def as_text(value: Any) -> Any:
    """A Parquet value written the way the processed CSV files had it (B5): for comparisons with source text."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    if isinstance(value, (date, Decimal, int, float)):
        return str(value)
    return value


def read_rows(build: Path, text: bool = True) -> list[dict[str, Any]]:
    """Every row of a build (a partitioned one with its partition columns), read with DuckDB; values as text unless text=False."""
    files = parquet_files(build)
    if not files:
        return []
    hive = (build / MANIFEST).is_file() and bool(read_manifest(build).get("partition_by"))
    with duckdb.connect() as conn:
        conn.execute("SET TimeZone = 'UTC'")
        result = conn.execute(f"SELECT * FROM read_parquet(?, hive_partitioning = {str(hive).lower()})", [[str(f) for f in files]])
        columns = [d[0] for d in result.description]
        rows = result.fetchall()
    convert = as_text if text else (lambda v: v)
    out = []
    for row in rows:
        values = (v.replace(tzinfo=None) if isinstance(v, datetime) and v.tzinfo else v for v in row)
        out.append({c: convert(v) for c, v in zip(columns, values, strict=True)})
    return out
