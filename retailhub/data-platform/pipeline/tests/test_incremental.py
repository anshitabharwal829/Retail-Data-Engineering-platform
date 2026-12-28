import csv
import json
from datetime import timedelta

from pipeline.ingestion import mysql_extractor
from pipeline.ingestion.mysql_extractor import extract
from pipeline.tests.conftest import T0


def marks(path):
    return json.loads(path.read_text())


def rows_in(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_full_load_creates_the_watermark(tmp_path, fake_db, log):
    wm = tmp_path / "watermarks.json"
    [result] = extract(fake_db.fetch, ["customers"], tmp_path / "landing", wm, True, log)  # no watermark yet: full
    assert result.mode == "full" and result.rows == 2
    entry = marks(wm)["customers"]
    assert entry["last_updated_at"] == "2026-12-20T10:01:00.123456Z"  # the newest updated_at landed
    assert entry["last_rows"] == 2 and entry["last_mode"] == "full" and entry["last_run"].endswith("Z")
    assert fake_db.calls == [("customers", None)]


def test_incremental_takes_only_the_new_row(tmp_path, fake_db, log):
    wm = tmp_path / "watermarks.json"
    extract(fake_db.fetch, ["customers"], tmp_path / "landing", wm, True, log)
    before = marks(wm)["customers"]["last_updated_at"]

    new = dict(fake_db.rows["customers"][0], customer_id=3, email="new@example.com", created_at=T0 + timedelta(days=1),
               updated_at=T0 + timedelta(days=1))
    fake_db.rows["customers"].append(new)
    [result] = extract(fake_db.fetch, ["customers"], tmp_path / "landing", wm, True, log)

    assert (result.mode, result.rows, result.watermark_from) == ("incremental", 1, before)
    assert [r["customer_id"] for r in rows_in(result.path)] == ["3"]
    assert marks(wm)["customers"]["last_updated_at"] == "2026-12-21T10:00:00.123456Z"
    assert fake_db.calls[-1][1] is not None  # the watermark was passed to the query


def test_an_updated_row_comes_again(tmp_path, fake_db, log):
    wm = tmp_path / "watermarks.json"
    extract(fake_db.fetch, ["inventory"], tmp_path / "landing", wm, True, log)
    fake_db.rows["inventory"][1] |= {"stock_quantity": 6, "updated_at": T0 + timedelta(hours=5)}  # a sale
    [result] = extract(fake_db.fetch, ["inventory"], tmp_path / "landing", wm, True, log)
    assert [(r["variant_id"], r["stock_quantity"]) for r in rows_in(result.path)] == [("21", "6")]


def test_a_failed_write_leaves_the_watermark(tmp_path, fake_db, log, monkeypatch):
    wm = tmp_path / "watermarks.json"
    extract(fake_db.fetch, ["orders"], tmp_path / "landing", wm, True, log)
    before = wm.read_text()
    fake_db.rows["orders"].append(dict(fake_db.rows["orders"][0], order_id=101, updated_at=T0 + timedelta(days=2)))

    def disk_full(name, path, rows):
        path.write_text("half a fi")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(mysql_extractor, "write_rows", disk_full)
    [result] = extract(fake_db.fetch, ["orders"], tmp_path / "landing", wm, True, log)
    assert result.status == "ERROR"
    assert wm.read_text() == before  # did not move
    assert not list((tmp_path / "landing").rglob("*.partial"))  # nothing half-written left behind
    assert len(list((tmp_path / "landing").rglob("orders.csv"))) == 1  # only the first run's file

    monkeypatch.undo()  # disk fixed: the next run picks the row up
    [retry] = extract(fake_db.fetch, ["orders"], tmp_path / "landing", wm, True, log)
    assert retry.rows == 1 and [r["order_id"] for r in rows_in(retry.path)] == ["101"]


def test_no_new_data(tmp_path, fake_db, log):
    wm = tmp_path / "watermarks.json"
    extract(fake_db.fetch, ["events"], tmp_path / "landing", wm, True, log)
    before = wm.read_text()
    batches = sorted((tmp_path / "landing" / "events").rglob("batch_id=*"))

    [result] = extract(fake_db.fetch, ["events"], tmp_path / "landing", wm, True, log)
    assert (result.mode, result.rows, result.status, result.path) == ("incremental", 0, "OK", None)
    assert wm.read_text() == before
    assert sorted((tmp_path / "landing" / "events").rglob("batch_id=*")) == batches  # no empty batch folder


def test_full_load_ignores_the_watermark(tmp_path, fake_db, log):
    wm = tmp_path / "watermarks.json"
    extract(fake_db.fetch, ["payments"], tmp_path / "landing", wm, True, log)
    [result] = extract(fake_db.fetch, ["payments"], tmp_path / "landing", wm, False, log)
    assert result.mode == "full" and result.rows == 1 and fake_db.calls[-1] == ("payments", None)


def test_each_dataset_has_its_own_watermark(tmp_path, fake_db, log):
    wm = tmp_path / "watermarks.json"
    extract(fake_db.fetch, ["customers", "events"], tmp_path / "landing", wm, True, log)
    fake_db.rows["events"].append(dict(fake_db.rows["events"][0], event_id="pv-9", updated_at=T0 + timedelta(days=3)))
    results = {r.dataset: r for r in extract(fake_db.fetch, ["customers", "events"], tmp_path / "landing", wm, True, log)}
    assert results["customers"].rows == 0 and results["events"].rows == 1
    assert marks(wm)["customers"]["last_updated_at"] == "2026-12-20T10:01:00.123456Z"
    assert marks(wm)["events"]["last_updated_at"] == "2026-12-23T10:00:00.123456Z"
