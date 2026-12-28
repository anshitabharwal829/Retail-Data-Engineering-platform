import csv
import json

import httpx
import pymysql
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError, ProgrammingError

from pipeline.common.retry import call_with_retry, is_transient, retry
from pipeline.ingestion.mysql_extractor import NAMES, database_fetch, extract, make_engine, query_for
from pipeline.tests.conftest import FakeDatabase


def mysql_error(code: int, message: str = "error") -> OperationalError:
    return OperationalError("SELECT ...", {}, pymysql.err.OperationalError(code, message))


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_all_six_datasets(tmp_path, fake_db, log):
    results = extract(fake_db.fetch, NAMES, tmp_path / "landing", tmp_path / "watermarks.json", False, log)
    assert {r.dataset: r.rows for r in results} == {"customers": 2, "products": 1, "orders": 2, "payments": 1, "inventory": 2, "events": 3}
    files = {r.dataset: r.path for r in results if r.path is not None}

    customers = read_csv(files["customers"])
    assert customers[0]["email"] == "asha.rao@example.com"  # R11: a real provider becomes example.com
    assert customers[1]["email"] == "vikram@gmai.com"  # a typo domain stays for the pipeline to find
    assert customers[0]["updated_at"] == "2026-12-20T10:01:00.123456Z"
    orders = read_csv(files["orders"])
    assert [(o["line_no"], o["order_status"], o["source_status"], o["line_total"]) for o in orders] == [
        ("1", "PLACED", "processing", "1598.00"), ("2", "PLACED", "processing", "799.00")]
    payment = read_csv(files["payments"])[0]
    assert (payment["payment_id"], payment["payment_method"], payment["payment_status"]) == ("PAY-0000100", "UPI", "SUCCESS")
    assert json.loads(files["products"].read_text())[0]["price"] == 799.0
    events = [json.loads(line) for line in files["events"].read_text().splitlines()]
    assert [e["event_type"] for e in events] == ["page_view", "product_view", "search"]

    marks = json.loads((tmp_path / "watermarks.json").read_text())
    assert set(marks) == set(NAMES)
    manifest = json.loads((files["orders"].parent / "_manifest.json").read_text())
    assert manifest["rows"] == 2 and manifest["mode"] == "full" and manifest["source"] == "mysql"


def test_transient_error_is_retried(tmp_path, fake_db, log, no_sleep):
    calls = {"n": 0}

    def flaky(name, watermark):
        calls["n"] += 1
        if calls["n"] == 1:
            yield fake_db.rows[name][0] | {}  # a row arrives, then the connection drops mid-stream
            raise mysql_error(2013, "Lost connection to MySQL server during query")
        yield from fake_db.fetch(name, watermark)

    [result] = extract(flaky, ["inventory"], tmp_path / "landing", tmp_path / "wm.json", False, log, sleep=no_sleep.append)
    assert result.status == "OK" and result.rows == 2  # the whole dataset again, not 1 + 2
    assert calls["n"] == 2 and no_sleep == [1.0]
    assert not list((tmp_path / "landing").rglob("*.partial"))


def test_permanent_error_is_not_retried(tmp_path, log, no_sleep):
    calls = {"n": 0}

    def missing_table(name, watermark):
        calls["n"] += 1
        raise ProgrammingError("SELECT ...", {}, pymysql.err.ProgrammingError(1146, "Table 'retailhub.orders' doesn't exist"))
        yield  # a generator, like the real fetch

    [result] = extract(missing_table, ["orders"], tmp_path / "landing", tmp_path / "wm.json", False, log, sleep=no_sleep.append)
    assert result.status == "ERROR" and calls["n"] == 1 and no_sleep == []
    assert not (tmp_path / "wm.json").exists()
    assert not (tmp_path / "landing" / "orders").exists() or not list((tmp_path / "landing" / "orders").rglob("*.csv"))


def test_backoff_gives_up_after_three_retries(no_sleep):
    calls = {"n": 0}

    def always_down():
        calls["n"] += 1
        raise mysql_error(2003, "Can't connect to MySQL server")

    with pytest.raises(OperationalError):
        call_with_retry(always_down, sleep=no_sleep.append)
    assert calls["n"] == 4 and no_sleep == [1.0, 2.0, 4.0]


def test_retry_decorator_and_what_counts_as_transient(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr("pipeline.common.retry.time.sleep", waits.append)
    attempts = {"n": 0}

    @retry()
    def deadlocked_once():
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise mysql_error(1213, "Deadlock found")
        return "done"

    assert deadlocked_once() == "done" and waits == [1.0]

    def http_error(status):
        request = httpx.Request("GET", "http://shop/api")
        return httpx.HTTPStatusError("x", request=request, response=httpx.Response(status, request=request))

    assert is_transient(mysql_error(1205)) and is_transient(mysql_error(2006))
    assert not is_transient(mysql_error(1045, "Access denied"))
    assert is_transient(http_error(503)) and is_transient(http_error(429)) and not is_transient(http_error(404))
    assert is_transient(httpx.ConnectTimeout("slow")) and is_transient(TimeoutError())
    assert not is_transient(ValueError("bad data"))


def test_incremental_query_wraps_the_export_query():
    sql, params = query_for("orders", None)
    assert "WHERE src.updated_at" not in sql and params == {}
    from datetime import datetime

    sql, params = query_for("orders", datetime(2026, 12, 21))
    assert sql.startswith("SELECT * FROM (") and "WHERE src.updated_at > :watermark ORDER BY order_id, line_no" in sql
    assert params == {"watermark": datetime(2026, 12, 21)}


# --- against the real database, as the read-only user --------------------------------------


def test_reader_cannot_write(reader_engine):
    with reader_engine.connect() as connection, pytest.raises(DBAPIError) as caught:
        connection.execute(text("INSERT INTO site_settings (`key`, value) VALUES ('pipeline-was-here', '1')"))
    assert caught.value.orig is not None and caught.value.orig.args[0] == 1142  # INSERT command denied to user


def test_reader_sessions_are_read_only_too():
    from pipeline.common.config import load_settings

    settings = load_settings()
    if not settings.db_password:
        pytest.skip("no database settings")
    engine = make_engine(settings)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT @@session.transaction_read_only")).scalar() == 1
    except OperationalError as error:
        pytest.skip(f"database not reachable: {error.orig}")
    finally:
        engine.dispose()


def test_extract_from_the_database(reader_engine, tmp_path, log):
    with reader_engine.connect() as connection:
        variants = connection.execute(text("SELECT COUNT(*) FROM product_variants")).scalar()
    [result] = extract(database_fetch(reader_engine), ["inventory"], tmp_path / "landing", tmp_path / "wm.json", False, log)
    assert result.status in ("OK", "WARN") and result.rows == variants

    # Nothing is newer than the newest row: an incremental run finds nothing and moves nothing
    marks_before = (tmp_path / "wm.json").read_text()
    [again] = extract(database_fetch(reader_engine), ["inventory"], tmp_path / "landing", tmp_path / "wm.json", True, log)
    if variants:
        assert again.mode == "incremental" and again.rows == 0
        assert (tmp_path / "wm.json").read_text() == marks_before


def test_fake_database_is_honest(fake_db):
    """The fake filters like the real query does, so the incremental tests mean something."""
    newest = max(r["updated_at"] for r in fake_db.rows["events"])
    assert list(FakeDatabase().fetch("events", newest)) == []
