from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app.database import SessionLocal
from app.models import (
    Category,
    ChangeType,
    InventoryLog,
    Product,
    ProductImage,
    ProductVariant,
    ReferenceType,
    User,
)
from app.services import search
from app.services.inventory import InsufficientStock, adjust_stock
from app.services.pricing import utc_now
from tests.conftest import run

API = "/api/v1"


async def _make_catalog():
    now = utc_now()
    async with SessionLocal() as s:
        seller = User(email="s@example.com", password_hash="x", first_name="S", last_name="S", role="seller")
        s.add(seller)
        await s.flush()
        electronics = Category(name="Electronics", slug="electronics", display_order=0)
        books = Category(name="Books", slug="books", display_order=1)
        hidden = Category(name="Hidden", slug="hidden", is_active=False)
        s.add_all([electronics, books, hidden])
        await s.flush()
        audio = Category(name="Audio", slug="electronics-audio", parent_id=electronics.id)
        s.add(audio)
        await s.flush()

        def make(sku, name, category, price, brand, stock=(20,), **extra):
            p = Product(
                seller_id=seller.id, category_id=category.id, sku=sku, name=name,
                slug=name.lower().replace(" ", "-"), base_price=Decimal(price), brand=brand,
                description="<b>bold</b>", **extra,
            )
            s.add(p)
            return p, stock

        made = [
            make("P1", "Phone Basic", electronics, "10000", "Voltix", stock=(0, 5, 50)),
            make("P2", "Earbuds Pro", audio, "3000", "Sonora", sale_price=Decimal("1500")),
            make("P3", "Speaker Max", audio, "2000", "Sonora", stock=(0,)),
            make("P4", "Old Sale Radio", audio, "1000", "Taal", sale_price=Decimal("500"),
                 sale_start=now - timedelta(days=30), sale_end=now - timedelta(days=1)),
            make("P5", "Future Sale Lamp", electronics, "4000", "Voltix", sale_price=Decimal("100"),
                 sale_start=now + timedelta(days=1)),
            make("P6", "Novel One", books, "300", None),
            make("P7", "Retired Phone", electronics, "9000", "Voltix", is_active=False),
            make("P8", "Secret Book", hidden, "100", None),
        ]
        await s.flush()
        for product, stock in made:
            s.add(ProductImage(product_id=product.id, image_url=f"/img/{product.sku}.svg", is_primary=True))
            for n, qty in enumerate(stock, 1):
                v = ProductVariant(
                    product_id=product.id, sku=f"{product.sku}-{n}", name=f"V{n}",
                    attributes={"size": str(n)} if len(stock) > 1 else {},
                    price_override=Decimal("12000") if product.sku == "P1" and n == 3 else None,
                )
                s.add(v)
                await s.flush()
                if qty:
                    await adjust_stock(s, v.id, qty, ChangeType.RESTOCK, ReferenceType.SYSTEM)
        await s.commit()


@pytest.fixture
def catalog(client):
    run(client, _make_catalog)


def names(response):
    return [item["name"] for item in response.json()["items"]]


def test_category_tree_hides_inactive(client, catalog):
    tree = client.get(f"{API}/categories").json()
    assert [c["slug"] for c in tree] == ["electronics", "books"]
    assert [c["slug"] for c in tree[0]["children"]] == ["electronics-audio"]


def test_category_filter_includes_subcategories_and_skips_inactive(client, catalog):
    found = set(names(client.get(f"{API}/products?category=electronics")))
    assert found == {"Phone Basic", "Earbuds Pro", "Speaker Max", "Old Sale Radio", "Future Sale Lamp"}
    assert "Secret Book" not in names(client.get(f"{API}/products"))
    assert client.get(f"{API}/products?category=hidden").status_code == 404


def test_prices_follow_the_sale_window(client, catalog):
    items = {i["name"]: i for i in client.get(f"{API}/products").json()["items"]}
    assert items["Earbuds Pro"]["price"] == "1500.00"
    assert items["Earbuds Pro"]["discount_percent"] == 50
    assert items["Old Sale Radio"]["price"] == "1000.00"  # sale ended
    assert items["Future Sale Lamp"]["price"] == "4000.00"  # sale not started
    on_sale = names(client.get(f"{API}/products?on_sale=true"))
    assert on_sale == ["Earbuds Pro"]


def test_price_filter_uses_the_current_price(client, catalog):
    found = names(client.get(f"{API}/products?min_price=1000&max_price=2000"))
    assert set(found) == {"Earbuds Pro", "Speaker Max", "Old Sale Radio"}


def test_brand_filter_keeps_all_brand_counts(client, catalog):
    body = client.get(f"{API}/products?category=electronics&brand=Sonora").json()
    assert {i["name"] for i in body["items"]} == {"Earbuds Pro", "Speaker Max"}
    assert {b["value"]: b["count"] for b in body["brands"]} == {"Sonora": 2, "Taal": 1, "Voltix": 2}


def test_in_stock_filter(client, catalog):
    found = names(client.get(f"{API}/products?in_stock=true&category=electronics-audio"))
    assert set(found) == {"Earbuds Pro", "Old Sale Radio"}


@pytest.mark.parametrize("sort", ["newest", "price_asc", "price_desc"])
def test_cursor_pages_cover_everything_once(client, catalog, sort):
    everything = names(client.get(f"{API}/products?sort={sort}&limit=60"))
    seen, cursor = [], None
    while True:
        url = f"{API}/products?sort={sort}&limit=2" + (f"&cursor={cursor}" if cursor else "")
        body = client.get(url).json()
        seen += [i["name"] for i in body["items"]]
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert seen == everything
    assert len(seen) == len(set(seen)) == 6
    if sort != "newest":
        prices = [Decimal(i["price"]) for i in client.get(f"{API}/products?sort={sort}").json()["items"]]
        assert prices == sorted(prices, reverse=sort == "price_desc")


def test_bad_cursor(client, catalog):
    assert client.get(f"{API}/products?cursor=not-a-cursor").status_code == 400


def test_product_detail(client, catalog):
    body = client.get(f"{API}/products/phone-basic").json()
    assert [b["slug"] for b in body["breadcrumbs"]] == ["electronics"]
    statuses = [(v["stock_status"], v["stock_left"], v["price"]) for v in body["variants"]]
    assert statuses == [
        ("out_of_stock", None, "10000.00"),
        ("low_stock", 5, "10000.00"),
        ("in_stock", None, "12000.00"),
    ]
    assert body["in_stock"] is True
    assert body["description"] == "<b>bold</b>"  # stored as text; React escapes it


def test_unavailable_products_are_hidden(client, catalog):
    assert client.get(f"{API}/products/retired-phone").status_code == 404
    assert client.get(f"{API}/products/secret-book").status_code == 404
    assert client.get(f"{API}/products/nope").status_code == 404


def test_related_products(client, catalog):
    related = [i["name"] for i in client.get(f"{API}/products/earbuds-pro/related").json()]
    assert related[0] == "Old Sale Radio"  # in-stock products first
    assert set(related) == {"Speaker Max", "Old Sale Radio"}


def test_adjust_stock_logs_and_refuses_to_go_negative(client, catalog):
    async def check():
        async with SessionLocal() as s:
            variant_id = await s.scalar(select(ProductVariant.id).where(ProductVariant.sku == "P6-1"))
            log = await adjust_stock(s, variant_id, -5, ChangeType.SALE, ReferenceType.ORDER, "RH-1")
            assert (log.previous_quantity, log.new_quantity) == (20, 15)
            with pytest.raises(InsufficientStock):
                await adjust_stock(s, variant_id, -16, ChangeType.SALE, ReferenceType.ORDER)
            await s.commit()
            logs = (await s.scalars(select(InventoryLog).where(InventoryLog.variant_id == variant_id))).all()
            assert [entry.quantity_change for entry in logs] == [20, -5]

    run(client, check)


def test_database_rejects_negative_stock(client, catalog):
    async def check():
        async with SessionLocal() as s:
            with pytest.raises(DBAPIError):
                await s.execute(text("UPDATE product_variants SET stock_quantity = -1"))

    run(client, check)


def test_placeholder_image(client, catalog):
    response = client.get(f"{API}/images/placeholder/P1/1.svg")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert client.get(f"{API}/images/placeholder/NOPE/1.svg").status_code == 404


async def _reindex():
    async with SessionLocal() as s:
        return await search.reindex(s)


def test_search_with_typos_filters_and_live_prices(client, catalog):
    assert run(client, _reindex) == 6  # inactive product and category left out
    assert names(client.get(f"{API}/search?q=earbuds")) == ["Earbuds Pro"]
    assert "Speaker Max" in names(client.get(f"{API}/search?q=speeker"))  # typo

    body = client.get(f"{API}/search?q=&category=electronics-audio&brand=Sonora").json()
    assert {i["name"] for i in body["items"]} == {"Earbuds Pro", "Speaker Max"}
    assert {c["value"] for c in body["categories"]} == {"electronics", "electronics-audio"}
    assert names(client.get(f"{API}/search?q=&in_stock=true&category=electronics-audio&sort=price_asc")) == [
        "Old Sale Radio", "Earbuds Pro"
    ]
    assert client.get(f'{API}/search?q=x&brand=" OR brand = "Voltix').status_code == 200

    async def change_price():
        async with SessionLocal() as s:
            await s.execute(update(Product).where(Product.sku == "P6").values(base_price=Decimal("350")))
            await s.commit()

    run(client, change_price)  # not reindexed: price must still come from MySQL
    assert client.get(f"{API}/search?q=novel").json()["items"][0]["price"] == "350.00"
