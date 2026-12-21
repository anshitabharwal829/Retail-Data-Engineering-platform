import json
import random
import re

import pytest

from datasets.generate_data import GenConfig, generate, write_all
from webshop.app import create_app


@pytest.fixture()
def shop(tmp_path):
    write_all(generate(GenConfig(customers=20, products=30, orders=50, seed=3)), tmp_path / "d")
    app = create_app({
        "PRODUCTS_FILE": str(tmp_path / "d/products/products.json"),
        "INVENTORY_FILE": str(tmp_path / "d/inventory/inventory.csv"),
        "EVENTS_FILE": str(tmp_path / "events.jsonl"),
        "SQLITE_PATH": str(tmp_path / "shop.db"),
        "PAYMENT_FAIL_RATE": 0.0, "SECRET_KEY": "test", "TESTING": True})
    return app, tmp_path


def token(client, path="/"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf" value="(\w+)"', html).group(1)


def first_in_stock(app):
    cat = app.extensions["shop"]["catalog"]
    return next(p for p in cat.products if (cat.stock_for(p["product_id"]) or 0) >= 3)


def test_pages_render(shop):
    app, _ = shop
    c = app.test_client()
    assert c.get("/").status_code == 200
    assert c.get("/?q=a&category=Books&sort=price_asc&page=1").status_code == 200
    assert c.get("/product/999999").status_code == 404
    assert c.get("/cart").status_code == 200


def test_csrf_enforced(shop):
    app, _ = shop
    assert app.test_client().post("/cart/add", data={"product_id": 1}).status_code == 400


def test_full_purchase_flow(shop):
    app, tmp = shop
    c = app.test_client()
    p = first_in_stock(app)
    t = token(c)
    r = c.post("/cart/add", data={"csrf": t, "product_id": p["product_id"], "quantity": 2})
    assert r.status_code == 302
    assert p["product_name"] in c.get("/cart").get_data(as_text=True)
    bad = c.post("/checkout", data={"csrf": t, "name": "A", "email": "nope", "city": "", "method": "X"})
    assert bad.status_code == 400
    ok = c.post("/checkout", data={"csrf": t, "name": "Test User", "email": "t@example.com",
                                   "city": "delhi", "method": "UPI"})
    assert ok.status_code == 302
    page = c.get("/confirmation").get_data(as_text=True)
    assert "confirmed" in page and "1000001" in page
    rows = app.extensions["shop"]["store"].orders_for([1000001])
    assert rows == [(1000001, p["product_id"], 2, round(p["price"] * 2, 2), "PLACED")]
    assert "Your cart is empty" in c.get("/cart").get_data(as_text=True)
    ev = [json.loads(line) for line in (tmp / "events.jsonl").read_text().splitlines()]
    assert {"page_view", "add_to_cart", "purchase"} <= {e["event_type"] for e in ev}
    assert set(ev[0]) == {"event_id", "user_id", "event_type", "product_id", "event_timestamp"}


def test_failed_payment_keeps_cart_and_cancels(shop):
    app, _ = shop
    app.config["TESTING"] = True
    store = app.extensions["shop"]["store"]
    p = first_in_stock(app)
    res = store.place_order("U", "u@example.com", "Pune", [(p, 1)], "CARD", fail_rate=1.0, rng=random.Random(1))
    assert not res["paid"]
    assert store.orders_for(res["order_ids"])[0][4] == "CANCELLED"


def test_order_ids_increment_and_customer_reused(shop):
    app, _ = shop
    s = app.extensions["shop"]["store"]
    p = first_in_stock(app)
    a = s.place_order("U", "u@example.com", "Pune", [(p, 1), (p, 2)], "CARD", 0.0)
    b = s.place_order("U", "u@example.com", "Pune", [(p, 1)], "CARD", 0.0)
    assert a["order_ids"] == [1000001, 1000002] and b["order_ids"] == [1000003]
    assert a["customer_id"] == b["customer_id"] >= 100001


def test_quantity_and_stock_limits(shop):
    app, _ = shop
    c = app.test_client()
    p = first_in_stock(app)
    t = token(c)
    c.post("/cart/add", data={"csrf": t, "product_id": p["product_id"], "quantity": 99})
    assert "Your cart is empty" in c.get("/cart").get_data(as_text=True)


def test_session_secret_is_stable_and_required_in_production(tmp_path, monkeypatch):
    from ingestion.common import ConfigError
    from webshop.app import _secret_key
    monkeypatch.delenv("WEB_SECRET_KEY", raising=False)
    monkeypatch.setenv("WEB_SECRET_FILE", str(tmp_path / "k"))
    first = _secret_key()
    assert len(first) == 64 and _secret_key() == first  # same value after a "restart"
    monkeypatch.setenv("SITE_ENV", "production")
    with pytest.raises(ConfigError):
        _secret_key()
    monkeypatch.setenv("WEB_SECRET_KEY", "x" * 40)
    assert _secret_key() == "x" * 40


def test_secure_cookie_in_production(tmp_path, monkeypatch, shop):
    monkeypatch.setenv("SITE_ENV", "production")
    monkeypatch.setenv("WEB_SECRET_KEY", "y" * 40)
    app, d = shop
    from webshop.app import create_app as mk
    prod = mk({"PRODUCTS_FILE": str(d / "d/products/products.json"),
               "INVENTORY_FILE": str(d / "d/inventory/inventory.csv"),
               "EVENTS_FILE": str(d / "e.jsonl"), "SQLITE_PATH": str(d / "p.db"), "TESTING": True})
    assert prod.config["SESSION_COOKIE_SECURE"] is True
