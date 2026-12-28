"""B10: structured logs, the audit trail, quality checks, retry, --from, the summary and reruns."""

import io
import json
import re
import shutil
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from pipeline.__main__ import main as pipeline_main
from pipeline.catalog.catalog import load_catalog
from pipeline.common.logging_utils import REQUIRED_FIELDS, JobLogger, StructuredLogger, new_run_id
from pipeline.quality.data_quality import CHECKS, Context, DataQualityCheck, failed_errors, run_checks
from pipeline.query.duckdb_engine import DuckDBEngine
from pipeline.runner import JobFailed, Run, StageRecord, is_transient, run_pipeline, short_error, summary
from pipeline.tests.conftest import TinyLake

RUN_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{8}$")
GENERATED = {"run_id", "batch_id"}  # differ between two runs of the same data, like the timestamps below


def lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.fixture
def lake(tiny_lake: TinyLake, tmp_path: Path) -> Path:
    """A copy of the tiny lake that a test may change."""
    copy = tmp_path / "lake"
    shutil.copytree(tiny_lake.lake, copy)
    return copy


# ── structured logging ──────────────────────────────────────────────────────────────────────

def test_run_id_is_time_then_random() -> None:
    run_id = new_run_id(datetime(2026, 12, 28, 10, 30, 45, tzinfo=UTC))
    assert RUN_ID.match(run_id) and run_id.startswith("20261228-103045-")
    assert new_run_id() != new_run_id()


def test_log_lines_are_json_with_the_required_fields_and_tracebacks_only_in_the_file(tmp_path: Path) -> None:
    console = io.StringIO()
    log = StructuredLogger("clean_orders", run_id="20261228-103045-abc12345", stream=console, log_file=tmp_path / "run.jsonl")
    log.log("INFO", "Cleaning completed", dataset="orders", input_count=20, valid_count=19, rejected_count=1)
    try:
        raise ValueError("bad row")
    except ValueError:
        log.error("Cleaning failed", dataset="orders", exc_info=True)
    log.close()
    [info, error] = [json.loads(line) for line in console.getvalue().splitlines()]
    assert list(info)[: len(REQUIRED_FIELDS)] == list(REQUIRED_FIELDS)
    assert info["job"] == "clean_orders" and info["run_id"] == "20261228-103045-abc12345" and info["dataset"] == "orders"
    assert (info["level"], info["message"], info["input_count"], info["rejected_count"]) == ("INFO", "Cleaning completed", 20, 1)
    assert error["error_type"] == "ValueError" and "traceback" not in error and "Traceback" not in console.getvalue()
    stored = lines(tmp_path / "run.jsonl")
    assert stored[0] == info and "Traceback" in stored[1]["traceback"] and "bad row" in stored[1]["traceback"]
    assert StructuredLogger is JobLogger


# ── a run's logs, audit record and summary ──────────────────────────────────────────────────

def test_a_run_logs_every_job_to_its_run_file(tiny_lake: TinyLake) -> None:
    report = tiny_lake.report
    assert RUN_ID.match(report.run_id)
    entries = lines(Path(report.log_file))
    assert Path(report.log_file) == tiny_lake.lake / "logs" / f"{report.run_id}.jsonl"
    assert all(set(REQUIRED_FIELDS) <= set(e) and e["run_id"] == report.run_id for e in entries)
    jobs = {e["job"] for e in entries}
    assert {"pipeline", "clean_orders", "clean_events", "transformation", "sales_aggregation", "payments_aggregation",
            "inventory_aggregation", "data_quality"} <= jobs
    [cleaned] = [e for e in entries if e["job"] == "clean_orders" and e["message"] == "Cleaning completed"]
    assert (cleaned["dataset"], cleaned["input_count"], cleaned["valid_count"], cleaned["rejected_count"]) == ("orders", 9, 9, 0)


def test_the_audit_record_has_every_stage(tiny_lake: TinyLake) -> None:
    logs = tiny_lake.lake / "logs"
    [record] = lines(logs / "audit.jsonl")
    assert json.loads((logs / "latest_run.json").read_text()) == record
    assert record["run_id"] == tiny_lake.report.run_id and record["status"] == "SUCCESS" and record["error"] is None
    assert record["started_at"] < record["finished_at"] and record["duration_seconds"] > 0
    stages = {s["stage"]: s for s in record["stages"]}
    assert list(stages) == ["cleaning", "transformation", "aggregation"]
    assert stages["cleaning"]["datasets"]["orders"] == {"mode": "full", "input": 9, "valid": 9, "rejected": 0, "duplicates": 0}
    assert set(stages["cleaning"]["datasets"]) == {"customers", "products", "orders", "payments", "inventory", "events"}
    assert stages["transformation"]["datasets"]["enriched_orders"] == {"input": 9, "output": 9, "orphans": 0}
    assert stages["aggregation"]["datasets"]["daily_sales"] == {"output": 5}
    assert stages["aggregation"]["datasets"]["low_stock_alerts"] == {"output": 2}
    checks = [c for s in record["stages"] for c in s["checks"]]
    assert len(checks) == len(CHECKS) == 18
    assert [c["name"] for c in checks if not c["passed"]] == ["daily_sales_has_no_gaps"]  # a warning: the run went on
    assert record["total_revenue"] == "1300.00"


def test_the_summary_shows_the_run_at_a_glance(tiny_lake: TinyLake) -> None:
    text = summary(tiny_lake.report)
    assert f"Pipeline Run Complete — {tiny_lake.report.run_id}" in text
    for line in ("Status:      SUCCESS", "Cleaning:    6 datasets, 0 rejected, 0 duplicates", "Joins:       9 enriched orders, 0 orphans",
                 "Aggregation: ₹1,300.00 total revenue", "Quality:     17/18 checks passed (1 warning)",
                 f"Logs:  {tiny_lake.report.log_file}", f"Audit: {tiny_lake.lake / 'logs' / 'audit.jsonl'}"):
        assert line in text, line


# ── quality checks ──────────────────────────────────────────────────────────────────────────

@pytest.fixture
def context(tiny_lake: TinyLake) -> Iterator[Context]:
    engine = DuckDBEngine(tiny_lake.lake)
    yield Context(tiny_lake.lake, engine, load_catalog(), datetime.now(UTC))
    engine.close()


def tamper(context: Context, table: str, select: str) -> None:
    """Make one dataset look broken: `select` reads the real rows from {t}."""
    context.engine.conn.execute(f'CREATE OR REPLACE TABLE "_real_{table}" AS FROM "{table}"')
    context.engine.conn.execute(f'CREATE OR REPLACE VIEW "{table}" AS {select.format(t=f"_real_{table}")}')


def check(name: str) -> DataQualityCheck:
    return next(c for c in CHECKS if c.name == name)


BREAKS = {  # check -> (dataset, rows that break it)
    "required_fields_not_null": ("orders", "SELECT * REPLACE (CASE WHEN line_no = 1 THEN NULL ELSE order_id END AS order_id) FROM {t}"),
    "order_status_allowed": ("orders", "SELECT * REPLACE ('LOST' AS order_status) FROM {t}"),
    "payment_status_allowed": ("payments", "SELECT * REPLACE ('MAYBE' AS payment_status) FROM {t}"),
    "unique_business_keys": ("customers", "FROM {t} UNION ALL FROM {t}"),
    "order_timestamp_in_range": ("orders", "SELECT * REPLACE (TIMESTAMPTZ '2024-06-01 00:00:00+00' AS order_timestamp) FROM {t}"),
    "orders_reference_customers": ("orders", "SELECT * REPLACE (customer_id + 100 AS customer_id) FROM {t}"),
    "orders_reference_products": ("orders", "SELECT * REPLACE (product_id + 100 AS product_id) FROM {t}"),
    "payments_reference_orders": ("payments", "SELECT * REPLACE (order_id + 100 AS order_id) FROM {t}"),
    "enriched_rows_equal_orders": ("enriched_orders", "FROM {t} LIMIT 3"),
    "fact_keys_reference_dimensions": ("fact_sales", "SELECT * REPLACE (customer_key + 1000 AS customer_key) FROM {t}"),
    "fact_measures_not_null": ("fact_sales", "SELECT * REPLACE (NULL::DECIMAL(12, 2) AS line_total) FROM {t}"),
    "no_orphan_order_lines": ("enriched_orders", "SELECT * REPLACE (false AS product_found) FROM {t}"),
    "daily_revenue_sums_to_monthly": ("daily_sales", "SELECT * REPLACE (total_revenue + 0.01 AS total_revenue) FROM {t}"),
    "monthly_revenue_sums_to_total": ("monthly_sales", "SELECT * REPLACE (total_revenue + 0.01 AS total_revenue) FROM {t}"),
    "no_negative_revenue": ("product_performance", "SELECT * REPLACE (-total_revenue AS total_revenue) FROM {t}"),
    "payment_success_rate_between_0_and_1": ("payment_method_summary", "SELECT * REPLACE (success_rate + 1.5 AS success_rate) FROM {t}"),
}


def test_every_check_is_covered_and_has_a_severity() -> None:
    assert set(BREAKS) | {"reject_rate_below_5_percent", "daily_sales_has_no_gaps"} == {c.name for c in CHECKS}
    assert {c.name for c in CHECKS if c.severity == "warning"} == {"reject_rate_below_5_percent", "no_orphan_order_lines",
                                                                  "daily_sales_has_no_gaps"}
    with pytest.raises(ValueError, match="severity"):
        DataQualityCheck("x", "fatal", "cleaning", lambda c: (True, "", {}))


@pytest.mark.parametrize("name", sorted(BREAKS))
def test_each_check_passes_on_good_data_and_catches_bad_data(context: Context, name: str) -> None:
    rule = check(name)
    assert rule.run(context).passed, name
    table, select = BREAKS[name]
    tamper(context, table, select)
    result = rule.run(context)
    assert not result.passed and result.severity == rule.severity and result.message
    assert bool(failed_errors([result])) == (rule.severity == "error")  # only an error stops the pipeline


def test_the_order_window_ends_at_the_run(context: Context) -> None:
    early = Context(context.lake_dir, context.engine, context.catalog, datetime(2026, 11, 1, tzinfo=UTC))
    result = check("order_timestamp_in_range").run(early)
    assert not result.passed and result.details["outside"] == 4  # the order lines from 1 November (IST) on


def test_a_high_reject_rate_is_a_warning(context: Context, tmp_path: Path) -> None:
    assert check("reject_rate_below_5_percent").run(context).passed
    batch = tmp_path / "processed" / "orders" / "batch_id=x"
    batch.mkdir(parents=True)
    (batch / "_manifest.json").write_text(json.dumps({"reconciliation": {"input_rows": 100, "rejected_rows": 6}}))
    result = check("reject_rate_below_5_percent").run(Context(tmp_path, context.engine, context.catalog, context.now))
    assert (result.passed, result.severity, result.details["reject_rates"]) == (False, "warning", {"orders": 0.06})


def test_days_without_sales_are_a_warning(context: Context) -> None:
    gaps = check("daily_sales_has_no_gaps").run(context)
    assert (gaps.passed, gaps.severity) == (False, "warning") and gaps.details["examples"][:2] == ["2026-10-06", "2026-10-07"]
    tamper(context, "daily_sales", "FROM {t} WHERE sale_date <= DATE '2026-10-05'")
    assert check("daily_sales_has_no_gaps").run(context).passed


def test_a_missing_dataset_fails_its_checks(tmp_path: Path) -> None:
    results = run_checks("aggregation", tmp_path)
    assert results and all(not r.passed and "no data to check" in r.message for r in results)


# ── retry and failure messages ──────────────────────────────────────────────────────────────

@pytest.fixture
def run(tmp_path: Path) -> Iterator[tuple[Run, list[float]]]:
    waits: list[float] = []
    runner = Run(tmp_path / "raw", tmp_path / "lake", "20261228-103045-abc12345", 5.0, waits.append, lambda _: None)
    yield runner, waits
    runner.close()


def flaky(errors: list[BaseException]) -> Any:
    def job() -> str:
        if errors:
            raise errors.pop(0)
        return "done"
    return job


def test_a_transient_error_is_retried_once_after_5_seconds(run: tuple[Run, list[float]]) -> None:
    runner, waits = run
    record = StageRecord("transformation")
    assert runner.attempt(record, "transformation", None, flaky([OSError(5, "Input/output error")])) == "done"
    assert (waits, record.attempts) == ([5.0], {"transformation": 2})
    entries = lines(runner.log_file)
    assert [e["level"] for e in entries] == ["ERROR", "WARNING"] and "retrying in 5 s" in entries[1]["message"]


def test_a_second_transient_error_fails_the_job(run: tuple[Run, list[float]]) -> None:
    runner, waits = run
    record = StageRecord("aggregation")
    oom = RuntimeError("An error occurred while calling o1.parquet.\n: java.lang.OutOfMemoryError: Java heap space\n\tat org.apache...")
    with pytest.raises(JobFailed) as failure:
        runner.attempt(record, "sales_aggregation", "daily_sales", flaky([oom, oom]))
    assert waits == [5.0] and record.attempts == {"sales_aggregation": 2}
    assert failure.value.describe() == ("aggregation failed in job sales_aggregation on dataset daily_sales: "
                                        "RuntimeError: java.lang.OutOfMemoryError: Java heap space")


def test_a_permanent_error_is_not_retried(run: tuple[Run, list[float]]) -> None:
    runner, waits = run
    record = StageRecord("cleaning")
    with pytest.raises(JobFailed) as failure:
        runner.attempt(record, "clean_orders", "orders", flaky([ValueError("column order_id missing")]))
    assert waits == [] and record.attempts == {"clean_orders": 1}
    assert failure.value.describe() == "cleaning failed in job clean_orders on dataset orders: ValueError: column order_id missing"


def test_which_errors_are_transient() -> None:
    assert is_transient(MemoryError()) and is_transient(OSError(5, "Input/output error")) and is_transient(TimeoutError())
    assert is_transient("Py4JJavaError: java.lang.OutOfMemoryError: GC overhead limit exceeded")
    assert is_transient("java.io.IOException: No space left on device")
    assert not is_transient(FileNotFoundError("products")) and not is_transient(ValueError("bad"))
    assert not is_transient("AnalysisException: column not found")
    assert short_error(RuntimeError("first line\n\tat a.b.C(C.java:1)")) == "RuntimeError: first line"
    assert is_transient(RuntimeError("An error occurred while calling o9.save.\n: java.io.IOException: Stream closed"))


# ── --from, failures and reruns ─────────────────────────────────────────────────────────────

def test_from_quality_runs_only_the_checks(lake: Path) -> None:
    before = sorted(p.relative_to(lake) for p in (lake / "analytics").rglob("*"))
    report = run_pipeline(lake / "raw", lake, from_stage="quality", out=lambda _: None)
    assert report.status == "SUCCESS" and [s.stage for s in report.stages] == ["quality"] and len(report.checks) == 18
    assert sorted(p.relative_to(lake) for p in (lake / "analytics").rglob("*")) == before
    assert "Cleaning:    skipped (--from quality)" in summary(report)


def test_from_aggregation_keeps_processed_and_star_schema(lake: Path) -> None:
    kept = {p: p.stat().st_mtime_ns for p in [*(lake / "processed").rglob("*.parquet"), *(lake / "analytics/star-schema").rglob("*.parquet")]}
    report = run_pipeline(lake / "raw", lake, from_stage="aggregation", out=lambda _: None)
    assert report.status == "SUCCESS" and [s.stage for s in report.stages] == ["aggregation"]
    assert {p: p.stat().st_mtime_ns for p in kept} == kept
    assert len(lines(lake / "logs" / "audit.jsonl")) == 2


def test_the_cli_takes_from_and_exits_1_on_failure(lake: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert pipeline_main(["--from", "quality", "--lake-dir", str(lake)]) == 0
    assert "Quality:     17/18 checks passed" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        pipeline_main(["--from", "loading", "--lake-dir", str(lake)])
    with pytest.raises(ValueError, match="--from"):
        run_pipeline(lake / "raw", lake, from_stage="loading")


def test_a_failed_error_check_stops_the_run(lake: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pipeline import runner

    real = runner.run_checks

    def broken(stage: str | None, lake_dir: Path) -> Any:
        results = real(stage, lake_dir)
        results[0].passed, results[0].message = False, "made to fail"
        return results

    monkeypatch.setattr(runner, "run_checks", broken)
    report = run_pipeline(lake / "raw", lake, from_stage="quality", out=lambda _: None)
    assert report.status == "FAILED" and report.failed_stage == "quality" and report.failed_job == "data_quality"
    assert "required_fields_not_null" in (report.error or "") and "made to fail" in (report.error or "")


def outputs(lake: Path) -> dict[str, list[tuple[Any, ...]]]:
    """Every processed and analytics dataset's rows, without what differs from run to run."""
    engine = DuckDBEngine(lake)
    try:
        result = {}
        for table in engine.tables:
            columns = engine.conn.execute(f'DESCRIBE "{table.name}"').fetchall()
            keep = [f'"{c[0]}"' for c in columns if c[0] not in GENERATED and not c[0].endswith(("_run_at", "processed_at", "created_ts"))]
            result[table.name] = engine.conn.execute(f'SELECT {", ".join(keep)} FROM "{table.name}" ORDER BY ALL').fetchall()
        return result
    finally:
        engine.close()


def test_a_rerun_gives_the_same_outputs(tiny_lake: TinyLake, lake: Path) -> None:
    report = run_pipeline(lake / "raw", lake, out=lambda _: None)
    assert report.status == "SUCCESS" and report.run_id != tiny_lake.report.run_id
    assert outputs(lake) == outputs(tiny_lake.lake)
    first, second = lines(lake / "logs" / "audit.jsonl")
    for key in ("stages",):
        for a, b in zip(first[key], second[key], strict=True):
            assert (a["datasets"], [(c["name"], c["passed"]) for c in a["checks"]]) == (b["datasets"], [(c["name"], c["passed"]) for c in b["checks"]])


def test_a_corrupt_input_fails_clearly_and_from_transformation_recovers(lake: Path, capsys: pytest.CaptureFixture[str]) -> None:
    [part] = (lake / "processed" / "products").rglob("*.parquet")
    good = part.read_bytes()
    part.write_bytes(b"not a parquet file")
    cleaned = sorted((lake / "processed").rglob("*.parquet"))

    failed = run_pipeline(lake / "raw", lake, from_stage="transformation", retry_delay=0)
    assert failed.status == "FAILED" and (failed.failed_stage, failed.failed_job, failed.failed_dataset) == ("transformation", "transformation", "products")
    assert failed.error and failed.error.startswith("transformation failed in job transformation on dataset products: GoldError: cannot read products")
    console = capsys.readouterr()
    assert "Traceback" not in console.out + console.err
    assert "Pipeline Run FAILED" in summary(failed) and "python -m pipeline --from transformation" in summary(failed)
    assert any("traceback" in e for e in lines(Path(failed.log_file)))  # the whole story is in the run's file
    assert sorted((lake / "processed").rglob("*.parquet")) == cleaned  # the cleaned data is kept

    part.write_bytes(good)
    recovered = run_pipeline(lake / "raw", lake, from_stage="transformation", out=lambda _: None)
    assert recovered.status == "SUCCESS" and recovered.total_revenue == "1300.00"

    audit = lines(lake / "logs" / "audit.jsonl")
    assert [(a["status"], a["from_stage"]) for a in audit] == [("SUCCESS", "cleaning"), ("FAILED", "transformation"), ("SUCCESS", "transformation")]
    assert len({a["run_id"] for a in audit}) == 3 and audit[1]["error"] == failed.error and audit[2]["error"] is None
    assert json.loads((lake / "logs" / "latest_run.json").read_text())["run_id"] == recovered.run_id
