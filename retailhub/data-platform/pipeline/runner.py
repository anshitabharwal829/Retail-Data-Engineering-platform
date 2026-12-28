"""The pipeline after ingestion, with monitoring: clean → join → aggregate, quality checks after each (phases B7, B10).

    run_pipeline(raw_dir, lake_dir)                          # every stage
    run_pipeline(raw_dir, lake_dir, from_stage="transformation")   # skip cleaning: use processed/ as it is
    run_pipeline(raw_dir, lake_dir, mode="incremental")            # only what changed since the watermarks (B11)
    run_pipeline(raw_dir, lake_dir, mode="auto", source="files")   # land the exports first, then the rest

One run_id for the whole run. Every job logs JSON lines to the console and to
<lake>/logs/<run_id>.jsonl (full tracebacks in the file only). At the end, one audit record is
appended to <lake>/logs/audit.jsonl and the same record is written to <lake>/logs/latest_run.json.

    stage            jobs                                   then
    cleaning         clean_<dataset> × 6                    quality checks "cleaning"
    transformation   join + star schema                     quality checks "transformation"
    aggregation      sales, payments, inventory             quality checks "aggregation"
    quality          (no job: every check, on the lake as it is; for --from quality)

With a source ("files" or "mysql"), an ingestion stage lands new data in raw/ first. Modes (B11):
full reads every raw batch; incremental reads only what came after each dataset's watermark and
merges it into processed/ (joins and aggregates are then rebuilt from the whole of processed/);
auto is full when there is no watermark store yet, incremental otherwise. The watermarks
(<lake>/state/watermarks.json) move only when the whole run has succeeded.

A job that fails with a transient error (out of memory, an I/O error) is tried once more after
retry_delay seconds. Any other failure, a second failure, or a failed error-severity check stops
the run: the later stages do not run, and what earlier stages published stays (a rerun can start
from the failed stage). Warning-severity checks are recorded and the run goes on.
"""

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from pipeline.aggregation import inventory_analysis, payment_analysis, sales_aggregation
from pipeline.catalog.catalog import load_catalog
from pipeline.cleaning import CLEANERS
from pipeline.cleaning.__main__ import render as render_cleaning
from pipeline.cleaning.__main__ import run as clean
from pipeline.common.config import load_settings
from pipeline.common.gold import GoldError, GoldResult, read_gold
from pipeline.common.landing import iso, write_json_atomic
from pipeline.common.logging_utils import JobLogger, new_run_id
from pipeline.common.retry import call_with_retry
from pipeline.common.spark import get_spark
from pipeline.incremental.watermark import Watermark, WatermarkStore
from pipeline.quality.data_quality import CheckResult, failed_errors, run_checks
from pipeline.quality.data_quality import render as render_checks
from pipeline.transformation import join_retail_data, star_schema
from pipeline.transformation.__main__ import render as render_gold

STAGES = ("ingestion", "cleaning", "transformation", "aggregation", "quality")
MODES = ("full", "incremental", "auto")
SOURCES = ("files", "mysql")
AGGREGATIONS = {"sales": sales_aggregation, "payments": payment_analysis, "inventory": inventory_analysis}
RETRY_DELAY = 5.0
TRANSIENT_MARKERS = ("OutOfMemoryError", "java.io.IOException", "Too many open files", "Connection reset", "Broken pipe",
                     "MemoryError", "TimeoutError", "ConnectionError")
PERMANENT_OS_ERRORS = (FileNotFoundError, PermissionError, IsADirectoryError, NotADirectoryError)


class JobFailed(Exception):
    """A job failed; says which, on which dataset, and whether it is worth another try."""

    def __init__(self, stage: str, job: str, dataset: str | None, message: str, transient: bool = False) -> None:
        super().__init__(message)
        self.stage, self.job, self.dataset, self.message, self.transient = stage, job, dataset, message, transient

    def describe(self) -> str:
        where = f" on dataset {self.dataset}" if self.dataset else ""
        return f"{self.stage} failed in job {self.job}{where}: {self.message}"


def error_text(error: BaseException) -> str:
    java = getattr(error, "java_exception", None)
    return str(java.toString()) if java is not None else str(error)


def short_error(error: BaseException) -> str:
    """One line a person can read: the Java exception behind a Py4J error, never a stack trace."""
    text = [line.strip() for line in error_text(error).splitlines() if line.strip()]
    first = text[0] if text else ""
    if first.startswith("An error occurred while calling"):  # Py4J: the Java exception is the next line, ": java.lang..."
        first = next((line.lstrip(": ") for line in text[1:] if line.startswith(":")), first)
    return f"{type(error).__name__}: {first}"[:500] if first else type(error).__name__


def is_transient(error: BaseException | str) -> bool:
    """Worth one more try: memory, I/O and connection trouble, not wrong data or a bug."""
    if isinstance(error, JobFailed):
        return error.transient
    if isinstance(error, GoldError):
        return False
    if isinstance(error, BaseException):
        if isinstance(error, MemoryError | TimeoutError | ConnectionError):
            return True
        if isinstance(error, OSError):
            return not isinstance(error, PERMANENT_OS_ERRORS)
        error = error_text(error)  # all of it: a Py4J error names the Java exception on its second line
    return any(marker in error for marker in TRANSIENT_MARKERS)


@dataclass
class StageRecord:
    stage: str
    status: str = "SUCCESS"
    datasets: dict[str, dict[str, Any]] = field(default_factory=dict)
    checks: list[dict[str, Any]] = field(default_factory=list)
    attempts: dict[str, int] = field(default_factory=dict)
    duration_seconds: float = 0.0


@dataclass
class RunReport:
    run_id: str
    started_at: str
    from_stage: str
    raw_dir: str
    lake_dir: str
    log_file: str
    audit_file: str
    finished_at: str = ""
    duration_seconds: float = 0.0
    status: str = "SUCCESS"
    stages: list[StageRecord] = field(default_factory=list)
    error: str | None = None
    failed_stage: str | None = None
    failed_job: str | None = None
    failed_dataset: str | None = None
    total_revenue: str | None = None
    mode: str = "full"
    source: str | None = None
    watermarks: dict[str, Any] = field(default_factory=dict)  # what the store was moved to (empty: not moved)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def checks(self) -> list[dict[str, Any]]:
        return [c for s in self.stages for c in s.checks]


class Run:
    def __init__(self, raw_dir: Path, lake_dir: Path, run_id: str, retry_delay: float, sleep: Callable[[float], None],
                 out: Callable[[str], None], mode: str = "full", source: str | None = None, source_dir: Path | None = None,
                 fetch: Any = None) -> None:
        self.raw_dir, self.lake_dir, self.run_id = raw_dir, lake_dir, run_id
        self.mode, self.source, self.source_dir, self.fetch = mode, source, source_dir, fetch
        self.store = WatermarkStore(lake_dir)
        self.since: dict[str, Watermark] = self.store.load() if mode == "incremental" else {}
        self.pending: dict[str, Watermark] = {}  # saved only when the whole run succeeds
        self.processed, self.rejected, self.analytics = lake_dir / "processed", lake_dir / "rejected", lake_dir / "analytics"
        self.log_dir = lake_dir / "logs"
        self.log_file = self.log_dir / f"{run_id}.jsonl"
        self.retry_delay, self.sleep, self.out = retry_delay, sleep, out
        self.loggers: dict[str, JobLogger] = {}

    def logger(self, job: str) -> JobLogger:
        if job not in self.loggers:
            self.loggers[job] = JobLogger(job, run_id=self.run_id, log_file=self.log_file)
        return self.loggers[job]

    def close(self) -> None:
        for log in self.loggers.values():
            log.close()

    def attempt[T](self, record: StageRecord, job: str, dataset: str | None, fn: Callable[[], T]) -> T:
        """Run one job; once more after retry_delay if it failed for a transient reason."""
        log = self.logger(job)
        tries = 0

        def once() -> T:
            nonlocal tries
            tries += 1
            try:
                return fn()
            except JobFailed:
                raise
            except Exception as error:
                log.error(f"{job} failed: {short_error(error)}", dataset=dataset, exc_info=True)
                raise JobFailed(record.stage, job, getattr(error, "dataset", None) or dataset, short_error(error),
                                is_transient(error)) from error

        def on_retry(n: int, delay: float, error: BaseException) -> None:
            log.warning(f"{job} failed with a transient error; retrying in {delay:g} s", dataset=dataset, attempt=n + 1, error=str(error))
            self.out(f"  {job}: transient error, retrying in {delay:g} s: {error}")

        try:
            return call_with_retry(once, retries=1, base_delay=self.retry_delay, transient=is_transient, on_retry=on_retry,
                                   sleep=self.sleep)
        finally:
            record.attempts[job] = tries

    # ── stages ──────────────────────────────────────────────────────────────────────────────

    def ingestion(self, record: StageRecord) -> None:
        log = self.logger(f"{self.source}_ingestion")
        incremental = self.mode == "incremental"

        def land() -> list[Any]:
            if self.source == "files":
                from pipeline.ingestion.file_ingestion import chosen_datasets, ingest

                catalog = load_catalog()
                source_dir = self.source_dir or load_settings().source_dir
                return ingest(source_dir, self.raw_dir, chosen_datasets("all", source_dir, catalog), log, catalog, incremental=incremental)
            from pipeline.ingestion import mysql_extractor

            since = {name: mark.last_watermark for name, mark in self.since.items()}
            if self.fetch is not None:
                return mysql_extractor.extract(self.fetch, mysql_extractor.NAMES, self.raw_dir, None, incremental, log, since=since)
            engine = mysql_extractor.make_engine(load_settings())
            try:
                return mysql_extractor.extract(mysql_extractor.database_fetch(engine), mysql_extractor.NAMES, self.raw_dir, None,
                                               incremental, log, since=since)
            finally:
                engine.dispose()

        results = self.attempt(record, log.job_name, None, land)
        for r in results:
            entry = record.datasets.setdefault(r.dataset, {"rows": 0, "batches": 0, "status": r.status})
            entry["rows"] += r.rows
            entry["batches"] += r.path is not None
            entry["status"] = r.status if r.status in ("ERROR", "WARN") else entry["status"]
        failed = [r for r in results if r.status == "ERROR"]
        if failed:
            first = failed[0]
            detail = getattr(first, "message", "") or "; ".join(getattr(first, "findings", []))
            raise JobFailed("ingestion", log.job_name, first.dataset, detail or "the source could not be read")
        self.out("\n".join(f"  {name}: {d['rows']:,} rows in {d['batches']} new batch(es) ({d['status']})"
                           for name, d in record.datasets.items()))

    def cleaning(self, record: StageRecord) -> None:
        results = []
        for name in CLEANERS:
            job = f"clean_{name}"
            log = self.logger(job)

            def one(name: str = name, log: JobLogger = log, job: str = job) -> Any:
                started = time.monotonic()
                [result] = clean(self.raw_dir, self.processed, self.rejected, [name], log, since=self.since)
                if result.status == "FAILED":
                    raise JobFailed("cleaning", job, name, str(result.error), is_transient(str(result.error)))
                r = result.reconciliation
                if r is not None:
                    log.info("Cleaning completed", dataset=name, input_count=r.input_rows, valid_count=r.valid_rows,
                             rejected_count=r.rejected_rows, duplicate_count=r.duplicates_removed,
                             duration_seconds=round(time.monotonic() - started, 2))
                return result

            result = self.attempt(record, job, name, one)
            results.append(result)
            r = result.reconciliation
            if r is not None:
                record.datasets[name] = {"mode": result.mode, "input": r.input_rows, "valid": r.valid_rows, "rejected": r.rejected_rows,
                                         "duplicates": r.duplicates_removed, **result.incremental}
            elif result.status == "UNCHANGED":
                record.datasets[name] = {"mode": result.mode, "input": 0, "valid": 0, "rejected": 0, "duplicates": 0, **result.incremental}
            else:
                record.datasets[name] = {"status": result.status, "notes": result.notes}
            if result.status in ("OK", "UNCHANGED"):
                self.pending[name] = Watermark(result.watermark, result.last_batch, self.run_id, iso(datetime.now(UTC)),
                                               result.rows_read, result.mode)
        self.out(render_cleaning(results))

    def transformation(self, record: StageRecord) -> None:
        log = self.logger("transformation")

        def build() -> list[GoldResult]:
            spark = get_spark()
            started = time.monotonic()
            results, inputs = join_retail_data.run(spark, self.processed, self.analytics, self.run_id, log)
            enriched = read_gold(spark, self.analytics, "enriched_orders")
            results += star_schema.run(spark, self.analytics, inputs, enriched, self.run_id, log)
            log.info("Transformation completed", dataset="enriched_orders", input_count=results[0].metrics.get("input"),
                     output_count=results[0].rows, duration_seconds=round(time.monotonic() - started, 2))
            return results

        results = self.attempt(record, "transformation", None, build)
        for r in results:
            if r.name == "enriched_orders":
                m = r.metrics
                record.datasets[r.name] = {"input": m.get("input"), "output": r.rows,
                                           "orphans": m.get("orphan_customer_lines", 0) + m.get("orphan_product_lines", 0)}
            else:
                record.datasets[r.name] = {"output": r.rows}
        self.out(render_gold("Join and Star Schema Summary (B6)", results))

    def aggregation(self, record: StageRecord) -> None:
        results: list[GoldResult] = []
        for name, module in AGGREGATIONS.items():
            job = f"{name}_aggregation"
            log = self.logger(job)
            source = self.analytics if name == "sales" else self.processed

            def one(module: Any = module, log: JobLogger = log, source: Path = source) -> list[GoldResult]:
                return list(module.run(get_spark(), source, self.analytics, self.run_id, log))

            produced = self.attempt(record, job, None, one)
            for r in produced:
                log.info("Aggregation completed", dataset=r.name, input_count=sum(r.input_rows.values()), output_count=r.rows)
                record.datasets[r.name] = {"output": r.rows}
            results += produced
        self.out(render_gold("Aggregation Summary (B7)", results))

    def quality(self, record: StageRecord, stage: str | None) -> list[CheckResult]:
        log = self.logger("data_quality")
        results = run_checks(stage, self.lake_dir)
        for r in results:
            level = "INFO" if r.passed else ("ERROR" if r.severity == "error" else "WARNING")
            log.log(level, f"Check {'passed' if r.passed else 'failed'}: {r.name}", dataset=r.stage, check=r.name,
                    severity=r.severity, passed=r.passed, detail=r.message, details=r.details)
        record.checks += [r.as_dict() for r in results]
        self.out(f"\nQuality checks ({stage or 'all stages'}):\n{render_checks(results)}")
        errors = failed_errors(results)
        if errors:
            names = ", ".join(r.name for r in errors)
            raise JobFailed(record.stage, "data_quality", None, f"{len(errors)} error-severity check(s) failed: {names} "
                            f"({errors[0].message})")
        return results


def revenue(lake_dir: Path) -> str | None:
    from pipeline.query.duckdb_engine import DuckDBEngine  # only once the aggregates exist

    engine = DuckDBEngine(lake_dir)
    try:
        if not any(t.name == "daily_sales" for t in engine.tables):
            return None
        value = engine.conn.execute("SELECT sum(total_revenue) FROM daily_sales").fetchone()
        return str(value[0]) if value and value[0] is not None else None
    finally:
        engine.close()


def append_audit(report: RunReport) -> None:
    log_dir = Path(report.audit_file).parent
    log_dir.mkdir(parents=True, exist_ok=True)
    record = report.as_dict()
    with Path(report.audit_file).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")
    write_json_atomic(log_dir / "latest_run.json", record)


def resolve_mode(mode: str, lake_dir: Path) -> str:
    """auto: full on a lake without watermarks, incremental once a run has saved them."""
    if mode not in MODES:
        raise ValueError(f"--mode must be one of {', '.join(MODES)}")
    return ("incremental" if WatermarkStore(lake_dir).exists() else "full") if mode == "auto" else mode


def run_pipeline(raw_dir: Path, lake_dir: Path, from_stage: str | None = None, run_id: str | None = None,
                 retry_delay: float = RETRY_DELAY, sleep: Callable[[float], None] = time.sleep,
                 out: Callable[[str], None] = print, mode: str = "full", source: str | None = None,
                 source_dir: Path | None = None, fetch: Any = None) -> RunReport:
    """from_stage: where to start (default: ingestion with a source, else cleaning). fetch: stands in for MySQL in tests."""
    from_stage = from_stage or ("ingestion" if source else "cleaning")
    if from_stage not in STAGES:
        raise ValueError(f"--from must be one of {', '.join(STAGES)}")
    if source is not None and source not in SOURCES:
        raise ValueError(f"--source must be one of {', '.join(SOURCES)}")
    if from_stage == "ingestion" and source is None:
        raise ValueError("--from ingestion needs --source files or --source mysql")
    mode = resolve_mode(mode, lake_dir)
    started, clock = datetime.now(UTC), time.monotonic()
    run_id = run_id or new_run_id(started)
    run = Run(raw_dir, lake_dir, run_id, retry_delay, sleep, out, mode, source, source_dir, fetch)
    report = RunReport(run_id, iso(started), from_stage, str(raw_dir), str(lake_dir), str(run.log_file), str(run.log_dir / "audit.jsonl"),
                       mode=mode, source=source)
    pipeline_log = run.logger("pipeline")
    pipeline_log.info("Pipeline started", from_stage=from_stage, raw_dir=str(raw_dir), lake_dir=str(lake_dir), mode=mode, source=source,
                      watermarks={k: v.last_watermark for k, v in run.since.items()})
    todo = ["quality"] if from_stage == "quality" else list(STAGES[STAGES.index(from_stage):STAGES.index("quality")])
    if source is None and "ingestion" in todo:
        todo.remove("ingestion")
    try:
        for stage in todo:
            record = StageRecord(stage)
            report.stages.append(record)
            stage_clock = time.monotonic()
            out(f"\n=== {stage} ===\n")
            pipeline_log.info("Stage started", stage=stage)
            try:
                if stage == "quality":
                    run.quality(record, None)
                else:
                    getattr(run, stage)(record)
                    if stage != "ingestion":  # the checks start once there is processed data
                        run.quality(record, stage)
            except JobFailed:
                record.status = "FAILED"
                raise
            finally:
                record.duration_seconds = round(time.monotonic() - stage_clock, 2)
            pipeline_log.info("Stage completed", stage=stage, duration_seconds=record.duration_seconds)
        report.total_revenue = revenue(lake_dir)
        if run.pending:  # the whole run succeeded: only now do the watermarks move
            run.store.save(run.pending)
            report.watermarks = {k: v.last_watermark for k, v in run.pending.items()}
            pipeline_log.info("Watermarks saved", path=str(run.store.path), watermarks=report.watermarks)
    except JobFailed as failure:
        report.status, report.error = "FAILED", failure.describe()
        report.failed_stage, report.failed_job, report.failed_dataset = failure.stage, failure.job, failure.dataset
        pipeline_log.error(f"Pipeline failed: {failure.describe()}", dataset=failure.dataset, stage=failure.stage, job_failed=failure.job)
    except Exception as error:  # a bug in the runner itself: still record the run
        report.status, report.error = "FAILED", f"pipeline error: {short_error(error)}"
        pipeline_log.error(report.error, exc_info=True)
    finally:
        finished = datetime.now(UTC)
        report.finished_at, report.duration_seconds = iso(finished), round(time.monotonic() - clock, 2)
        pipeline_log.info("Pipeline finished", status=report.status, duration_seconds=report.duration_seconds, error=report.error)
        append_audit(report)
        run.close()
    return report


def summary(report: RunReport) -> str:
    """The run at a glance (the console's last lines)."""
    by_stage = {s.stage: s for s in report.stages}
    rule = "═" * 63
    title = "Pipeline Run Complete" if report.status == "SUCCESS" else "Pipeline Run FAILED"
    lines = [rule, f"  {title} — {report.run_id}", rule,
             f"  Duration:    {report.duration_seconds:,.0f} seconds", f"  Status:      {report.status}",
             f"  Mode:        {report.mode}" + (f" (source: {report.source})" if report.source else ""), ""]
    if "ingestion" in by_stage:
        landed = by_stage["ingestion"].datasets.values()
        lines.append(f"  Ingestion:   {sum(d['rows'] for d in landed):,} rows landed in {sum(d['batches'] for d in landed)} batch(es)")
    if "cleaning" in by_stage:
        sets = [d for d in by_stage["cleaning"].datasets.values() if "input" in d]
        lines.append(f"  Cleaning:    {len(sets)} datasets, {sum(d['rejected'] for d in sets):,} rejected, "
                     f"{sum(d['duplicates'] for d in sets):,} duplicates")
        merged = [d for d in sets if "merged_output" in d]
        if merged:
            read, new = sum(d["incremental_input"] for d in merged), sum(d["new_valid"] for d in merged)
            lines.append(f"  Incremental: {read:,} rows read, {new:,} new, "
                         f"{sum(d['updated'] for d in merged):,} updated")
    elif report.from_stage not in ("ingestion", "cleaning"):
        lines.append("  Cleaning:    skipped (--from " + report.from_stage + ")")
    if "transformation" in by_stage and "enriched_orders" in by_stage["transformation"].datasets:
        enriched = by_stage["transformation"].datasets["enriched_orders"]
        lines.append(f"  Joins:       {enriched['output']:,} enriched orders, {enriched['orphans']:,} orphans")
    if report.total_revenue is not None:
        lines.append(f"  Aggregation: ₹{Decimal(report.total_revenue):,.2f} total revenue")
    checks = report.checks
    if checks:
        passed = sum(c["passed"] for c in checks)
        warnings = sum(not c["passed"] and c["severity"] == "warning" for c in checks)
        errors = sum(not c["passed"] and c["severity"] == "error" for c in checks)
        detail = ", ".join(x for x in (f"{warnings} warning{'s' * (warnings != 1)}" if warnings else "",
                                       f"{errors} failed" if errors else "") if x)
        lines.append(f"  Quality:     {passed}/{len(checks)} checks passed" + (f" ({detail})" if detail else ""))
    if report.error:
        lines += ["", f"  Error:       {report.error}"]
        if report.status == "FAILED" and report.mode == "incremental":
            lines.append("  Watermarks:  not moved: the next run reads the same records again")
        if report.failed_stage in STAGES[:4]:
            lines.append(f"  Fix it, then: python -m pipeline --from {report.failed_stage} --lake-dir {report.lake_dir}")
    lines += ["", f"  Logs:  {report.log_file}", f"  Audit: {report.audit_file}", rule]
    return "\n".join(lines)
