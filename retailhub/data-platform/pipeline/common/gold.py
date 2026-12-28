"""Reading Silver and writing Gold: shared by the join (B6) and aggregation (B7) jobs.

    processed/<dataset>/<current build>/…parquet   ──read_processed()──►  DataFrame
    analytics/<name>/<current build>/…parquet      ◄──write_gold()────   DataFrame

Storage (Snappy Parquet, which datasets are partitioned by month, staging and publishing) is in
pipeline/common/storage.py. write_gold() adds the checks: it counts the rows back from the
Parquet files, fails (GoldError) if they are not what the job expected, and only then publishes,
replacing an earlier build (rule 4). Every build has a _manifest.json with the run_id (rule 3).
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

from pipeline.catalog import Catalog, load_catalog
from pipeline.common import storage
from pipeline.common.landing import iso
from pipeline.common.storage import SHOP_TIME_ZONE, ist_date

__all__ = ["SHOP_TIME_ZONE", "TIMESTAMP_FORMAT", "GoldError", "GoldResult", "Input", "ist_date", "read_gold", "read_processed",
           "scalar", "write_gold"]

TIMESTAMP_FORMAT = "yyyy-MM-dd'T'HH:mm:ss.SSSSSS'Z'"


class GoldError(RuntimeError):
    """A Gold job's check failed: its output is not published. dataset names the input or output at fault."""

    def __init__(self, message: str, dataset: str | None = None) -> None:
        super().__init__(message)
        self.dataset = dataset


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
    metrics: dict[str, int] = field(default_factory=dict)  # e.g. orphan counts, for the run's audit record


def latest_partition(dataset_dir: Path) -> Path | None:
    """The current build of a dataset (kept under this name for the B6/B7 callers)."""
    return storage.current_build(dataset_dir)


def gold_folder(analytics_dir: Path, name: str, catalog: Catalog | None = None) -> Path:
    """Where a Gold dataset lives under analytics_dir, from its catalog location."""
    catalog = catalog or load_catalog()
    location = catalog.analytics[name].location
    return analytics_dir / Path(location).relative_to(catalog.layers["analytics"])


def read_build(spark: SparkSession, dataset_dir: Path, name: str, missing: str) -> Input:
    build = storage.current_build(dataset_dir)
    if build is None:
        raise GoldError(f"no {name} in {dataset_dir} ({missing})", name)
    manifest = storage.read_manifest(build)
    if manifest.get("format") != "parquet":
        raise GoldError(f"{name} in {build} is {manifest.get('format')}, not Parquet: run the earlier stage again", name)
    try:  # every file's footer, before Spark starts: a damaged or missing file is reported here, by name
        rows = storage.count_parquet(build)
    except Exception as error:  # noqa: BLE001 - DuckDB raises several kinds for a broken file
        raise GoldError(f"cannot read {name} in {build}: {str(error).splitlines()[0]}", name) from error
    if rows != int(manifest["rows"]):
        raise GoldError(f"{name} in {build} has {rows:,} rows, its manifest says {manifest['rows']:,}", name)
    return Input(name, spark.read.parquet(str(build)), manifest["batch_id"], rows, build)


def read_processed(spark: SparkSession, processed_dir: Path, dataset: str, catalog: Catalog | None = None) -> Input:
    """The current processed build of a dataset (Parquet: the types come with the files)."""
    return read_build(spark, processed_dir / dataset, dataset, "run the cleaning jobs first")


def read_gold(spark: SparkSession, analytics_dir: Path, name: str, catalog: Catalog | None = None) -> Input:
    return read_build(spark, gold_folder(analytics_dir, name, catalog), name, "run the earlier stage first")


def write_gold(df: DataFrame, analytics_dir: Path, name: str, batch_id: str, run_id: str, job_name: str,
               inputs: dict[str, Input], expected_rows: int | None = None, checks: list[str] | None = None,
               catalog: Catalog | None = None, sort: list[str] | None = None) -> GoldResult:
    """Write one Gold dataset as Snappy Parquet; publish it only if its row count is as expected."""
    catalog = catalog or load_catalog()
    entry = catalog.analytics[name]
    started = datetime.now(UTC)
    if entry.partition_by:  # no batch_id folder: the batch goes in the rows, the partition columns are added
        df = storage.with_partition_columns(df.withColumn("batch_id", F.lit(batch_id)), entry.partition_by, entry.partition_source)
    staged = None
    try:
        staged = storage.stage(df, gold_folder(analytics_dir, name, catalog), batch_id, run_id, entry.partition_by, sort or [])
        if expected_rows is not None and staged.rows != expected_rows:
            raise GoldError(f"{name}: wrote {staged.rows:,} rows, expected {expected_rows:,}", name)
        path = storage.commit(staged, {
            "job_name": job_name, "run_id": run_id, "dataset": name, "layer": "analytics", "columns": df.columns,
            "inputs": {k: {"batch_id": v.batch_id, "rows": v.rows, "path": str(v.path)} for k, v in inputs.items()},
            "checks": checks or [], "started_at": iso(started), "finished_at": iso(datetime.now(UTC)),
        })
    finally:
        storage.discard(staged)
    partition = "/".join(f"{c}=*" for c in entry.partition_by) or f"batch_id={batch_id}"
    return GoldResult(name, staged.rows, partition, path, {k: v.rows for k, v in inputs.items()}, list(checks or []))


def scalar(df: DataFrame, expression: Column) -> Any:
    """One aggregate value, e.g. scalar(df, F.sum("line_total"))."""
    return df.select(expression.alias("value")).first()["value"]  # type: ignore[index]
