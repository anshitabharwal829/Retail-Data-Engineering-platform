"""Reading Silver and writing Gold: shared by the join (B6) and aggregation (B7) jobs.

    processed/<dataset>/batch_id=B/<dataset>.csv|.jsonl  ──read_processed()──►  typed DataFrame
    analytics/<name>/batch_id=B/part-….snappy.parquet    ◄──write_gold()────   DataFrame

write_gold() follows the same lake rules as the cleaning jobs: it writes to a staging folder,
counts the rows back from the Parquet files, fails (GoldError) if they are not what the job
expected, and only then renames the folder into place, replacing an earlier run on the same input
(rule 4). Every Gold partition is named after the batch it was built from and has a _manifest.json
with the run_id (rule 3).
"""

import json
import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    BooleanType,
    DataType,
    DecimalType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

from pipeline.catalog import Catalog, load_catalog
from pipeline.common.landing import iso, write_json_atomic

TIMESTAMP_FORMAT = "yyyy-MM-dd'T'HH:mm:ss.SSSSSS'Z'"
SHOP_TIME_ZONE = "Asia/Kolkata"  # business dates (a sale's day, month) are Indian dates, not UTC ones
CATALOG_TYPES: dict[str, DataType] = {"integer": LongType(), "decimal": DecimalType(12, 2), "boolean": BooleanType(),
                                      "timestamp": TimestampType(), "string": StringType(), "object": StringType()}
EXTRA_TYPES: dict[str, DataType] = {"amount_recalculated": BooleanType(), "encoding_repaired": BooleanType(), "run_id": StringType()}


class GoldError(RuntimeError):
    """A Gold job's check failed: its output is not published."""


@dataclass
class Input:
    name: str
    df: DataFrame
    batch_id: str
    rows: int
    path: Path


@dataclass
class GoldResult:
    name: str
    rows: int
    partition: str
    path: Path
    input_rows: dict[str, int]
    checks: list[str] = field(default_factory=list)


def ist_date(column: Column) -> Column:
    """The Indian calendar date of a UTC timestamp."""
    return F.to_date(F.from_utc_timestamp(column, SHOP_TIME_ZONE))


def latest_partition(dataset_dir: Path) -> Path | None:
    partitions = sorted(p for p in dataset_dir.glob("batch_id=*") if p.is_dir())
    return partitions[-1] if partitions else None


def gold_folder(analytics_dir: Path, name: str, catalog: Catalog | None = None) -> Path:
    """Where a Gold dataset lives under analytics_dir, from its catalog location."""
    catalog = catalog or load_catalog()
    location = catalog.analytics[name].location
    return analytics_dir / Path(location).relative_to(catalog.layers["analytics"])


def read_processed(spark: SparkSession, processed_dir: Path, dataset: str, catalog: Catalog | None = None) -> Input:
    """The newest processed partition of a dataset, read with the catalog's types."""
    catalog = catalog or load_catalog()
    entry = catalog.dataset(dataset)
    partition = latest_partition(processed_dir / dataset)
    if partition is None:
        raise GoldError(f"no processed {dataset} in {processed_dir} (run the cleaning jobs first)")
    manifest = json.loads((partition / "_manifest.json").read_text(encoding="utf-8"))
    types = {c.name: CATALOG_TYPES[c.type] for c in entry.columns}
    schema = StructType([StructField(name, types.get(name) or EXTRA_TYPES.get(name, StringType())) for name in manifest["columns"]])
    path = partition / manifest["file"]
    reader = spark.read.schema(schema).option("timestampFormat", TIMESTAMP_FORMAT).option("mode", "FAILFAST")
    if manifest["format"] == "csv":
        df = reader.option("header", True).option("multiLine", True).option("escape", '"').csv(str(path))
    else:
        df = reader.json(str(path))
    return Input(dataset, df, partition.name.removeprefix("batch_id="), int(manifest["rows"]), path)


def read_gold(spark: SparkSession, analytics_dir: Path, name: str, catalog: Catalog | None = None) -> Input:
    folder = gold_folder(analytics_dir, name, catalog)
    partition = latest_partition(folder)
    if partition is None:
        raise GoldError(f"no {name} in {folder} (run the earlier stage first)")
    manifest = json.loads((partition / "_manifest.json").read_text(encoding="utf-8"))
    return Input(name, spark.read.parquet(str(partition)), partition.name.removeprefix("batch_id="), int(manifest["rows"]), partition)


def publish(staging: Path, final: Path) -> None:
    old = final.with_name(f"_replaced-{staging.name}")
    if final.exists():
        final.rename(old)
    staging.rename(final)
    if old.exists():
        shutil.rmtree(old)


def write_gold(df: DataFrame, analytics_dir: Path, name: str, batch_id: str, run_id: str, job_name: str,
               inputs: dict[str, Input], expected_rows: int | None = None, checks: list[str] | None = None,
               catalog: Catalog | None = None, sort: list[str] | None = None) -> GoldResult:
    """Write one Gold dataset as Snappy Parquet; publish it only if its row count is as expected."""
    started = datetime.now(UTC)
    folder = gold_folder(analytics_dir, name, catalog)
    folder.mkdir(parents=True, exist_ok=True)
    staging = folder / f"_staging-{run_id}"
    partition = f"batch_id={batch_id}"
    try:
        out = df.orderBy(*sort) if sort else df
        out.coalesce(1).write.mode("overwrite").option("compression", "snappy").parquet(str(staging))
        for crc in staging.glob(".*.crc"):
            crc.unlink()
        written = df.sparkSession.read.parquet(str(staging)).count()
        if expected_rows is not None and written != expected_rows:
            raise GoldError(f"{name}: wrote {written:,} rows, expected {expected_rows:,}")
        write_json_atomic(staging / "_manifest.json", {
            "job_name": job_name, "run_id": run_id, "dataset": name, "layer": "analytics", "partition": partition,
            "format": "parquet", "compression": "snappy", "rows": written, "columns": df.columns,
            "inputs": {k: {"batch_id": v.batch_id, "rows": v.rows, "path": str(v.path)} for k, v in inputs.items()},
            "checks": checks or [], "started_at": iso(started), "finished_at": iso(datetime.now(UTC)),
        })
        publish(staging, folder / partition)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return GoldResult(name, written, partition, folder / partition, {k: v.rows for k, v in inputs.items()}, list(checks or []))


def scalar(df: DataFrame, expression: Column) -> Any:
    """One aggregate value, e.g. scalar(df, F.sum("line_total"))."""
    return df.select(expression.alias("value")).first()["value"]  # type: ignore[index]
