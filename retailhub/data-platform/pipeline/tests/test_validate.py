"""The validation tool, the schema evolution workflow, the lake folders and the run logs."""

import csv
import json
from pathlib import Path

import pytest
import yaml

from pipeline.catalog import load_catalog
from pipeline.catalog.catalog import DEFAULT_FILE
from pipeline.catalog.validate import Check, main, validate
from pipeline.common.lake import ensure_lake, latest_batch
from pipeline.common.logging_utils import JobLogger, record_run

CUSTOMER = {"customer_id": "1", "customer_name": "Asha Rao", "email": "asha.rao@example.com", "phone": "9876543210",
            "city": "Pune", "state": "Maharashtra", "pincode": "411001", "role": "customer", "is_active": "1",
            "created_at": "2026-12-20T10:00:00.000000Z", "updated_at": "2026-12-20T10:01:00.000000Z"}


def land_customers(raw: Path, rows: list[dict[str, str]], batch: str, manifest_rows: int | None = None) -> Path:
    folder = raw / "customers" / "ingest_date=2026-12-28" / f"batch_id={batch}"
    folder.mkdir(parents=True)
    with (folder / "customers.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (folder / "_manifest.json").write_text(json.dumps({"rows": len(rows) if manifest_rows is None else manifest_rows}))
    return folder


def check(raw: Path, catalog_file: Path | None = None) -> Check:
    return validate(raw, load_catalog(catalog_file), ["customers"])[0]


def test_matching_batch_passes(tmp_path: Path) -> None:
    land_customers(tmp_path, [CUSTOMER, {**CUSTOMER, "customer_id": "2"}], "20261228T060000Z-aaaaaaaa")
    result = check(tmp_path)
    assert result.status == "ok" and result.rows == 2 and result.columns == 11


def test_the_latest_batch_is_the_one_checked(tmp_path: Path) -> None:
    land_customers(tmp_path, [{k: v for k, v in CUSTOMER.items() if k != "city"}], "20261228T060000Z-aaaaaaaa")
    newest = land_customers(tmp_path, [CUSTOMER], "20261228T070000Z-bbbbbbbb")
    assert latest_batch(tmp_path / "customers") == newest
    assert check(tmp_path).status == "ok"


def test_missing_column_and_type_mismatch_are_errors(tmp_path: Path) -> None:
    land_customers(tmp_path, [{**{k: v for k, v in CUSTOMER.items() if k != "city"}, "customer_id": "C-1"}], "20261228T060000Z-aaaaaaaa")
    result = check(tmp_path)
    assert result.status == "error"
    assert "missing column: city" in result.errors
    assert any(e.startswith("type mismatch: customer_id expected integer") for e in result.errors)


def test_content_problems_are_warnings(tmp_path: Path) -> None:
    land_customers(tmp_path, [{**CUSTOMER, "email": "", "role": "admin"}], "20261228T060000Z-aaaaaaaa")
    result = check(tmp_path)
    assert result.status == "warn"
    assert "email: 1 empty values in a NOT NULL column" in result.warnings
    assert any(w.startswith("role: 1 values outside the allowed list (e.g. 'admin')") for w in result.warnings)


def test_manifest_row_count_must_agree(tmp_path: Path) -> None:
    land_customers(tmp_path, [CUSTOMER], "20261228T060000Z-aaaaaaaa", manifest_rows=5)
    assert check(tmp_path).errors == ["the file has 1 rows but its manifest says 5"]


def test_missing_core_dataset_fails_optional_one_does_not(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    results = {c.dataset: c for c in validate(tmp_path)}
    assert results["customers"].status == "error" and results["customers"].errors == ["no batch landed"]
    assert results["inventory_legacy"].status == "absent"
    assert main(["--data-dir", str(tmp_path)]) == 1
    assert "inventory_legacy.csv" in capsys.readouterr().out


def test_schema_evolution(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A new source column warns until the catalog learns it; then the same batch passes."""
    raw = tmp_path / "raw"
    tiers = ["bronze", "silver", "gold"]
    rows = [{**{k: v for k, v in CUSTOMER.items() if k not in ("created_at", "updated_at")}, "customer_id": str(i),
             "loyalty_tier": tiers[i % 3], "created_at": CUSTOMER["created_at"], "updated_at": CUSTOMER["updated_at"]} for i in range(3)]
    land_customers(raw, rows, "20261228T060000Z-aaaaaaaa")

    before = check(raw)
    assert before.status == "warn" and before.warnings == ["extra column: loyalty_tier (not in catalog)"]
    assert main(["--data-dir", str(raw), "--dataset", "customers"]) == 0  # a warning does not fail the run
    assert "⚠ extra column: loyalty_tier (not in catalog)" in capsys.readouterr().out

    data = yaml.safe_load(DEFAULT_FILE.read_text(encoding="utf-8"))
    columns = data["datasets"]["customers"]["columns"]
    columns.insert(len(columns) - 2, {"name": "loyalty_tier", "type": "string", "nullable": True, "allowed": tiers})
    updated = tmp_path / "schemas.yaml"
    updated.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    after = check(raw, updated)
    assert after.status == "ok" and after.columns == 12
    # Older batches without the column now count as missing it: mark such a column optional if old files must still pass
    old = tmp_path / "old"
    land_customers(old, [CUSTOMER], "20261228T050000Z-cccccccc")
    assert check(old, updated).errors == ["missing column: loyalty_tier"]


def test_ensure_lake_creates_every_layer(tmp_path: Path) -> None:
    made = ensure_lake(tmp_path)
    lake = tmp_path / "lake"
    for layer in ("raw", "processed", "analytics", "rejected"):
        assert (lake / layer).is_dir()
    assert {p.name for p in (lake / "analytics").iterdir()} == {
        "enriched-orders", "order-payment-summary", "star-schema", "daily-sales", "monthly-sales", "product-performance",
        "customer-analysis", "payment-analysis", "payment-method-summary", "inventory-status", "low-stock-alerts"}
    assert {p.name for p in (lake / "analytics" / "star-schema").iterdir()} == {"fact_sales", "dim_customer", "dim_product", "dim_date"}
    assert {p.name for p in (lake / "processed").iterdir()} == {"customers", "products", "orders", "payments", "inventory", "events"}
    assert (tmp_path / "logs").is_dir()
    assert made and ensure_lake(tmp_path) == []  # running it again changes nothing


def test_log_file_and_run_record(tmp_path: Path) -> None:
    log = JobLogger("test_job", log_dir=tmp_path)
    log.info("Landed 2 rows", dataset="customers", rows=2)
    record_run(tmp_path, log, "OK", rows=2)
    log.close()
    assert log.log_file is not None
    line = json.loads(log.log_file.read_text(encoding="utf-8").splitlines()[0])
    assert line["run_id"] == log.run_id and line["dataset"] == "customers" and line["rows"] == 2
    run = json.loads((tmp_path / "runs.jsonl").read_text(encoding="utf-8"))
    assert run["run_id"] == log.run_id and run["status"] == "OK" and run["log_file"] == str(log.log_file)
