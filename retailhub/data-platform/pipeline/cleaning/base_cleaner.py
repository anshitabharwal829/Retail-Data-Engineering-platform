"""The steps every cleaning job shares: read raw, apply rules, deduplicate, write, reconcile (phase B5).

A job (clean_customers.py, ...) only says what is special about its dataset: its rules, in order,
and any columns it fixes. BaseCleaner.run() does the rest the same way for all six, so no job can
skip reconciliation or write its output differently.

    raw/<dataset>/…/batch_id=B/<file>          the newest full batch, plus any incremental batches after it
      │ read: every column as text, plus source_file and source_row
      │ rules, in order: the first rule a row breaks rejects it
      ├──────────────────────────────► rejected/<dataset>/batch_id=B/   raw values + rule_id, reject_code,
      │ cast to the catalog's types                                      reject_reason, source_file,
      │ R08: one row per business key, latest updated_at                 source_row, run_id, rejected_at
      ▼
    processed/<dataset>/batch_id=B/part-….snappy.parquet       typed, cleaned, + run_id (Parquet from B8)
    processed/events/event_year=…/event_month=…/part-….parquet  the one large dataset, partitioned by month

Incremental runs (phase B11) read only the raw batches landed after the dataset's watermark, and
of them only the rows with updated_at after it; they are cleaned with the same rules, then merged
into the current processed build: existing + new, one row per business key, the latest updated_at
winning (on a tie the row already there stays). Reading the same records twice changes nothing.

Both outputs are written to a staging folder first, counted back from the files, reconciled
(input = valid + rejected + duplicates), and only then moved into place. A rerun on the same
input batch replaces that build (lake rule 4). processed/ keeps the current build of each dataset
(pipeline/common/storage.py); rejected/ keeps a partition per input batch, as CSV or JSON lines
that hold the raw values exactly as they came.
"""

import csv
import json
import shutil
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

from pyspark import StorageLevel
from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import BooleanType, DecimalType, LongType, StringType, StructField, StructType, TimestampType

from pipeline.catalog import Catalog, DatasetEntry, load_catalog
from pipeline.common import cleaning_rules as rules
from pipeline.common import storage
from pipeline.common.lake import latest_batch
from pipeline.common.landing import iso, write_json_atomic
from pipeline.common.logging_utils import JobLogger
from pipeline.common.reconciliation import Reconciliation, ReconciliationError
from pipeline.incremental.watermark import Watermark, batch_key, format_ts, relative_batch

TIMESTAMP_FORMAT = "yyyy-MM-dd'T'HH:mm:ss.SSSSSS'Z'"  # what the exports use; the session time zone is UTC
PATTERNS = {
    "integer": r"^-?\d+$",
    "decimal": r"^-?\d+(\.\d+)?$",
    "boolean": r"(?i)^(0|1|true|false)$",
    "timestamp": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$",
}
SPARK_TYPES = {"integer": LongType(), "decimal": DecimalType(12, 2), "boolean": BooleanType(), "timestamp": TimestampType()}
TYPE_NAMES = {"integer": "an integer", "decimal": "a decimal", "boolean": "a boolean", "timestamp": "an ISO 8601 timestamp"}
CORRUPT = "_corrupt"
REJECT_COLUMNS = ["rule_id", "reject_code", "reject_reason", "source_file", "source_row", "run_id", "rejected_at"]
INTERNAL = ["_source_file", "_source_row", "_rank", "_reject"]


@dataclass(frozen=True)
class Rule:
    """A row breaks the rule when `fails` is true; `reason` says how, for a person to read."""

    rule_id: str  # R01 … R12, ENC01, SCH01 … SCH03 (docs/data-dictionary.md)
    code: str  # NULL_KEY, MISSING_AMOUNT, …
    fails: Column
    reason: Column


@dataclass(frozen=True)
class InputFile:
    path: Path
    entry: DatasetEntry  # the catalog entry it is read with
    batch_id: str
    rank: int  # tie-break in R08: of two rows with the same key and updated_at, the higher rank wins


@dataclass
class CleanResult:
    dataset: str
    run_id: str
    status: str = "OK"  # OK, SKIPPED (nothing landed) or FAILED
    reconciliation: Reconciliation | None = None
    partition: str | None = None
    output_file: Path | None = None
    reject_file: Path | None = None
    inputs: list[dict[str, Any]] = field(default_factory=list)
    rule_counts: dict[str, int] = field(default_factory=dict)
    recalculated: int = 0
    notes: list[str] = field(default_factory=list)
    seconds: float = 0.0
    error: str | None = None
    mode: str = "full"  # full, incremental, or unchanged (an incremental run that found nothing new)
    incremental: dict[str, int] = field(default_factory=dict)  # incremental_input, merged_output, new_valid, updated, unchanged
    watermark: str | None = None  # newest updated_at in the processed output
    last_batch: str | None = None  # newest raw batch read ("ingest_date=…/batch_id=…")
    rows_read: int = 0  # rows this run read from raw (after the watermark filter)


def batch_id_of(folder: Path) -> str:
    return folder.name.removeprefix("batch_id=")


def selected_batches(dataset_dir: Path) -> list[Path]:
    """The newest full batch and every incremental batch after it, oldest first.

    A full load (or a file ingestion) is a complete copy; an incremental batch holds only the rows
    that changed since. Together they are the current state, once R08 keeps the newest version of
    each row.
    """
    batches = sorted(dataset_dir.glob("ingest_date=*/batch_id=*"), key=lambda p: (p.parent.name, p.name))
    chosen: list[Path] = []
    for batch in reversed(batches):
        chosen.append(batch)
        manifest = batch / "_manifest.json"
        mode = json.loads(manifest.read_text(encoding="utf-8")).get("mode") if manifest.is_file() else "full"
        if mode != "incremental":
            break
    return list(reversed(chosen))


class BaseCleaner:
    dataset: ClassVar[str]
    key_columns: ClassVar[tuple[str, ...]] = ()  # R01: must not be null
    timestamp_columns: ClassVar[tuple[str, ...]] = ("updated_at",)  # R07
    encoding_columns: ClassVar[tuple[str, ...]] = ()  # ENC01: repaired and flagged; rejected only if the repair fails
    byte_safe: ClassVar[bool] = False  # read CSV byte for byte (Latin-1), so bytes that are not UTF-8 can be recovered
    city_columns: ClassVar[tuple[str, ...]] = ()  # R10, fixed in place
    references: ClassVar[dict[str, tuple[str, str]]] = {}  # R02: column -> (dataset, column) it must exist in
    recoverable: ClassVar[tuple[str, ...]] = ()  # NOT NULL columns a rule may fill in (R09), so SCH02 skips them
    extra_inputs: ClassVar[dict[str, dict[str, str]]] = {}  # other raw datasets read into this one -> column defaults

    def __init__(self, catalog: Catalog | None = None, now: datetime | None = None, log: JobLogger | None = None) -> None:
        self.catalog = catalog or load_catalog()
        self.entry = self.catalog.dataset(self.dataset)
        self.now = now or datetime.now(UTC)
        self.log = log
        self.defaults: dict[str, dict[str, str]] = {}  # per catalog entry: value for a column its file lacks
        self.notes: list[str] = []

    # --- reading -----------------------------------------------------------------------------

    @property
    def columns(self) -> list[str]:
        return self.entry.column_names

    @property
    def output_format(self) -> str:
        return "csv" if self.entry.format == "csv" else "jsonl"

    @property
    def output_name(self) -> str:
        return f"{self.dataset}.{self.output_format}"

    def inputs(self, input_dir: Path, after: str | None = None) -> list[InputFile]:
        """The raw files to read. after: only the dataset's own batches landed after that one (incremental)."""
        files: list[InputFile] = []
        rank = 1
        if after is not None:
            batches = sorted(input_dir.glob(f"{self.dataset}/ingest_date=*/batch_id=*"), key=batch_key)
            for folder in batches:
                if batch_key(folder) > batch_key(after) and (folder / self.entry.file).is_file():
                    files.append(InputFile(folder / self.entry.file, self.entry, batch_id_of(folder), rank))
                    rank += 1
            return files
        for name in self.extra_inputs:  # read first, ranked lowest: on a tie the dataset's own file wins
            entry = self.catalog.dataset(name)
            batch = latest_batch(input_dir / name)
            if batch is not None and (batch / entry.file).is_file():
                files.append(InputFile(batch / entry.file, entry, batch_id_of(batch), 0))
                self.defaults[name] = self.extra_inputs[name]
        for batch in selected_batches(input_dir / self.dataset):
            if (batch / self.entry.file).is_file():
                files.append(InputFile(batch / self.entry.file, self.entry, batch_id_of(batch), rank))
                rank += 1
        return files

    def read(self, spark: SparkSession, input_dir: Path, files: list[InputFile]) -> DataFrame:
        frames = [self.read_file(spark, f, input_dir) for f in files]
        df = frames[0]
        for other in frames[1:]:
            df = df.unionByName(other)
        return df

    def read_file(self, spark: SparkSession, f: InputFile, input_dir: Path) -> DataFrame:
        """Every column as text (schema-on-read), in the catalog's order, plus where each row came from."""
        if f.entry.format == "csv":
            with f.path.open(encoding="utf-8", errors="replace", newline="") as handle:
                header = next(csv.reader(handle), [])
            schema = StructType([StructField(name, StringType()) for name in header] + [StructField(CORRUPT, StringType())])
            raw = (spark.read.schema(schema).option("header", True).option("multiLine", True).option("escape", '"')
                   .option("encoding", "ISO-8859-1" if self.byte_safe else "UTF-8")
                   .option("mode", "PERMISSIVE").option("columnNameOfCorruptRecord", CORRUPT)
                   .csv(str(f.path)))
        else:
            header = f.entry.column_names
            schema = StructType([StructField(name, StringType()) for name in header] + [StructField(CORRUPT, StringType())])
            reader = spark.read.schema(schema).option("mode", "PERMISSIVE").option("columnNameOfCorruptRecord", CORRUPT)
            if f.entry.format == "json":
                reader = reader.option("multiLine", True)
            raw = reader.json(str(f.path))

        defaults = self.defaults.get(f.entry.name, {})
        missing = [c for c in self.columns if c not in header]
        extra = [c for c in header if c not in self.columns]
        if missing or extra:
            note = f"{f.path.name}: " + "; ".join(
                part for part in (f"missing {', '.join(missing)}" + (f" (filled: {defaults})" if defaults else "") if missing else "",
                                  f"dropped {', '.join(extra)}" if extra else "") if part)
            self.notes.append(note)
        aligned = [F.col(c) if c in header else F.lit(defaults.get(c)).cast("string").alias(c) for c in self.columns]
        relative = str(f.path.relative_to(input_dir)) if f.path.is_relative_to(input_dir) else str(f.path)
        numbered = self.number_rows(raw.select(*aligned, F.col(CORRUPT)))
        numbered = self.decode_text(numbered)
        return numbered.withColumn("_source_file", F.lit(relative)).withColumn("_rank", F.lit(f.rank))

    def decode_text(self, df: DataFrame) -> DataFrame:
        """Byte-safe reads hold each byte as one Latin-1 character. Turn every value back into text:
        as UTF-8 where its bytes are UTF-8 (nearly always), else as Latin-1, the bytes a legacy
        system wrote (`Pun\\xe9` -> `Puné`), flagged in _latin1_<column> so the row is marked repaired."""
        flags = []
        for name in self.columns:
            if self.byte_safe:
                as_utf8 = F.decode(F.encode(F.col(name), "ISO-8859-1"), "UTF-8")
                # U+FFFD after decoding means the bytes were not UTF-8, unless the source really held U+FFFD (bytes EF BF BD)
                latin1 = F.coalesce(as_utf8.contains(rules.REPLACEMENT) & ~F.col(name).contains("\u00ef\u00bf\u00bd"), F.lit(False))
                df = df.withColumn(f"_latin1_{name}", latin1).withColumn(name, F.when(latin1, F.col(name)).otherwise(as_utf8))
            else:
                df = df.withColumn(f"_latin1_{name}", F.lit(False))
            flags.append(f"_latin1_{name}")
        return df.withColumn("_latin1", F.greatest(*[F.col(f) for f in flags]) if len(flags) > 1 else F.col(flags[0])).drop(*flags)

    def repaired(self, name: str) -> Column:
        """ENC01 repair: mojibake (UTF-8 bytes read as Windows-1252, `PunÃ©`) encoded back to those
        bytes and read as UTF-8 (`Puné`). Exact, because every such character exists in Windows-1252."""
        value = F.col(name)
        return F.when(rules.repairable_mojibake_col(value), F.decode(F.encode(value, "windows-1252"), "UTF-8")).otherwise(value)

    def encoding_was_repaired(self) -> Column:
        damaged = [rules.repairable_mojibake_col(F.col(c)) for c in self.encoding_columns]
        return F.col("_latin1") | (F.greatest(*damaged) if len(damaged) > 1 else damaged[0])

    @staticmethod
    def number_rows(df: DataFrame) -> DataFrame:
        """source_row: the 0-based data row in the file, as the answer key counts it.

        monotonically_increasing_id() is the row's position inside its partition, plus the partition
        number shifted left 33 bits. Partitions are read in file order, so adding up the sizes of the
        partitions before a row's own gives its exact row number, with no shuffle.
        """
        tagged = df.withColumn("_pid", F.spark_partition_id()).withColumn("_mid", F.monotonically_increasing_id())
        sizes = sorted((row["_pid"], row["count"]) for row in tagged.groupBy("_pid").count().collect())
        offsets: list[Any] = []
        start = 0
        for pid, count in sizes:
            offsets += [F.lit(pid), F.lit(start)]
            start += count
        offset = F.create_map(*offsets)[F.col("_pid")] if offsets else F.lit(0)
        position = F.col("_mid") - F.shiftleft(F.col("_pid").cast("long"), 33)
        return tagged.withColumn("_source_row", (offset + position).cast("long")).drop("_pid", "_mid")

    # --- typed values ------------------------------------------------------------------------

    def kind(self, name: str) -> str:
        column = self.entry.column(name)
        assert column is not None, name
        return column.type

    def typed(self, name: str) -> Column:
        """The catalog's type, or NULL when the text does not fit it (SCH01 rejects those)."""
        kind = self.kind(name)
        value = F.col(name)
        if kind in ("string", "object"):
            return value
        cleaned = F.trim(value)
        return F.when(cleaned.rlike(PATTERNS[kind]), cleaned.cast(SPARK_TYPES[kind]))

    def type_fails(self, name: str) -> Column:
        return F.col(name).isNotNull() & self.typed(name).isNull()

    # --- rule builders, used by the jobs in the order they choose ---------------------------

    def malformed(self) -> Rule:
        return Rule("SCH01", "MALFORMED_RECORD", F.col(CORRUPT).isNotNull(),
                    F.lit(f"The record cannot be read as {self.entry.format.upper()} (wrong number of fields or broken JSON)"))

    def null_keys(self) -> Rule:
        missing = F.concat_ws(", ", *[F.when(F.col(c).isNull(), F.lit(c)) for c in self.key_columns])
        return Rule("R01", "NULL_KEY", missing != "", F.concat(F.lit("Missing "), missing))

    def bad_types(self) -> Rule:
        checked = [c for c in self.columns if self.kind(c) not in ("string", "object")]
        reason = F.coalesce(*[F.when(self.type_fails(c), F.concat(F.lit(f"{c} is not {TYPE_NAMES[self.kind(c)]}: '"), F.col(c), F.lit("'")))
                              for c in checked])
        return Rule("SCH01", "BAD_TYPE", reason.isNotNull(), reason)

    def encoding(self) -> Rule:
        """ENC01 rejects only what the repair cannot fix, such as text that really holds U+FFFD."""
        reason = F.coalesce(*[F.when(rules.mojibake_col(self.repaired(c)),
                                     F.concat(F.lit(f"Encoding damage in {c} that cannot be repaired: '"), F.col(c), F.lit("'")))
                              for c in self.encoding_columns])
        return Rule("ENC01", "ENCODING", reason.isNotNull(), reason)

    def orphans(self) -> Rule:
        reason = F.coalesce(*[F.when(~F.col(f"_ref_{c}"), F.concat(F.lit(f"{c} "), F.col(c), F.lit(f" does not exist in {ref}")))
                              for c, (ref, _) in self.references.items()])
        return Rule("R02", "ORPHAN_ID", reason.isNotNull(), reason)

    def bad_timestamps(self) -> Rule:
        reason = F.coalesce(*[F.when(rules.timestamp_out_of_range_col(self.typed(c), self.now),
                                     F.concat(F.lit(f"{c} "), F.col(c), F.lit(f" is outside {rules.EARLIEST:%Y-%m-%d} to the run time")))
                              for c in self.timestamp_columns])
        return Rule("R07", "BAD_TIMESTAMP", reason.isNotNull(), reason)

    def allowed(self, name: str, rule_id: str, code: str) -> Rule:
        """A status column: a missing value is as invalid as an unknown one."""
        column = self.entry.column(name)
        assert column is not None and column.allowed is not None, name
        value = F.col(name)
        reason = F.when(value.isNull(), F.lit(f"{name} is missing")).otherwise(
            F.concat(F.lit(f"{name} '"), value, F.lit(f"' is not one of {', '.join(column.allowed)}")))
        return Rule(rule_id, code, value.isNull() | ~value.isin(*column.allowed), reason)

    def other_allowed(self, exclude: tuple[str, ...] = ()) -> Rule:
        """SCH03: any other column with an allowed list in the catalog (role, currency, event_type, …)."""
        checks = [(c.name, list(c.allowed)) for c in self.entry.columns if c.allowed is not None and c.name not in exclude]
        reason = F.coalesce(*[F.when(F.col(name).isNotNull() & ~F.col(name).isin(*allowed),
                                     F.concat(F.lit(f"{name} '"), F.col(name), F.lit("' is not an allowed value")))
                              for name, allowed in checks]) if checks else F.lit(None).cast("string")
        return Rule("SCH03", "NOT_ALLOWED", reason.isNotNull(), reason)

    def negative(self, names: tuple[str, ...], rule_id: str = "R04", code: str = rules.NEGATIVE_AMOUNT) -> Rule:
        reason = F.coalesce(*[F.when(self.typed(c) < 0, F.concat(F.lit(f"{c} is negative: "), F.col(c))) for c in names])
        return Rule(rule_id, code, reason.isNotNull(), reason)

    def required(self) -> Rule:
        """SCH02: NOT NULL columns, other than keys (R01) and those a rule may fill in."""
        checks = [c.name for c in self.entry.columns if not c.nullable and not c.optional
                  and c.name not in self.key_columns and c.name not in self.recoverable]
        missing = F.concat_ws(", ", *[F.when(F.col(c).isNull(), F.lit(c)) for c in checks])
        return Rule("SCH02", "MISSING_VALUE", missing != "", F.concat(F.lit("Missing "), missing))

    def rules(self) -> list[Rule]:
        """The dataset's rules in order. A row is rejected by the first one it breaks."""
        raise NotImplementedError

    # --- the steps -----------------------------------------------------------------------------

    def prepare(self, spark: SparkSession, df: DataFrame, input_dir: Path) -> DataFrame:
        """R02 needs to know which keys exist: they are looked up in the referenced datasets' raw batches."""
        for column, (dataset, ref_column) in self.references.items():
            flag = f"_ref_{column}"
            ref_entry = self.catalog.dataset(dataset)
            files = [InputFile(b / ref_entry.file, ref_entry, batch_id_of(b), 0)
                     for b in selected_batches(input_dir / dataset) if (b / ref_entry.file).is_file()]
            if not files:
                self.notes.append(f"R02 not checked for {column}: no {dataset} batch in {input_dir}")
                df = df.withColumn(flag, F.lit(True))
                continue
            keys = None
            for f in files:
                part = self.read_keys(spark, f, ref_column)
                keys = part if keys is None else keys.unionByName(part)
            assert keys is not None
            keys = keys.distinct().withColumn(flag, F.lit(True))
            df = (df.withColumn("_key", self.typed(column)).join(F.broadcast(keys), "_key", "left")
                  .withColumn(flag, F.col("_key").isNull() | F.coalesce(F.col(flag), F.lit(False))).drop("_key"))
        return df

    @staticmethod
    def read_keys(spark: SparkSession, f: InputFile, column: str) -> DataFrame:
        """The distinct integer values of one column of a raw file, for R02."""
        if f.entry.format == "csv":
            raw = spark.read.option("header", True).option("multiLine", True).option("escape", '"').csv(str(f.path))
        else:
            reader = spark.read.schema(StructType([StructField(column, StringType())]))
            raw = (reader.option("multiLine", True) if f.entry.format == "json" else reader).json(str(f.path))
        value = F.trim(F.col(column))
        return raw.select(F.when(value.rlike(PATTERNS["integer"]), value.cast("long")).alias("_key")).where(F.col("_key").isNotNull())

    def classify(self, df: DataFrame) -> DataFrame:
        verdict: Column | None = None
        for rule in reversed(self.rules()):
            hit = F.struct(F.lit(rule.rule_id).alias("rule_id"), F.lit(rule.code).alias("reject_code"),
                           rule.reason.cast("string").alias("reject_reason"))
            broken = F.coalesce(rule.fails, F.lit(False))
            verdict = F.when(broken, hit) if verdict is None else F.when(broken, hit).otherwise(verdict)
        assert verdict is not None
        return df.withColumn("_reject", verdict)

    def valid_columns(self) -> list[Column]:
        """The processed row: the catalog's columns in its types, with ENC01 repairs and R10 applied. Jobs add their fixes."""
        out = []
        for name in self.columns:
            value = self.repaired(name) if name in self.encoding_columns else self.typed(name)
            if name in self.city_columns:
                value = rules.standardize_city_col(value)
            out.append(value.alias(name))
        if self.encoding_columns:
            out.append(self.encoding_was_repaired().alias("encoding_repaired"))
        return out

    def clean(self, classified: DataFrame, run_id: str) -> tuple[DataFrame, DataFrame]:
        valid = classified.where(F.col("_reject").isNull()).select(
            *self.valid_columns(), "_source_file", "_source_row", "_rank")
        rejected = classified.where(F.col("_reject").isNotNull()).select(
            *[F.col(c) for c in self.columns],
            F.col("_reject.rule_id").alias("rule_id"), F.col("_reject.reject_code").alias("reject_code"),
            F.col("_reject.reject_reason").alias("reject_reason"),
            F.col("_source_file").alias("source_file"), F.col("_source_row").alias("source_row"),
            F.lit(run_id).alias("run_id"), F.lit(self.now).alias("rejected_at"))
        return valid, rejected

    def deduplicate(self, valid: DataFrame) -> DataFrame:
        """R08: of the rows that share a business key, keep the one with the latest updated_at
        (on a tie: the later batch, then the later row in the file)."""
        order = Window.partitionBy(*self.entry.business_key).orderBy(
            F.col("updated_at").desc_nulls_last(), F.col("_rank").desc(), F.col("_source_row").desc())
        return valid.withColumn("_n", F.row_number().over(order)).where(F.col("_n") == 1).drop("_n")

    def write(self, df: DataFrame, folder: Path, name: str) -> Path:
        """One file, written by Spark into a temporary folder, then moved to folder/name."""
        spark_dir = folder / "_spark"
        writer = df.coalesce(1).write.mode("overwrite").option("timestampFormat", TIMESTAMP_FORMAT)
        if self.output_format == "csv":
            writer.option("header", True).option("escape", '"').csv(str(spark_dir))
        else:
            writer.option("ignoreNullFields", False).json(str(spark_dir))
        target = folder / name
        parts = sorted(spark_dir.glob("part-*"))
        if parts and parts[0].stat().st_size > 0:
            parts[0].replace(target)
        elif self.output_format == "csv":  # Spark writes no header for an empty result
            target.write_text(",".join(df.columns) + "\n", encoding="utf-8")
        else:
            target.write_text("", encoding="utf-8")
        shutil.rmtree(spark_dir)
        return target

    def for_storage(self, valid: DataFrame, batch_id: str) -> DataFrame:
        """A partitioned dataset carries its batch_id in every row (there is no batch_id folder) and its partition columns."""
        if not self.entry.partition_by:
            return valid
        return storage.with_partition_columns(valid.withColumn("batch_id", F.lit(batch_id)), self.entry.partition_by,
                                              self.entry.partition_source)

    def count_rows(self, path: Path) -> int:
        """Counted from the files themselves, independently of Spark."""
        if path.is_dir():
            return storage.count_parquet(path)
        with path.open(encoding="utf-8", newline="") as handle:
            if self.output_format == "csv":
                return max(sum(1 for _ in csv.reader(handle)) - 1, 0)
            return sum(1 for line in handle if line.strip())

    @staticmethod
    def publish(staging: Path, final: Path) -> None:
        """Swap the staging folder into place; a previous run's partition for the same input goes."""
        old = final.with_name(f"_replaced-{staging.name}")
        if final.exists():
            final.rename(old)
        staging.rename(final)
        if old.exists():
            shutil.rmtree(old)

    def existing_build(self, output_dir: Path) -> Path | None:
        build = storage.current_build(output_dir / self.dataset)
        return build if build is not None and storage.read_manifest(build).get("format") == "parquet" else None

    def read_existing(self, spark: SparkSession, build: Path, columns: list[str]) -> DataFrame:
        """The current processed build, in the columns a cleaned batch has (partition and batch columns dropped)."""
        return spark.read.parquet(str(build)).select(*columns)

    def merge(self, batch: DataFrame, existing: DataFrame) -> DataFrame:
        """existing + batch, one row per business key: the later updated_at wins; on a tie the existing row stays.
        Adds _new (the row came from the batch) and _existed (the key was already processed)."""
        key = self.entry.business_key
        both = existing.withColumn("_new", F.lit(False)).unionByName(batch.withColumn("_new", F.lit(True)))
        order = Window.partitionBy(*key).orderBy(F.col("updated_at").desc_nulls_last(), F.col("_new").asc())
        return (both.withColumn("_existed", F.max((~F.col("_new")).cast("int")).over(Window.partitionBy(*key)) == 1)
                .withColumn("_n", F.row_number().over(order)).where(F.col("_n") == 1).drop("_n"))

    def run(self, spark: SparkSession, input_dir: Path, output_dir: Path, reject_dir: Path, run_id: str,
            since: Watermark | None = None) -> CleanResult:
        """Clean the dataset. since: its watermark, for an incremental run (None: a full run)."""
        started, started_at = time.monotonic(), datetime.now(UTC)
        result = CleanResult(self.dataset, run_id)
        build = self.existing_build(output_dir) if since is not None else None
        incremental = since is not None and since.last_batch is not None and build is not None
        if since is not None and not incremental:
            self.notes.append("incremental run without a processed build or watermark batch: full load")
        files = self.inputs(input_dir, since.last_batch if incremental and since else None)
        if incremental and since is not None and not files:
            rows = int(storage.read_manifest(build).get("rows", 0)) if build else 0
            result.status, result.mode = "UNCHANGED", "unchanged"
            result.incremental = {"incremental_input": 0, "merged_output": rows, "new_valid": 0, "updated": 0, "unchanged": rows}
            result.watermark, result.last_batch = since.last_watermark, since.last_batch
            result.notes = [f"no raw batch after {since.last_batch}"]
            result.seconds = time.monotonic() - started
            return result
        if not files:
            result.status, result.notes = "SKIPPED", [f"no {self.dataset} batch in {input_dir}"]
            return result
        result.mode = "incremental" if incremental else "full"
        newest = max((f.path.parent for f in files if f.entry.name == self.dataset), key=batch_key)
        result.last_batch = relative_batch(newest)
        partition = f"batch_id={files[-1].batch_id}"  # the newest input batch: the same input, the same partition
        staged: storage.Staged | None = None
        rej_staging = reject_dir / self.dataset / f"_staging-{run_id}"
        classified: DataFrame | None = None
        final_valid: DataFrame | None = None
        classified_merge: DataFrame | None = None  # the merged rows, persisted while they are counted and written
        try:
            # 1. Read raw data (incremental: only rows changed after the watermark; unreadable timestamps stay, to be rejected)
            raw = self.read(spark, input_dir, files)
            if incremental and since is not None and since.last_watermark:
                stamp = self.typed("updated_at")
                raw = raw.where(stamp.isNull() | (stamp > F.to_timestamp(F.lit(since.last_watermark), TIMESTAMP_FORMAT)))
            raw = self.prepare(spark, raw, input_dir)
            # 2. Apply the rules: (valid, rejected)
            classified = self.classify(raw).persist(StorageLevel.MEMORY_AND_DISK)
            input_count = classified.count()
            valid, rejected = self.clean(classified, run_id)
            valid_count = valid.count()
            # 3. Deduplicate by business key
            deduped = self.deduplicate(valid)
            batch_valid = deduped.drop("_source_file", "_source_row", "_rank").withColumn("run_id", F.lit(run_id))
            expected_rows: int | None = None
            if incremental and build is not None:
                # 3b. Merge into what is already processed: existing + new, latest updated_at per key
                batch_valid = batch_valid.persist(StorageLevel.MEMORY_AND_DISK)
                batch_count = batch_valid.count()
                existing = self.read_existing(spark, build, batch_valid.columns)
                merged = self.merge(batch_valid, existing).persist(StorageLevel.MEMORY_AND_DISK)
                counts = {(r["_new"], r["_existed"]): r["count"] for r in merged.groupBy("_new", "_existed").count().collect()}
                new_valid, updated = counts.get((True, False), 0), counts.get((True, True), 0)
                unchanged = counts.get((False, True), 0)
                expected_rows = new_valid + updated + unchanged
                result.incremental = {"incremental_input": input_count, "merged_output": expected_rows, "new_valid": new_valid,
                                      "updated": updated, "unchanged": unchanged}
                final_valid = merged.drop("_new", "_existed")
                batch_valid.unpersist()
                classified_merge = merged
            else:
                final_valid = batch_valid.persist(StorageLevel.MEMORY_AND_DISK)
                batch_count = final_valid.count()
            duplicates = valid_count - batch_count
            result.rows_read = input_count
            newest_update = final_valid.agg(F.max("updated_at")).first()
            result.watermark = format_ts(newest_update[0] if newest_update else None)
            # 4 and 5. Write valid rows to processed/, rejected rows to rejected/ (staging first)
            rej_staging.mkdir(parents=True, exist_ok=True)
            # Sorted, so the same input always gives the same rows in the same order
            batch_id = files[-1].batch_id
            staged = storage.stage(self.for_storage(final_valid, batch_id), output_dir / self.dataset, batch_id, run_id,
                                   self.entry.partition_by, sort=self.entry.business_key)
            reject_file = self.write(rejected.orderBy("source_file", "source_row"), rej_staging, self.output_name)
            # 6. Reconcile, with the counts read back from the files (incremental: the batch, and the merged total)
            written = self.count_rows(staged.staging)
            if expected_rows is not None and written != expected_rows:
                raise ReconciliationError(f"{self.dataset}: merged output has {written:,} rows, expected {expected_rows:,}")
            reconciliation = Reconciliation(self.dataset, input_count, batch_count if expected_rows is not None else written,
                                            self.count_rows(reject_file), duplicates).check()
            result.rule_counts = {row["rule_id"]: row["count"] for row in
                                  classified.where(F.col("_reject").isNotNull()).groupBy("_reject.rule_id").count().collect()}
            result.recalculated = self.recalculated(final_valid)
            result.inputs = [{"file": str(f.path.relative_to(input_dir)) if f.path.is_relative_to(input_dir) else str(f.path),
                              "dataset": f.entry.name, "batch_id": f.batch_id} for f in files]
            result.notes = self.notes
            manifest = {
                "job_name": f"clean_{self.dataset}", "run_id": run_id, "dataset": self.dataset, "partition": partition,
                "mode": result.mode, "incremental": result.incremental, "watermark": result.watermark,
                "last_batch": result.last_batch,
                "inputs": result.inputs, "reconciliation": reconciliation.as_dict(),
                "rule_counts": dict(sorted(result.rule_counts.items())),
                "amount_recalculated": result.recalculated, "notes": self.notes,
                "started_at": iso(started_at), "finished_at": iso(datetime.now(UTC)),
            }
            write_json_atomic(rej_staging / "_manifest.json", {**manifest, "layer": "rejected", "file": self.output_name,
                                                               "format": self.output_format, "rows": reconciliation.rejected_rows})
            result.output_file = storage.commit(staged, {**manifest, "layer": "processed", "columns": final_valid.columns})
            self.publish(rej_staging, reject_dir / self.dataset / partition)
            result.reconciliation = reconciliation
            result.partition = partition
            result.reject_file = reject_dir / self.dataset / partition / self.output_name
        except ReconciliationError as error:
            result.status, result.error = "FAILED", str(error)
        except Exception as error:  # one dataset failing must not stop the others
            result.status, result.error = "FAILED", f"{error.__class__.__name__}: {error}"
        finally:
            for frame in (classified, final_valid, classified_merge):
                if frame is not None:
                    frame.unpersist()
            storage.discard(staged)  # a failed run leaves nothing half-written
            if rej_staging.exists():
                shutil.rmtree(rej_staging)
            result.seconds = time.monotonic() - started
        return result

    def recalculated(self, valid: DataFrame) -> int:
        return 0
