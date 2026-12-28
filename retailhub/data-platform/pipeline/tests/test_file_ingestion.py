import csv
import io
import json
from pathlib import Path

import pytest

from pipeline.catalog import load_catalog
from pipeline.common.logging_utils import JobLogger
from pipeline.ingestion import file_ingestion
from pipeline.ingestion.file_ingestion import ingest

TS = "2026-10-01T10:00:00.000000Z"


def columns(name: str) -> list[str]:
    return load_catalog().dataset(name).column_names


INVENTORY_HEADER = columns("inventory")


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def customer(i: int, city: str = "Pune") -> dict:
    return {"customer_id": i, "customer_name": f"Person {i}", "email": f"p{i}@example.com", "phone": "9876543210", "city": city,
            "state": "Maharashtra", "pincode": "411001", "role": "customer", "is_active": 1, "created_at": TS, "updated_at": TS}


def landed(result) -> Path:
    assert result.path is not None
    return result.path


def manifest(result) -> dict:
    return json.loads((landed(result).parent / "_manifest.json").read_text())


@pytest.fixture
def src(tmp_path):
    folder = tmp_path / "exports"
    folder.mkdir()
    return folder


def test_csv_lands_unchanged_with_a_manifest(src, tmp_path, log):
    write_csv(src / "customers.csv", columns("customers"), [customer(i) for i in range(1, 6)])
    [result] = ingest(src, tmp_path / "landing", ["customers"], log)

    assert (result.status, result.rows, result.columns) == ("OK", 5, 11)
    assert landed(result).read_bytes() == (src / "customers.csv").read_bytes()
    parts = landed(result).relative_to(tmp_path / "landing").parts
    assert parts[0] == "customers" and parts[1].startswith("ingest_date=") and parts[2].startswith("batch_id=")
    info = manifest(result)
    assert info["rows"] == 5 and info["status"] == "OK" and len(info["sha256"]) == 64
    assert info["types"]["customer_id"] == {"expected": "integer", "inferred": "integer", "values": 5, "nulls": 0, "type_mismatches": 0,
                                            "null_violations": 0, "not_allowed": 0}
    assert info["types"]["updated_at"]["inferred"] == "timestamp"


def test_json_array(src, tmp_path, log):
    products = [{"product_id": i, "product_name": f"P{i}", "price": 99.5, "active": True, "updated_at": TS} for i in range(3)]
    (src / "products.json").write_text(json.dumps(products))
    [result] = ingest(src, tmp_path / "landing", ["products"], log)
    assert result.rows == 3
    assert result.types["price"]["inferred"] == "decimal"
    assert result.types["active"]["inferred"] == "boolean"
    assert any(f.startswith("missing fields: ") and "category_id" in f for f in result.findings)  # the fixture has only some fields


def test_jsonl_events(src, tmp_path, log):
    lines = [{"event_id": f"pv-{i}", "event_type": "page_view", "user_id": None if i % 2 else i, "session_id": "s",
              "event_timestamp": TS, "updated_at": TS} for i in range(4)]
    (src / "events.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    [result] = ingest(src, tmp_path / "landing", ["events"], log)
    assert result.rows == 4
    assert result.types["user_id"]["nulls"] == 2
    assert landed(result).read_bytes() == (src / "events.jsonl").read_bytes()


def test_dirty_rows_land_exactly_as_they_are(src, tmp_path, log):
    # customers: one mojibake city and one city in raw Latin-1 bytes (not UTF-8)
    write_csv(src / "customers.csv", columns("customers"), [customer(1), customer(2, "PunÃ©"), customer(3, "SENTINEL")])
    raw = (src / "customers.csv").read_bytes().replace(b"SENTINEL", "Puné".encode("latin-1"))
    (src / "customers.csv").write_bytes(raw)
    # orders: a duplicate line, a 1970 timestamp, an empty status, a missing amount
    order = {c: "" for c in columns("orders")} | {"order_id": 1, "line_no": 1, "customer_id": 1, "product_id": 1,
                                                          "quantity": 2, "line_total": "10.00", "order_status": "PLACED",
                                                          "order_timestamp": TS, "updated_at": TS}
    write_csv(src / "orders.csv", columns("orders"), [
        order, order, order | {"line_no": 2, "order_timestamp": "1970-01-01T00:00:00.000000Z"},
        order | {"line_no": 3, "order_status": "", "line_total": ""}])
    # events: an unexpected field, and a last line cut off half-way
    (src / "events.jsonl").write_text(json.dumps({"event_id": "pv-1", "event_timestamp": TS, "received_at": TS}) + "\n" + '{"event_id": "pv-2", "ev')

    results = {r.dataset: r for r in ingest(src, tmp_path / "landing", ["customers", "orders", "events"], log)}
    for name, filename in (("customers", "customers.csv"), ("orders", "orders.csv"), ("events", "events.jsonl")):
        assert landed(results[name]).read_bytes() == (src / filename).read_bytes()  # byte for byte

    assert results["customers"].status == "WARN"
    assert "1 rows hold bytes that are not UTF-8 (landed as they are)" in results["customers"].findings
    assert "1 rows look like mojibake (UTF-8 read as Windows-1252)" in results["customers"].findings
    assert results["orders"].rows == 4 and results["orders"].status == "OK"  # row-level problems are for cleaning (B5)
    events = results["events"]
    assert events.rows == 1 and events.status == "WARN"
    assert not any("received_at" in f for f in events.findings)  # an optional column in the catalog
    assert any(f.startswith("1 lines are not a JSON object") for f in events.findings)
    assert "the last line has no newline: the file may have been cut off" in events.findings


def test_empty_files_still_land(src, tmp_path, log):
    (src / "inventory.csv").write_text(",".join(INVENTORY_HEADER) + "\n")
    (src / "payments.csv").write_bytes(b"")
    results = {r.dataset: r for r in ingest(src, tmp_path / "landing", ["inventory", "payments"], log)}

    assert results["inventory"].rows == 0
    assert landed(results["inventory"]).read_text() == ",".join(INVENTORY_HEADER) + "\n"
    assert "no data rows (header only)" in results["inventory"].findings
    assert results["payments"].status == "WARN"
    assert landed(results["payments"]).read_bytes() == b""
    assert "empty file: no header row" in results["payments"].findings


def test_missing_and_extra_columns_are_reported(src, tmp_path, log):
    columns = [c for c in INVENTORY_HEADER if c != "warehouse_id"] + ["last_counted_by"]
    write_csv(src / "inventory_legacy.csv", columns, [{c: "1" for c in columns} | {"updated_at": TS, "last_counted_by": "ops"}])
    [result] = ingest(src, tmp_path / "landing", ["inventory_legacy"], log)
    assert result.status == "WARN"
    assert "missing columns: warehouse_id" in result.findings
    assert "unexpected columns: last_counted_by" in result.findings


def test_type_mismatch_is_a_warning(src, tmp_path, log):
    write_csv(src / "customers.csv", columns("customers"), [customer(1), customer(2) | {"created_at": "22/12/2026"}])
    [result] = ingest(src, tmp_path / "landing", ["customers"], log)
    assert "created_at: 1 values are not timestamp (the data looks like string)" in result.findings


def test_a_missing_file_fails_only_that_dataset(src, tmp_path, capsys):
    write_csv(src / "customers.csv", columns("customers"), [customer(1)])
    code = file_ingestion.main(["--source-dir", str(src), "--output-dir", str(tmp_path / "landing")])
    out = capsys.readouterr().out
    assert code == 1
    assert "File Ingestion Summary" in out
    assert "customers ║" in out and "ERROR" in out
    assert len(list((tmp_path / "landing").glob("customers/*/*/customers.csv"))) == 1


def test_log_lines_are_json(src, tmp_path):
    stream = io.StringIO()
    write_csv(src / "customers.csv", columns("customers"), [customer(1)])
    log = JobLogger("file_ingestion", stream=stream)
    ingest(src, tmp_path / "landing", ["customers"], log)
    entries = [json.loads(line) for line in stream.getvalue().splitlines()]
    landed_entry = next(e for e in entries if e["message"] == "Landed 1 rows")
    assert landed_entry["run_id"] == log.run_id and landed_entry["job_name"] == "file_ingestion"
    assert landed_entry["dataset"] == "customers" and landed_entry["level"] == "INFO"
    assert landed_entry["rows"] == 1 and "duration_seconds" in landed_entry and landed_entry["timestamp"].endswith("Z")


DIRTY = Path("/data/dirty")


@pytest.mark.skipif(not (DIRTY / "answer_key.json").is_file(), reason="needs data/dirty from scripts.generate_dirty_data")
def test_the_real_dirty_files_ingest(tmp_path, log):
    names = ["customers", "products", "orders", "payments", "inventory", "inventory_legacy"]  # events is large: see the CLI
    results = ingest(DIRTY, tmp_path / "landing", names, log)
    assert [r.status for r in results if r.status == "ERROR"] == []
    for result in results:
        assert landed(result).read_bytes() == (DIRTY / load_catalog().dataset(result.dataset).file).read_bytes()
