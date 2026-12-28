import csv
import json

from app.database import SessionLocal
from scripts.export_data import DATASETS, event_type, export, page_url
from scripts.verify_exports import verify
from tests.conftest import run
from tests.test_checkout import sign_up
from tests.test_order_flow import buy, make_admin, move, shop  # noqa: F401  (shop is a fixture)

API = "/api/v1"
SID = "session-export-1"


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_export_writes_six_consistent_files(client, shop, tmp_path):
    buyer = sign_up(client, "buyer@example.com")
    first = buy(client, shop, buyer, sku="B1", qty=2)
    buy(client, shop, buyer, sku="B1", qty=1)
    admin = make_admin(client)
    for status in ("processing", "shipped"):
        assert move(client, admin, first, status).status_code == 200
    client.post(f"{API}/events/pageview", json={"session_id": SID, "page_type": "product", "page_identifier": "b1"}, headers=buyer)
    for page in ("home", "cart"):
        client.post(f"{API}/events/pageview", json={"session_id": SID, "page_type": page})

    counts = run(client, export, SessionLocal, list(DATASETS), tmp_path)
    assert counts["orders"] == 2 and counts["payments"] == 2 and counts["events"] == 3

    customers = read_csv(tmp_path / "customers.csv")
    assert [c["email"] for c in customers] == ["buyer@example.com"]  # the admin is not a customer
    assert "password_hash" not in customers[0] and "password" not in (tmp_path / "customers.csv").read_text()
    assert customers[0]["city"]  # from the saved address

    orders = read_csv(tmp_path / "orders.csv")
    shipped = next(o for o in orders if o["order_number"] == first)
    assert (shipped["order_status"], shipped["source_status"], shipped["line_no"]) == ("SHIPPED", "shipped", "1")
    assert shipped["order_timestamp"].endswith("Z") and "T" in shipped["order_timestamp"]

    payments = read_csv(tmp_path / "payments.csv")
    assert {p["payment_method"] for p in payments} == {"COD"}
    assert {p["payment_status"] for p in payments} == {"PENDING"}

    products = json.loads((tmp_path / "products.json").read_text())
    assert isinstance(products[0]["price"], float)

    events = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text().splitlines()]
    product_view = next(e for e in events if e["event_type"] == "product_view")
    assert product_view["product_id"] == next(p["product_id"] for p in products if p["slug"] == "b1")
    assert product_view["page_url"] == "/product/b1"

    report, ok = verify(tmp_path)
    assert ok, report


def test_empty_tables_still_write_files(client, tmp_path, capsys):
    counts = run(client, export, SessionLocal, ["customers", "products", "events"], tmp_path)
    assert counts == {"customers": 0, "products": 0, "events": 0}
    assert (tmp_path / "customers.csv").read_text().startswith("customer_id,customer_name,")
    assert json.loads((tmp_path / "products.json").read_text()) == []
    assert (tmp_path / "events.jsonl").read_text() == ""
    assert "WARNING: 0 rows exported for events" in capsys.readouterr().out


def test_event_types_and_urls():
    assert event_type("checkout", "address") == "checkout_start"
    assert event_type("checkout", "payment") == "checkout_payment"
    assert event_type("cart", None) == "cart_view"
    assert event_type("category", "books") == "page_view"
    assert page_url("search", "red shoes") == "/search?q=red%20shoes"
    assert page_url("other", "account/orders") == "/account/orders"
    assert page_url("other", None) is None
