from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import analytics
from backend.main import create_app
from datasets.generate_data import GenConfig, generate, write_all

CUSTOMERS = [{"customer_id": str(i), "country": c} for i, c in [(1, "India"), (2, "India"), (3, "Germany")]]
PRODUCTS = [{"product_id": "10", "category": "Books"}, {"product_id": "11", "category": "Toys"}]


def order(oid, cid=1, pid=10, qty=1, amt="100", status="DELIVERED", ts="2025-02-10 10:00:00"):
    return {"order_id": str(oid), "customer_id": str(cid), "product_id": str(pid), "quantity": str(qty),
            "order_amount": amt, "order_status": status, "order_timestamp": ts}


def test_revenue_rules_and_quality_counts():
    rows = [
        order(1),                                   # valid
        order(1, amt="999"),                        # duplicate id -> first kept
        order(2, status="CANCELLED"),               # not revenue
        order(3, status="RETURNED"),                # not revenue
        order(4, amt=""),                           # NULL amount
        order(5, amt="-5"),                         # negative amount
        order(6, ts="not-a-date"),                  # bad timestamp
        order(7, cid=9_000_001),                    # orphan customer
        order(8, pid=9_000_001),                    # orphan product
        order(9, qty=0),                            # bad quantity
        order(10, status="shipped", qty=2, amt="50.5", cid=3, pid=11),  # valid, case-insensitive
    ]
    valid, q = analytics.prepare_orders(CUSTOMERS, PRODUCTS, rows)
    assert {o.order_id for o in valid} == {1, 10}
    assert sum(o.amount for o in valid) == 150.5
    assert q["duplicate_order_id"] == 1 and q["not_revenue_status"] == 2
    assert q["bad_amount"] == 2 and q["bad_timestamp"] == 1
    assert q["orphan_customer"] == 1 and q["orphan_product"] == 1 and q["bad_quantity"] == 1


def test_dashboard_math_prior_year_and_filters():
    rows = [order(1, ts="2024-03-01 00:00:00", amt="100"),
            order(2, ts="2025-01-05 00:00:00", amt="150", qty=3),
            order(3, ts="2025-05-05 00:00:00", amt="50", cid=3, pid=11),
            order(4, ts="2025-11-05 00:00:00", amt="100", cid=2)]
    valid, _ = analytics.prepare_orders(CUSTOMERS, PRODUCTS, rows)
    d = analytics.build_dashboard(valid, 2025, None)
    sales = d["kpis"][0]
    assert sales["value"] == 300 and sales["prior"] == 100 and sales["delta"] == 200
    assert d["kpis"][1]["value"] == 5 and d["kpis"][2]["value"] == 3
    assert d["kpis"][3]["value"] == 100
    assert [m["sales"] for m in d["months"]][:1] == [150] and len(d["months"]) == 12
    assert {q["name"]: q["value"] for q in d["quarters"]} == {"Q1": 150, "Q2": 50, "Q3": 0, "Q4": 100}
    assert d["countries"][0] == {"country": "India", "sales": 250, "share": pytest.approx(250 / 300 * 100)}
    de = analytics.build_dashboard(valid, 2025, "Germany")
    assert de["kpis"][0]["value"] == 50 and de["kpis"][0]["prior"] is None and de["kpis"][0]["delta"] is None
    assert analytics.build_dashboard(valid, 2030, None)["empty"] is True


@pytest.fixture()
def client(tmp_path: Path):
    write_all(generate(GenConfig(customers=200, products=40, orders=1500, seed=5)), tmp_path)
    return TestClient(create_app(tmp_path))


def test_api_filters_and_dashboard(client):
    f = client.get("/api/filters").json()
    assert f["years"] == [2024, 2025, 2026] and "India" in f["countries"]
    r = client.get("/api/dashboard", params={"year": 2025})
    assert r.status_code == 200
    body = r.json()
    assert [k["key"] for k in body["kpis"]] == ["sales", "quantity", "orders", "aov"]
    assert len(body["months"]) == 12 and len(body["countries"]) <= 5
    assert body["quality"]["valid_orders"] > 0
    india = client.get("/api/dashboard", params={"year": 2025, "country": "India"}).json()
    assert india["countries"][0]["share"] == 100


def test_api_errors(client):
    assert client.get("/api/dashboard", params={"year": 2010}).status_code == 404
    assert client.get("/api/dashboard", params={"year": 2025, "country": "Atlantis"}).status_code == 404
    assert client.get("/api/dashboard").status_code == 422
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["datasets_ok"] is True and h["missing"] == []


def test_ready_is_503_when_datasets_missing(tmp_path):
    c = TestClient(create_app(tmp_path))
    assert c.get("/api/ready").status_code == 503
    h = c.get("/api/health")  # liveness stays 200 but reports degraded
    assert h.status_code == 200 and h.json()["status"] == "degraded" and h.json()["missing"]


def test_security_headers_and_request_id(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "script-src 'self';" in r.headers["content-security-policy"]
    assert len(r.headers["x-request-id"]) == 12
    assert "strict-transport-security" not in r.headers  # dev: no HSTS over plain http


def test_docs_get_relaxed_csp_and_hsts_in_production(client, monkeypatch):
    assert "cdn.jsdelivr.net" in client.get("/docs").headers["content-security-policy"]
    monkeypatch.setenv("SITE_ENV", "production")
    c = TestClient(create_app(Path(".")))
    assert "max-age=" in c.get("/api/health").headers["strict-transport-security"]


def test_api_missing_data_is_503(tmp_path):
    assert TestClient(create_app(tmp_path)).get("/api/filters").status_code == 503
