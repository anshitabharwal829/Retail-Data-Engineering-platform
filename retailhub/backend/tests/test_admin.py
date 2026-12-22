"""Admin panel: catalogue, customers, coupons, analytics and exports (phase A6)."""

import csv
import io

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Category, InventoryLog, Notification, Product, User
from tests.conftest import run
from tests.test_checkout import add, sign_up, stock
from tests.test_engagement import admin, deliver
from tests.test_order_flow import buy, move, shop  # noqa: F401 (fixture)

API = "/api/v1"


def category_id(client, slug):
    async def go():
        async with SessionLocal() as s:
            return await s.scalar(select(Category.id).where(Category.slug == slug))
    return run(client, go)


def new_product(client, headers, **overrides):
    body = {
        "sku": "LAMP-1", "name": "Desk Lamp", "category_id": category_id(client, "toys"),
        "brand": "Glow", "base_price": "899.00", "tags": ["lamp", "Desk"],
        "variants": [
            {"sku": "LAMP-1-W", "name": "White", "attributes": {"colour": "White"}, "initial_stock": 7},
            {"sku": "LAMP-1-B", "name": "Black", "attributes": {"colour": "Black"}, "price_override": "949.00"},
        ],
    } | overrides
    return client.post(f"{API}/admin/products", json=body, headers=headers)


def editable(product):
    keys = ("name", "category_id", "brand", "short_description", "description", "base_price", "sale_price",
            "sale_start", "sale_end", "weight_grams", "tags", "is_featured", "is_active")
    return {k: product[k] for k in keys}


# ---------- access ----------


def test_admin_routes_need_the_admin_role(client, shop):
    customer = sign_up(client)
    for path in ("/admin/products", "/admin/customers", "/admin/coupons", "/admin/dashboard/stats", "/admin/analytics", "/admin/export"):
        assert client.get(f"{API}{path}", headers=customer).status_code == 403, path
        assert client.get(f"{API}{path}").status_code == 401, path


# ---------- products ----------


def test_create_edit_and_restock_a_product(client, shop):
    store = admin(client)
    response = new_product(client, store)
    assert response.status_code == 201, response.text
    product = response.json()
    assert product["slug"] == "desk-lamp" and product["tags"] == ["lamp", "desk"]
    assert [(v["sku"], v["price"], v["stock"]) for v in product["variants"]] == [
        ("LAMP-1-W", "899.00", 7), ("LAMP-1-B", "949.00", 0),
    ]
    assert len(product["images"]) == 1 and product["images"][0]["is_primary"]
    assert new_product(client, store).status_code == 409  # SKU taken

    # It is in the storefront straight away
    assert client.get(f"{API}/products/desk-lamp").status_code == 200

    # Edit: the slug stays, so old links keep working
    body = editable(product) | {"name": "Reading Lamp", "sale_price": "799.00"}
    edited = client.put(f"{API}/admin/products/{product['id']}", json=body, headers=store).json()
    assert (edited["name"], edited["slug"], edited["current_price"]) == ("Reading Lamp", "desk-lamp", "799.00")

    # A sale price that is not lower is refused
    bad = client.put(f"{API}/admin/products/{product['id']}", json=body | {"sale_price": "999.00"}, headers=store)
    assert bad.status_code == 422

    # Stock changes go through inventory_logs
    black = product["variants"][1]["id"]
    r = client.post(f"{API}/admin/variants/{black}/stock", json={"change": 12, "change_type": "restock", "notes": "New batch"}, headers=store)
    assert r.status_code == 200 and {v["sku"]: v["stock"] for v in r.json()["variants"]}["LAMP-1-B"] == 12
    r = client.post(f"{API}/admin/variants/{black}/stock", json={"change": -20}, headers=store)
    assert r.status_code == 409  # cannot go below zero
    assert stock(client, black) == 12

    logs = client.get(f"{API}/admin/products/{product['id']}/inventory-logs", headers=store).json()
    assert [(l["variant_sku"], l["change_type"], l["quantity_change"], l["new_quantity"]) for l in logs][:1] == [
        ("LAMP-1-B", "restock", 12, 12),
    ]
    assert {l["change_type"] for l in logs} == {"restock"}  # the initial 7 is a restock too

    # Variants: add one, rename one; images: add and make primary
    r = client.post(f"{API}/admin/products/{product['id']}/variants", json={"sku": "LAMP-1-R", "name": "Red", "initial_stock": 2}, headers=store)
    assert r.status_code == 201, r.text
    r = client.patch(f"{API}/admin/variants/{black}", json={"name": "Matte black", "clear_price_override": True}, headers=store)
    assert {v["sku"]: v["price"] for v in r.json()["variants"]}["LAMP-1-B"] == "799.00"  # back to the sale price
    images = client.post(f"{API}/admin/products/{product['id']}/images", json={"url": "/static/lamp-2.svg"}, headers=store).json()["images"]
    r = client.post(f"{API}/admin/products/{product['id']}/images/{images[-1]['id']}/primary", headers=store)
    assert [(i["id"], i["is_primary"]) for i in r.json()["images"]][0] == (images[-1]["id"], True)  # primary first

    rows = client.get(f"{API}/admin/products", params={"q": "lamp"}, headers=store).json()
    assert rows["total"] == 1 and rows["items"][0]["total_stock"] == 21 and rows["items"][0]["variant_count"] == 3


def test_price_drop_tells_wishlisters(client, shop):
    customer = sign_up(client)
    assert client.post(f"{API}/me/wishlist", json={"variant_id": shop["B1"]}, headers=customer).status_code == 201
    store = admin(client)
    product = client.get(f"{API}/admin/products", params={"q": "novel"}, headers=store).json()["items"][0]
    full = client.get(f"{API}/admin/products/{product['id']}", headers=store).json()
    client.put(f"{API}/admin/products/{product['id']}", json=editable(full) | {"sale_price": "250.00"}, headers=store)

    async def notices():
        async with SessionLocal() as s:
            return list(await s.scalars(select(Notification.title).where(Notification.type == "price_drop")))
    assert len(run(client, notices)) == 1


def test_csv_export_import_round_trip(client, shop):
    store = admin(client)
    exported = client.get(f"{API}/admin/products/export", headers=store)
    assert exported.status_code == 200 and exported.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(exported.text)))
    assert {r["variant_sku"] for r in rows} == {"B1-1", "T1-1"}

    # Change a price and the stock, and add a new product
    for row in rows:
        if row["variant_sku"] == "B1-1":
            row["base_price"], row["stock"] = "350.00", "9"
    rows.append(rows[0] | {"product_sku": "B2", "product_name": "Second Novel", "variant_sku": "B2-1", "stock": "4", "category_slug": "books-fiction"})
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    body = out.getvalue()
    upload = {"Content-Type": "text/csv"} | store

    dry = client.post(f"{API}/admin/import/products", params={"dry_run": True}, content=body, headers=upload).json()
    assert dry["errors"] == [] and dry["products_created"] == 1 and dry["products_updated"] >= 1
    assert stock(client, shop["B1"]) == 5  # nothing written on a dry run

    real = client.post(f"{API}/admin/import/products", content=body, headers=upload).json()
    assert real["errors"] == [] and real["dry_run"] is False
    assert stock(client, shop["B1"]) == 9
    assert client.get(f"{API}/products/b1").json()["regular_price"] == "350.00"
    assert client.get(f"{API}/products/second-novel").status_code == 200

    async def adjustments():
        async with SessionLocal() as s:
            return await s.scalar(select(func.count()).select_from(InventoryLog).where(InventoryLog.change_type == "adjustment"))
    assert run(client, adjustments) == 1  # B1 5 → 9; T1 unchanged

    # Errors are reported by line and nothing is saved
    broken = body.replace("books-fiction", "no-such-category", 1).replace("350.00", "abc", 1)
    report = client.post(f"{API}/admin/import/products", content=broken, headers=upload).json()
    assert report["errors"] and all(e.startswith("Line ") for e in report["errors"])
    assert client.get(f"{API}/products/b1").json()["regular_price"] == "350.00"


# ---------- customers ----------


def test_customer_list_detail_and_deactivate(client, shop):
    customer = sign_up(client)
    number = deliver(client, shop, customer)
    store = admin(client)

    listing = client.get(f"{API}/admin/customers", params={"q": "buyer"}, headers=store).json()
    assert listing["total"] == 1
    row = listing["items"][0]
    assert (row["orders"], row["total_spent"]) == (1, "349.00")

    detail = client.get(f"{API}/admin/customers/{row['id']}", headers=store).json()
    assert detail["orders_list"][0]["order_number"] == number
    kinds = {a["kind"] for a in detail["activity"]}
    assert {"registered", "order", "status"} <= kinds

    r = client.patch(f"{API}/admin/customers/{row['id']}", json={"is_active": False}, headers=store)
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert client.get(f"{API}/me", headers=customer).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "buyer@example.com", "password": "long-password-1"}).status_code == 401

    # An admin cannot switch themselves off
    async def admin_id():
        async with SessionLocal() as s:
            return await s.scalar(select(User.id).where(User.email == "admin@example.com"))
    store = admin(client)
    assert client.patch(f"{API}/admin/customers/{run(client, admin_id)}", json={"is_active": False}, headers=store).status_code == 404  # only customers are managed here


# ---------- coupons ----------


def test_coupon_management_and_usage(client, shop):
    customer = sign_up(client)
    buy(client, shop, customer, coupon="BOOKS20")
    store = admin(client)

    coupons = {c["code"]: c for c in client.get(f"{API}/admin/coupons", headers=store).json()}
    assert coupons["BOOKS20"]["orders"] == 1 and coupons["BOOKS20"]["discount_given"] == "120.00"
    assert coupons["OLD"]["status"] == "expired" and coupons["ONCE"]["status"] == "active"

    body = {"code": "diwali10", "discount_type": "percentage", "discount_value": "10.00", "max_discount_amount": "200.00"}
    created = client.post(f"{API}/admin/coupons", json=body, headers=store)
    assert created.status_code == 201 and created.json()["code"] == "DIWALI10"
    assert client.post(f"{API}/admin/coupons", json=body, headers=store).status_code == 409
    assert client.post(f"{API}/admin/coupons", json=body | {"code": "X200", "discount_value": "150"}, headers=store).status_code == 422

    fields = {k: v for k, v in body.items() if k != "code"} | {"is_active": False}
    edited = client.put(f"{API}/admin/coupons/{created.json()['id']}", json=fields, headers=store).json()
    assert edited["status"] == "inactive"
    assert client.post(f"{API}/cart/apply-coupon", json={"code": "DIWALI10"}, headers=customer).status_code != 200


# ---------- dashboard, analytics, exports ----------


def test_dashboard_and_analytics_numbers(client, shop):
    customer = sign_up(client)
    deliver(client, shop, customer)  # ₹349 = ₹300 + ₹49 shipping
    buy(client, shop, customer, sku="T1", qty=1, method="cod")  # ₹1,200, free shipping
    cancelled = buy(client, shop, customer, qty=1)
    store = admin(client)
    move(client, store, cancelled, "cancelled")

    stats = client.get(f"{API}/admin/dashboard/stats", headers=store).json()
    assert stats["today"]["orders"] == 3
    assert stats["today"]["revenue"] == "1549.00"  # cancelled orders are not revenue
    assert stats["today"]["new_customers"] == 1  # customers only: the admin is not counted
    assert len(stats["revenue_by_day"]) == 30 and stats["revenue_by_day"][-1]["revenue"] == "1549.00"
    assert {s["status"]: s["count"] for s in stats["status_counts"] if s["count"]} == {"delivered": 1, "confirmed": 1, "cancelled": 1}
    assert stats["top_products"][0]["name"] == "Board Game"
    assert [l["sku"] for l in stats["low_stock"]] == ["T1-1", "B1-1"]  # emptiest first
    assert len(stats["recent_orders"]) == 3

    data = client.get(f"{API}/admin/analytics", headers=store).json()
    assert data["totals"]["revenue"] == "1549.00"
    assert {c["slug"]: c["revenue"] for c in data["sales_by_category"]} == {"books": "300.00", "toys": "1200.00"}
    assert [m for m in data["sales_by_payment_method"] if m["orders"]] == [{"method": "cod", "orders": 2, "revenue": "1549.00"}]
    assert data["cart_outcomes"]["converted"] >= 1

    assert client.get(f"{API}/admin/analytics", params={"date_from": "2026-12-10", "date_to": "2026-12-01"}, headers=store).status_code == 422
    assert client.get(f"{API}/admin/analytics", params={"date_from": "2024-01-01", "date_to": "2026-12-01"}, headers=store).status_code == 422
    assert client.get(f"{API}/admin/analytics/sales_by_payment_method", headers=store).status_code == 200


def test_table_export(client, shop):
    sign_up(client)
    store = admin(client)
    tables = {t["name"]: t for t in client.get(f"{API}/admin/export", headers=store).json()}
    assert "users" in tables and "alembic_version" not in tables
    assert "password_hash" not in tables["users"]["columns"]

    r = client.get(f"{API}/admin/export/users", headers=store)
    assert r.status_code == 200 and 'filename="users.csv"' in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert {row["email"] for row in rows} == {"buyer@example.com", "admin@example.com", "seller@example.com"}
    assert "password_hash" not in rows[0]

    # A range in the past has no rows, but still has the header
    old = client.get(f"{API}/admin/export/users", params={"date_from": "2020-01-01", "date_to": "2020-01-31"}, headers=store)
    assert old.text.strip() == ",".join(tables["users"]["columns"])

    assert client.get(f"{API}/admin/export/nope", headers=store).status_code == 404
    assert client.get(f"{API}/admin/export/categories", params={"date_from": "2026-01-01", "date_field": "updated_at"}, headers=store).status_code == 200


def test_open_carts_left_for_a_day_count_as_abandoned(client, shop):
    from datetime import timedelta

    from sqlalchemy import update

    from app.models import Cart, CartItem
    from app.services.pricing import utc_now

    buy(client, shop, sign_up(client), qty=1)  # one converted cart
    client.cookies.clear()
    add(client, shop["T1"])  # a guest cart, still open
    store = admin(client)
    outcomes = lambda: client.get(f"{API}/admin/analytics", headers=store).json()["cart_outcomes"]  # noqa: E731
    assert (outcomes()["active"], outcomes()["abandoned"], outcomes()["converted"]) == (1, 0, 1)

    async def age(hours):
        async with SessionLocal() as s:
            then = utc_now() - timedelta(hours=hours)
            await s.execute(update(Cart).where(Cart.status == "active").values(updated_at=then))
            await s.execute(update(CartItem).values(updated_at=then))
            await s.commit()
    run(client, age, 25)
    body = outcomes()
    assert (body["active"], body["abandoned"], body["abandonment_rate"]) == (0, 1, 50.0)
