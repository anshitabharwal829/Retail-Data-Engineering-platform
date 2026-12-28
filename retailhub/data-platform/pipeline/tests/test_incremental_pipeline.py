"""B11: watermarks, incremental extraction and cleaning, the merge, reruns and resets.

(test_incremental.py is B3's: the MySQL extractor's own watermarks.)
"""

import csv
import json
import shutil
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from pipeline.__main__ import main as pipeline_main
from pipeline.common.logging_utils import JobLogger
from pipeline.incremental.simulate_changes import Changes, simulate
from pipeline.incremental.watermark import Watermark, WatermarkStore, format_ts, parse
from pipeline.ingestion import mysql_extractor
from pipeline.ingestion.file_ingestion import ingest
from pipeline.query.duckdb_engine import DuckDBEngine
from pipeline.runner import RunReport, resolve_mode, run_pipeline
from pipeline.tests.conftest import FakeDatabase, TinyLake
from pipeline.tests.lake_fixtures import tiny_export
from pipeline.tests.test_monitoring import outputs

DATASETS = {"customers", "products", "orders", "payments", "inventory", "events"}
SIMULATED_AT = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)  # after the tiny lake's newest change, before the test runs


@pytest.fixture
def lake(tiny_lake: TinyLake, tmp_path: Path) -> Path:
    copy = tmp_path / "lake"
    shutil.copytree(tiny_lake.lake, copy)
    return copy


def incremental(lake: Path, **kwargs: Any) -> RunReport:
    report = run_pipeline(lake / "raw", lake, mode="incremental", out=lambda _: None, **kwargs)
    assert report.status == "SUCCESS", report.error
    return report


def cleaned(report: RunReport) -> dict[str, dict[str, Any]]:
    return next(s.datasets for s in report.stages if s.stage == "cleaning")


def query(lake: Path, sql: str) -> list[dict[str, Any]]:
    engine = DuckDBEngine(lake)
    try:
        return engine.query(sql)
    finally:
        engine.close()


def simulated_lines(changes: Changes) -> list[dict[str, str]]:
    with (changes.batches["orders"] / "orders.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


# ── the watermark store ─────────────────────────────────────────────────────────────────────

def test_a_full_load_saves_a_watermark_for_every_dataset(tiny_lake: TinyLake) -> None:
    marks = WatermarkStore(tiny_lake.lake).load()
    assert set(marks) == DATASETS
    assert marks["customers"].last_watermark == "2026-09-03T06:00:00.000000Z"  # the newest updated_at of the three
    assert marks["orders"].last_watermark == "2026-11-20T06:00:00.000000Z"
    assert (marks["orders"].rows_processed, marks["customers"].rows_processed, marks["payments"].rows_processed) == (9, 3, 8)
    assert all(m.last_run_id == tiny_lake.report.run_id and m.mode == "full" for m in marks.values())
    assert marks["orders"].last_batch and marks["orders"].last_batch.startswith("ingest_date=")
    assert tiny_lake.report.watermarks["orders"] == "2026-11-20T06:00:00.000000Z"


def test_the_store_is_written_whole_and_can_be_reset(tmp_path: Path) -> None:
    store = WatermarkStore(tmp_path)
    assert store.load() == {} and not store.exists() and store.reset() is False
    assert format_ts(parse("2026-12-22T14:30:00Z")) == "2026-12-22T14:30:00.000000Z"
    store.save({"orders": Watermark("2026-12-22T14:30:00.000000Z", "ingest_date=x/batch_id=y", "r1", "t", 5)})
    assert json.loads(store.path.read_text())["orders"]["rows_processed"] == 5
    assert not list(store.path.parent.glob("*.partial"))
    assert store.reset() and not store.exists()
    assert resolve_mode("auto", tmp_path) == "full"


# ── incremental runs ────────────────────────────────────────────────────────────────────────

def test_an_incremental_run_with_no_changes_reads_nothing_and_changes_nothing(tiny_lake: TinyLake, lake: Path) -> None:
    before = WatermarkStore(lake).load()
    report = incremental(lake)
    assert report.mode == "incremental"
    assert all(d["mode"] == "unchanged" and d["incremental_input"] == 0 for d in cleaned(report).values())
    assert outputs(lake) == outputs(tiny_lake.lake)
    after = WatermarkStore(lake).load()
    assert {k: v.last_watermark for k, v in after.items()} == {k: v.last_watermark for k, v in before.items()}
    assert {v.last_run_id for v in after.values()} == {report.run_id} and all(v.rows_processed == 0 for v in after.values())


def test_an_incremental_run_merges_the_changes(lake: Path) -> None:
    changes = simulate(lake, seed=3, now=SIMULATED_AT)
    assert (len(changes.moved_customers), len(changes.repriced_products), len(changes.new_orders), len(changes.new_customers)) == (3, 3, 10, 2)
    report = incremental(lake)
    sets = cleaned(report)
    # only what changed was read; the rest was left as it was
    assert {k: (d["mode"], d["incremental_input"]) for k, d in sets.items()} == {
        "customers": ("incremental", 5), "products": ("incremental", 3), "orders": ("incremental", 10),
        "payments": ("unchanged", 0), "inventory": ("unchanged", 0), "events": ("unchanged", 0)}
    assert {k: sets["customers"][k] for k in ("merged_output", "new_valid", "updated", "unchanged")} == {
        "merged_output": 5, "new_valid": 2, "updated": 3, "unchanged": 0}
    assert {k: sets["orders"][k] for k in ("merged_output", "new_valid", "updated", "unchanged")} == {
        "merged_output": 19, "new_valid": 10, "updated": 0, "unchanged": 9}
    assert sets["products"]["updated"] == 3

    # changed rows have their new values, new rows are there, no key twice
    cities = {r["customer_id"]: r["city"] for r in query(lake, "SELECT customer_id, city FROM customers")}
    assert all(cities[cid] == new for cid, (_, new) in changes.moved_customers.items())
    assert set(changes.new_customers) <= set(cities) and len(cities) == 5
    prices = {r["product_id"]: r["price"] for r in query(lake, "SELECT product_id, price FROM products")}
    assert {pid: str(prices[pid]) for pid in changes.repriced_products} == {pid: new for pid, (_, new) in changes.repriced_products.items()}
    [counts] = query(lake, "SELECT count(*) AS n, count(DISTINCT (order_id, line_no)) AS keys FROM orders")
    assert counts == {"n": 19, "keys": 19}

    # the joins see every change: a moved customer's old orders show the new city too
    enriched = query(lake, "SELECT customer_id, city, count(*) AS n FROM enriched_orders GROUP BY ALL")
    assert sum(r["n"] for r in enriched) == 19
    assert all(r["city"] == cities[r["customer_id"]] for r in enriched)

    # the aggregates include the new orders (PLACED counts as revenue)
    added = sum(Decimal(line["line_total"]) for line in simulated_lines(changes))
    [total] = query(lake, "SELECT sum(total_revenue) AS r FROM daily_sales")
    assert total["r"] == Decimal("1300.00") + added
    assert report.total_revenue == str(Decimal("1300.00") + added)

    marks = WatermarkStore(lake).load()
    assert marks["orders"].last_watermark == max(line["updated_at"] for line in simulated_lines(changes))
    assert marks["orders"].rows_processed == 10 and marks["orders"].mode == "incremental"
    assert marks["orders"].last_batch and marks["orders"].last_batch.endswith(changes.batches["orders"].name)


def test_a_failed_run_does_not_move_the_watermark(lake: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pipeline import runner

    simulate(lake, seed=3, now=SIMULATED_AT)
    before = WatermarkStore(lake).path.read_text()

    def broken(self: Any, record: Any) -> None:
        raise runner.JobFailed("transformation", "transformation", None, "made to fail")

    monkeypatch.setattr(runner.Run, "transformation", broken)
    failed = run_pipeline(lake / "raw", lake, mode="incremental", out=lambda _: None)
    assert failed.status == "FAILED" and failed.failed_stage == "transformation" and failed.watermarks == {}
    assert WatermarkStore(lake).path.read_text() == before  # not moved
    assert cleaned(failed)["orders"]["merged_output"] == 19  # the cleaned data is kept
    assert "Watermarks:  not moved" in runner.summary(failed)

    monkeypatch.undo()
    again = incremental(lake)
    assert cleaned(again)["orders"]["incremental_input"] == 10  # the same records, read again
    assert cleaned(again)["orders"]["merged_output"] == 19 and cleaned(again)["orders"]["new_valid"] == 0  # not twice
    assert WatermarkStore(lake).path.read_text() != before


def test_the_same_changes_delivered_twice_change_nothing(lake: Path) -> None:
    changes = simulate(lake, seed=3, now=SIMULATED_AT)
    incremental(lake)
    first = outputs(lake)
    # run again: nothing new
    assert all(d["incremental_input"] == 0 for d in cleaned(incremental(lake)).values())
    assert outputs(lake) == first
    # the same rows arrive again, in a later batch: read, but not newer than the watermark, so skipped
    for folder in changes.batches.values():
        shutil.copytree(folder, folder.with_name(folder.name[:-8] + "zzzzzzzz"))
    report = incremental(lake)
    assert {k: d["incremental_input"] for k, d in cleaned(report).items() if d["mode"] == "incremental"} == {
        "customers": 0, "products": 0, "orders": 0}
    assert outputs(lake) == first


def test_reset_makes_the_next_run_a_full_load(lake: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert pipeline_main(["--reset-watermarks", "--lake-dir", str(lake)]) == 0
    assert "the next run is a full load" in capsys.readouterr().out.lower()
    assert not WatermarkStore(lake).exists() and resolve_mode("auto", lake) == "full"
    report = run_pipeline(lake / "raw", lake, mode="auto", out=lambda _: None)
    assert report.status == "SUCCESS" and report.mode == "full"
    assert all(d["mode"] == "full" for d in cleaned(report).values())
    assert set(WatermarkStore(lake).load()) == DATASETS and resolve_mode("auto", lake) == "incremental"


# ── incremental ingestion ───────────────────────────────────────────────────────────────────

def test_file_ingestion_lands_only_what_is_new(tmp_path: Path) -> None:
    exports, raw = tiny_export(tmp_path / "exports"), tmp_path / "raw"
    log = JobLogger("test", log_dir=tmp_path / "logs")
    names = ["customers", "orders"]
    assert [r.status for r in ingest(exports, raw, names, log)] == ["OK", "OK"]
    # nothing changed: nothing lands
    assert [r.status for r in ingest(exports, raw, names, log, incremental=True)] == ["UNCHANGED", "UNCHANGED"]
    assert len(list(raw.glob("*/ingest_date=*/batch_id=*"))) == 2
    # the export was overwritten with a change: the whole file lands again
    (exports / "customers.csv").write_text((exports / "customers.csv").read_text().replace("Delhi", "Agra"))
    # and a timestamped increment appeared beside the orders export
    shutil.copy(exports / "orders.csv", exports / "orders_20261201T000000Z.csv")
    results = ingest(exports, raw, names, log, incremental=True)
    assert [(r.dataset, r.status) for r in results] == [("customers", "OK"), ("orders", "OK"), ("orders", "UNCHANGED")]
    modes = sorted(json.loads(m.read_text())["mode"] for m in raw.glob("orders/*/*/_manifest.json"))
    assert modes == ["file", "incremental"]
    assert [r.status for r in ingest(exports, raw, names, log, incremental=True)] == ["UNCHANGED", "UNCHANGED"]
    log.close()


def test_the_mysql_extractor_reads_after_the_pipeline_watermark(tmp_path: Path, fake_db: FakeDatabase, log: JobLogger) -> None:
    since: dict[str, str | None] = {"customers": "2026-12-20T10:00:00.123456Z"}  # customer 2 last changed then, customer 1 after
    [result] = mysql_extractor.extract(fake_db.fetch, ["customers"], tmp_path / "raw", None, True, log, since=since)
    assert (result.mode, result.rows, result.watermark_from) == ("incremental", 1, since["customers"])
    assert fake_db.calls == [("customers", datetime(2026, 12, 20, 10, 0, 0, 123456))]
    assert not list(tmp_path.rglob("watermarks.json"))  # the pipeline moves its own watermark, after the run
    [full] = mysql_extractor.extract(fake_db.fetch, ["customers"], tmp_path / "raw", None, True, log, since={})
    assert (full.mode, full.rows) == ("full", 2)


def test_an_incremental_run_from_changed_export_files(lake: Path, tmp_path: Path) -> None:
    """The export file is overwritten, so it lands whole; cleaning still reads only the changed row."""
    exports = tiny_export(tmp_path / "exports")
    with (exports / "customers.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    rows[2].update(city="Nagpur", updated_at="2026-11-30T09:00:00.000000Z")
    with (exports / "customers.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    report = incremental(lake, source="files", source_dir=exports)
    landed = next(s.datasets for s in report.stages if s.stage == "ingestion")
    assert landed["customers"]["rows"] == 3 and landed["customers"]["batches"] == 1
    sets = cleaned(report)
    assert (sets["customers"]["incremental_input"], sets["customers"]["updated"]) == (1, 1)
    assert all(sets[d]["incremental_input"] == 0 for d in DATASETS - {"customers"})
    assert {r["customer_id"]: r["city"] for r in query(lake, "SELECT customer_id, city FROM customers")}[3] == "Nagpur"
