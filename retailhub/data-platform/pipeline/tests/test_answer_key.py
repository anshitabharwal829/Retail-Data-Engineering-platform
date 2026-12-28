"""End to end on dirty data: export → dirty generator → raw → cleaning → checked against the answer key.

The same steps as the manual run on data/dirty, on a small synthetic export so it runs in CI.
"""

import json
from pathlib import Path

from pyspark.sql import SparkSession

from pipeline.cleaning import CLEANERS
from pipeline.cleaning.verify_against_answer_key import main as verify_main
from pipeline.cleaning.verify_against_answer_key import verify
from pipeline.common.logging_utils import JobLogger
from pipeline.ingestion.file_ingestion import ingest
from pipeline.tests.lake_fixtures import make_export
from scripts.generate_dirty_data import generate


def test_cleaning_matches_the_answer_key(spark: SparkSession, tmp_path: Path, log: JobLogger) -> None:
    clean = make_export(tmp_path / "exports")
    key = generate(clean, tmp_path / "dirty", dirty_rate=0.2, seed=42)
    kinds = {(i["file"], i["noise_type"], "also_blanked" in i) for i in key["injections"]}
    assert ("orders.csv", "null_or_zero_amount", True) in kinds and ("orders.csv", "null_or_zero_amount", False) in kinds
    assert {i["noise_type"] for i in key["injections"]} == {
        "duplicate_row", "null_or_zero_amount", "orphan_id", "invalid_status", "late_event", "bad_timestamp", "encoding", "schema_drift"}

    lake = tmp_path / "test-lake"
    names = ["customers", "products", "orders", "payments", "inventory", "inventory_legacy", "events"]
    ingest(tmp_path / "dirty", lake / "raw", names, log)
    for name, cleaner in CLEANERS.items():
        result = cleaner().run(spark, lake / "raw", lake / "processed", lake / "rejected", "test-run")
        assert result.status == "OK", (name, result.error)
        assert result.reconciliation is not None and result.reconciliation.balanced

    report = verify(key, lake / "processed", lake / "rejected")
    assert report.missed == [] and report.false_positives == []
    assert all(expected == actual for expected, actual in report.counts.values()), report.counts
    assert sum(report.caught.values()) == len(key["injections"])
    assert report.passed

    (tmp_path / "key.json").write_text(json.dumps(key))
    assert verify_main(["--reject-dir", str(lake / "rejected"), "--answer-key", str(tmp_path / "key.json")]) == 0


def test_clean_data_rejects_nothing(spark: SparkSession, tmp_path: Path, log: JobLogger) -> None:
    """No false positives on the clean export: every rule passes on data that follows them."""
    clean = make_export(tmp_path / "exports")
    ingest(clean, tmp_path / "raw", ["customers", "products", "orders", "payments", "inventory", "events"], log)
    for name, cleaner in CLEANERS.items():
        result = cleaner().run(spark, tmp_path / "raw", tmp_path / "processed", tmp_path / "rejected", "test-run")
        assert result.reconciliation is not None, (name, result.error)
        assert (result.reconciliation.rejected_rows, result.reconciliation.duplicates_removed) == (0, 0), (name, result.rule_counts)
