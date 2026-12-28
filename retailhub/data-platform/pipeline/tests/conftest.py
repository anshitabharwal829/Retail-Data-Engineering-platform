"""Shared fixtures: rows shaped like the database returns them, and a fake database."""

import os
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from pipeline.common.config import load_settings
from pipeline.common.logging_utils import JobLogger

T0 = datetime(2026, 12, 20, 10, 0, 0, 123456)  # naive UTC, as MySQL DATETIME(6) comes back


def raw_rows(start: datetime = T0) -> dict[str, list[dict[str, Any]]]:
    """Two or three rows per dataset, with the columns the export queries return."""
    t = [start + timedelta(minutes=i) for i in range(4)]
    return {
        "customers": [
            {"customer_id": 1, "first_name": "Asha", "last_name": "Rao", "email": "asha.rao@gmail.com", "phone": "9876543210",
             "city": "Pune", "state": "Maharashtra", "pincode": "411001", "role": "customer", "is_active": 1,
             "created_at": t[0], "updated_at": t[1]},
            {"customer_id": 2, "first_name": "Vikram", "last_name": None, "email": "vikram@gmai.com", "phone": None,
             "city": None, "state": None, "pincode": None, "role": "customer", "is_active": 0, "created_at": t[0], "updated_at": t[0]},
        ],
        "products": [
            {"product_id": 10, "product_name": "Yoga Mat", "slug": "yoga-mat", "sku": "RH-0010", "brand": "FitDesi", "description": None,
             "category_id": 3, "category_name": "Fitness", "parent_category_name": "Sports", "base_price": Decimal("799.00"),
             "sale_price": None, "sale_start": None, "sale_end": None, "is_active": 1, "stock_quantity": Decimal("12"),
             "variant_count": Decimal("2"), "created_at": t[0], "updated_at": t[2]},
        ],
        "orders": [
            {"order_id": 100, "line_no": 1, "order_number": "RH-20261220-0001", "customer_id": 1, "product_id": 10, "variant_id": 20,
             "sku": "RH-0010-01", "quantity": 2, "unit_price": Decimal("799.00"), "discount_per_unit": Decimal("0.00"),
             "line_total": Decimal("1598.00"), "status": "processing", "shipping_city": "Pune", "order_timestamp": t[1], "updated_at": t[2]},
            {"order_id": 100, "line_no": 2, "order_number": "RH-20261220-0001", "customer_id": 1, "product_id": 10, "variant_id": 21,
             "sku": "RH-0010-02", "quantity": 1, "unit_price": Decimal("799.00"), "discount_per_unit": Decimal("0.00"),
             "line_total": Decimal("799.00"), "status": "processing", "shipping_city": "Pune", "order_timestamp": t[1], "updated_at": t[2]},
        ],
        "payments": [
            {"order_id": 100, "order_number": "RH-20261220-0001", "payment_method": "upi", "payment_status": "paid",
             "total_amount": Decimal("2397.00"), "created_at": t[1], "updated_at": t[2]},
        ],
        "inventory": [
            {"product_id": 10, "variant_id": 20, "sku": "RH-0010-01", "stock_quantity": 5, "low_stock_threshold": 2, "is_active": 1, "updated_at": t[2]},
            {"product_id": 10, "variant_id": 21, "sku": "RH-0010-02", "stock_quantity": 7, "low_stock_threshold": 2, "is_active": 1, "updated_at": t[2]},
        ],
        "events": [
            {"event_id": "pv-1", "user_id": None, "session_id": "s1", "page_type": "home", "page_identifier": None, "product_id": None,
             "search_query": None, "results_count": None, "device_type": "mobile", "browser": "Chrome", "utm_source": "newsletter",
             "duration_seconds": 4, "event_timestamp": t[0], "updated_at": t[0]},
            {"event_id": "pv-2", "user_id": 1, "session_id": "s1", "page_type": "product", "page_identifier": "yoga-mat", "product_id": 10,
             "search_query": None, "results_count": None, "device_type": "mobile", "browser": "Chrome", "utm_source": None,
             "duration_seconds": None, "event_timestamp": t[1], "updated_at": t[1]},
            {"event_id": "sr-1", "user_id": 1, "session_id": "s1", "page_type": "search", "page_identifier": None, "product_id": 10,
             "search_query": "yoga mat", "results_count": 3, "device_type": None, "browser": None, "utm_source": None,
             "duration_seconds": None, "event_timestamp": t[3], "updated_at": t[3]},
        ],
    }


class FakeDatabase:
    """Stands in for MySQL: returns its rows, filtered by the watermark like the real query."""

    def __init__(self, rows: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.rows = rows if rows is not None else raw_rows()
        self.calls: list[tuple[str, datetime | None]] = []

    def fetch(self, name: str, watermark: datetime | None) -> Iterator[dict[str, Any]]:
        self.calls.append((name, watermark))
        for row in self.rows[name]:
            if watermark is None or row["updated_at"] > watermark:
                yield dict(row)


@pytest.fixture(autouse=True)
def scratch_data_dir(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test away from the real data/ (its logs, lake and watermarks).

    A job run through its CLI writes logs under DATA_DIR. In the container that is the mounted
    ./data, which the test user may not be able to write to (on CI it belongs to another user).
    A test that needs its own DATA_DIR still sets it with monkeypatch.setenv.
    """
    monkeypatch.setenv("DATA_DIR", str(tmp_path_factory.mktemp("data")))
    for name in ("LOGS_DIR", "RAW_DIR", "SOURCE_DIR", "WATERMARK_FILE"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def log() -> JobLogger:
    return JobLogger("test")


@pytest.fixture
def no_sleep() -> list[float]:
    """Pass .append as `sleep` to record the backoff waits without waiting."""
    return []


@pytest.fixture(scope="session")
def reader_engine():
    """The real database as the read-only pipeline user. Skipped when there is none (unit-only CI),
    unless PIPELINE_REQUIRE_DB=1, which turns a missing database into a failure."""
    settings = load_settings()
    if not settings.db_password:
        if os.environ.get("PIPELINE_REQUIRE_DB") == "1":
            pytest.fail("PIPELINE_DB_PASSWORD is not set")
        pytest.skip("no database settings (PIPELINE_DB_PASSWORD)")
    engine = create_engine(settings.database_url, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError as error:
        if os.environ.get("PIPELINE_REQUIRE_DB") == "1":
            raise
        pytest.skip(f"database not reachable: {error.orig}")
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def spark() -> Iterator[Any]:
    """One local Spark session for all the cleaning tests (starting one takes a few seconds)."""
    if not (os.environ.get("JAVA_HOME") or shutil.which("java")):
        pytest.skip("Spark needs Java (8, 11 or 17)")
    from pipeline.common.spark import get_spark

    session = get_spark("RetailHub-Tests", driver_memory="1g")
    yield session
    session.stop()


@dataclass(frozen=True)
class TinyLake:
    lake: Path
    report: Any  # the RunReport of the run that built it


@pytest.fixture(scope="session")
def tiny_lake(tmp_path_factory: pytest.TempPathFactory) -> TinyLake:
    """lake_fixtures.tiny_export, ingested and run through the whole pipeline once (B9, B10).

    Tests read it; a test that changes a lake copies it first (shutil.copytree).
    """
    from pipeline.ingestion.file_ingestion import ingest
    from pipeline.runner import run_pipeline
    from pipeline.tests.lake_fixtures import tiny_export

    root = tmp_path_factory.mktemp("tiny")
    lake = root / "data" / "lake"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATA_DIR", str(root / "data"))
        log = JobLogger("test", log_dir=root / "logs")
        ingest(tiny_export(root / "exports"), lake / "raw", ["customers", "products", "orders", "payments", "inventory", "events"], log)
        log.close()
        report = run_pipeline(lake / "raw", lake, out=lambda _: None)
    assert report.status == "SUCCESS", report.error
    return TinyLake(lake, report)
