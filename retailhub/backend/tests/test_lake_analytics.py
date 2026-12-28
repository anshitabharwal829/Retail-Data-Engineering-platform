"""The data platform's API (phase B12): Gold Parquet read with DuckDB, admin only, cached."""

import json
from pathlib import Path

import duckdb
import pytest

from app.main import app
from app.services.lake import LakeReader, TTLCache, get_lake
from tests.test_checkout import sign_up
from tests.test_engagement import admin

API = "/api/v1/analytics"

GOLD = {  # dataset folder -> (partition folder, rows as SQL)
    "daily-sales": ("year=2026/month=11", """
        SELECT * FROM (VALUES (DATE '2026-11-06', 1000.50::DECIMAL(22,2), 2, 3, 500.25::DECIMAL(22,2)),
                              (DATE '2026-11-07', 247936.60::DECIMAL(22,2), 165, 285, 1502.65::DECIMAL(22,2)))
        t(sale_date, total_revenue, total_orders, total_items_sold, avg_order_value)"""),
    "monthly-sales": ("sale_year=2026", """
        SELECT * FROM (VALUES (10, 7122504.40::DECIMAL(22,2), 4066, 7613, 1751.72::DECIMAL(22,2), NULL::DOUBLE),
                              (11, 8461310.54::DECIMAL(22,2), 5159, 9546, 1640.11::DECIMAL(22,2), 18.8))
        t(sale_month, total_revenue, total_orders, total_items_sold, avg_order_value, revenue_growth_pct)"""),
    "product-performance": ("batch_id=b1", """
        SELECT * FROM (VALUES (1, 'Tea', 'Beverages', 800.00::DECIMAL(22,2), 8, 5), (2, 'Mug', 'Kitchen', 900.00::DECIMAL(22,2), 2, 2),
                              (3, 'Lamp', 'Home', 100.00::DECIMAL(22,2), 1, 1))
        t(product_id, product_name, category, total_revenue, total_quantity_sold, order_count)"""),
    "customer-analysis": ("batch_id=b1", """
        SELECT * FROM (VALUES (1, 'Asha Rao', 'Pune', 850.00::DECIMAL(22,2), 3, 283.33::DECIMAL(22,2), DATE '2026-11-01'),
                              (2, 'Ravi Iyer', 'Mumbai', 450.00::DECIMAL(22,2), 2, 225.00::DECIMAL(22,2), DATE '2026-11-20'))
        t(customer_id, customer_name, city, total_revenue, order_count, avg_order_value, last_order_date)"""),
    "payment-method-summary": ("batch_id=b1", """
        SELECT * FROM (VALUES ('UPI', 4, 3, 0, 0.75, 1100.00::DECIMAL(22,2)), ('CARD', 2, 1, 1, 0.5, 200.00::DECIMAL(22,2)),
                              ('COD', 2, 0, 2, 0.0, 800.00::DECIMAL(22,2)))
        t(payment_method, total_count, successful_count, failed_count, success_rate, total_amount)"""),
    "low-stock-alerts": ("batch_id=b1", """
        SELECT * FROM (VALUES (2, 2, 'RH-2-01', 'Mug', 'Kitchen', 'WH-001', 10, 'LOW'),
                              (1, 1, 'RH-1-01', 'Tea', 'Beverages', 'WH-001', 0, 'OUT_OF_STOCK'))
        t(product_id, variant_id, sku, product_name, category, warehouse_id, stock_quantity, alert_level)"""),
}
RUN = {
    "run_id": "20261228-104959-e0c16514", "status": "SUCCESS", "mode": "incremental", "from_stage": "cleaning",
    "started_at": "2026-12-28T10:49:59Z", "finished_at": "2026-12-28T10:51:43Z", "duration_seconds": 104.15,
    "total_revenue": "21256110.52", "error": None,
    "stages": [
        {"stage": "cleaning", "status": "SUCCESS", "duration_seconds": 50,
         "datasets": {"orders": {"input": 100, "valid": 95, "rejected": 3, "duplicates": 2}, "payments": {"input": 10, "valid": 10, "rejected": 0, "duplicates": 0}},
         "checks": [{"name": "unique_business_keys", "severity": "error", "passed": True}]},
        {"stage": "aggregation", "status": "SUCCESS", "duration_seconds": 20, "datasets": {"daily_sales": {"output": 91}},
         "checks": [{"name": "daily_sales_has_no_gaps", "severity": "warning", "passed": False},
                    {"name": "no_negative_revenue", "severity": "error", "passed": True}]},
    ],
}


def build_lake(root: Path) -> Path:
    for folder, (partition, rows) in GOLD.items():
        target = root / "analytics" / folder / partition
        target.mkdir(parents=True)
        duckdb.sql(f"COPY ({rows}) TO '{target}/part-0.parquet' (FORMAT parquet)")
    logs = root / "logs"
    logs.mkdir()
    (logs / "latest_run.json").write_text(json.dumps(RUN))
    failed = {**RUN, "run_id": "20261227-090000-aaaa0000", "status": "FAILED", "error": "transformation failed in job transformation"}
    (logs / "audit.jsonl").write_text(json.dumps(failed) + "\n" + json.dumps(RUN) + "\n")
    manifest = root / "processed" / "orders" / "batch_id=b1" / "_manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"reconciliation": {"input_rows": 100, "valid_rows": 95, "rejected_rows": 3, "duplicates_removed": 2},
                                    "rule_counts": {"R07": 1, "R02": 2}}))
    return root


@pytest.fixture
def lake(tmp_path):
    reader = LakeReader(build_lake(tmp_path / "lake"), TTLCache(300))
    app.dependency_overrides[get_lake] = lambda: reader
    yield reader
    app.dependency_overrides.pop(get_lake, None)


@pytest.fixture
def empty_lake(tmp_path):
    reader = LakeReader(tmp_path / "nothing-here", TTLCache(300))
    app.dependency_overrides[get_lake] = lambda: reader
    yield reader
    app.dependency_overrides.pop(get_lake, None)


ENDPOINTS = ["/revenue/daily", "/revenue/monthly", "/products/top", "/customers/top", "/payments/summary", "/inventory/alerts",
             "/pipeline/status", "/pipeline/runs", "/pipeline/rejections"]


@pytest.mark.parametrize("path", ENDPOINTS)
def test_only_admins_see_the_data_platform(client, lake, path):
    assert client.get(API + path).status_code == 401
    assert client.get(API + path, headers=sign_up(client, "shopper@example.com")).status_code == 403
    assert client.get(API + path, headers=admin(client)).status_code == 200


def test_daily_and_monthly_revenue(client, lake):
    headers = admin(client)
    daily = client.get(f"{API}/revenue/daily", headers=headers)
    # default: the 30 days up to the newest day in the data
    assert daily.json() == [{"date": "2026-11-06", "revenue": 1000.5, "orders": 2, "items": 3, "avg_order_value": 500.25},
                            {"date": "2026-11-07", "revenue": 247936.6, "orders": 165, "items": 285, "avg_order_value": 1502.65}]
    one = client.get(f"{API}/revenue/daily", params={"start_date": "2026-11-07", "end_date": "2026-11-07"}, headers=headers)
    assert [d["date"] for d in one.json()] == ["2026-11-07"]
    assert [d["date"] for d in client.get(f"{API}/revenue/daily", params={"days": 1}, headers=headers).json()] == ["2026-11-07"]
    assert client.get(f"{API}/revenue/daily", params={"start_date": "2026-11-08", "end_date": "2026-11-07"}, headers=headers).status_code == 422
    monthly = client.get(f"{API}/revenue/monthly", headers=headers).json()
    assert [(m["year"], m["month"], m["revenue"], m["orders"], m["growth_pct"]) for m in monthly] == [
        (2026, 10, 7122504.4, 4066, None), (2026, 11, 8461310.54, 5159, 18.8)]


def test_top_products_customers_payments_and_alerts(client, lake):
    headers = admin(client)
    by_revenue = client.get(f"{API}/products/top", params={"limit": 2}, headers=headers).json()
    assert [(p["product_name"], p["revenue"], p["quantity"]) for p in by_revenue] == [("Mug", 900.0, 2), ("Tea", 800.0, 8)]
    by_quantity = client.get(f"{API}/products/top", params={"by": "quantity"}, headers=headers).json()
    assert [p["product_name"] for p in by_quantity] == ["Tea", "Mug", "Lamp"]
    assert client.get(f"{API}/products/top", params={"by": "price"}, headers=headers).status_code == 422
    customers = client.get(f"{API}/customers/top", headers=headers).json()
    assert [(c["customer_name"], c["city"], c["total_spend"], c["order_count"]) for c in customers] == [
        ("Asha Rao", "Pune", 850.0, 3), ("Ravi Iyer", "Mumbai", 450.0, 2)]
    assert "email" not in customers[0]
    payments = client.get(f"{API}/payments/summary", headers=headers).json()
    assert (payments["total"], payments["successful"], payments["failed"], payments["success_rate"]) == (8, 4, 3, 0.5)
    assert [(m["method"], m["failure_rate"]) for m in payments["by_method"]] == [("UPI", 0.0), ("CARD", 0.5), ("COD", 1.0)]
    alerts = client.get(f"{API}/inventory/alerts", headers=headers).json()
    assert [(a["product_name"], a["stock_quantity"], a["alert_level"]) for a in alerts] == [("Tea", 0, "OUT_OF_STOCK"), ("Mug", 10, "LOW")]


def test_pipeline_status_runs_and_rejections(client, lake):
    headers = admin(client)
    status = client.get(f"{API}/pipeline/status", headers=headers).json()
    assert status == {"available": True, "run_id": "20261228-104959-e0c16514", "status": "SUCCESS", "mode": "incremental",
                      "from_stage": "cleaning", "started_at": "2026-12-28T10:49:59Z", "finished_at": "2026-12-28T10:51:43Z",
                      "duration": 104.15, "revenue": 21256110.52, "records_processed": 110, "rejected": 3, "duplicates": 2,
                      "checks_passed": 2, "checks_total": 3, "warnings": ["daily_sales_has_no_gaps"], "error": None}
    runs = client.get(f"{API}/pipeline/runs", headers=headers).json()
    assert [(r["run_id"], r["status"]) for r in runs] == [("20261228-104959-e0c16514", "SUCCESS"), ("20261227-090000-aaaa0000", "FAILED")]
    assert runs[1]["error"].startswith("transformation failed") and [s["stage"] for s in runs[0]["stages"]] == ["cleaning", "aggregation"]
    assert runs[0]["stages"][1]["checks_passed"] == 1 and runs[0]["stages"][0]["datasets"]["orders"]["rejected"] == 3
    assert len(client.get(f"{API}/pipeline/runs", params={"limit": 1}, headers=headers).json()) == 1
    [orders] = client.get(f"{API}/pipeline/rejections", headers=headers).json()
    assert orders == {"dataset": "orders", "input": 100, "valid": 95, "rejected": 3, "duplicates": 2, "by_rule": {"R02": 2, "R07": 1}}


def test_an_empty_lake_gives_empty_answers_not_errors(client, empty_lake):
    headers = admin(client)
    for path in ENDPOINTS:
        response = client.get(API + path, headers=headers)
        assert response.status_code == 200, path
        body = response.json()
        if path == "/pipeline/status":
            assert body["available"] is False and "has not run" in body["message"]
        elif path == "/payments/summary":
            assert (body["total"], body["success_rate"], body["by_method"]) == (0, None, [])
        else:
            assert body == [], path
    response = client.get(f"{API}/revenue/monthly", headers=headers)
    assert response.headers["X-Lake-Available"] == "false" and "run the pipeline" in response.headers["X-Lake-Status"]


def test_answers_are_cached_until_the_ttl_passes(client, lake):
    headers = admin(client)
    clock = [0.0]
    lake.cache.clock = lambda: clock[0]
    client.get(f"{API}/revenue/monthly", headers=headers)
    client.get(f"{API}/revenue/monthly", headers=headers)
    assert lake.queries == 1  # the second call came from the cache
    clock[0] = 299.0
    client.get(f"{API}/revenue/monthly", headers=headers)
    assert lake.queries == 1
    clock[0] = 301.0  # five minutes later: asked again
    client.get(f"{API}/revenue/monthly", headers=headers)
    assert lake.queries == 2
    client.get(f"{API}/products/top", headers=headers)
    assert lake.queries == 3  # another question is another query


def test_the_ttl_cache_on_its_own():
    clock = [0.0]
    cache = TTLCache(10, clock=lambda: clock[0])
    calls = []
    assert cache.get("k", lambda: calls.append(1) or "a") == "a"
    assert cache.get("k", lambda: calls.append(1) or "b") == "a"
    clock[0] = 11
    assert cache.get("k", lambda: calls.append(1) or "c") == "c" and len(calls) == 2
    cache.clear()
    assert cache.get("k", lambda: "d") == "d"
