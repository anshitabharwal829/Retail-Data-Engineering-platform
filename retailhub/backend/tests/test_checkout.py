import asyncio
from datetime import timedelta
from decimal import Decimal
from itertools import count

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import SessionLocal
from app.main import app
from app.models import (
    Cart,
    CartStatus,
    Category,
    ChangeType,
    Coupon,
    DiscountType,
    InventoryLog,
    Order,
    OrderStatus,
    PaymentMethod,
    Product,
    ProductVariant,
    ReferenceType,
    User,
    Wallet,
)
from app.services.inventory import adjust_stock
from app.services.orders import CheckoutError, CheckoutRequest, place_order
from app.services.pricing import utc_now
from tests.conftest import run

API = "/api/v1"
ADDRESS = {
    "full_name": "Asha Rao", "phone": "+91 98765 43210", "address_line_1": "12 MG Road",
    "city": "Bengaluru", "state": "Karnataka", "pincode": "560001",
}
keys = count(1)


async def _seed():
    """Books > Fiction: a ₹300 novel (stock 5). Toys: a ₹1,200 game (stock 1). Coupons."""
    async with SessionLocal() as s:
        seller = User(email="seller@example.com", password_hash="x", first_name="S", last_name="S", role="seller")
        books, toys = Category(name="Books", slug="books"), Category(name="Toys", slug="toys")
        s.add_all([seller, books, toys])
        await s.flush()
        fiction = Category(name="Fiction", slug="books-fiction", parent_id=books.id)
        s.add(fiction)
        await s.flush()
        ids = {}
        for sku, name, category, price, stock in [
            ("B1", "Novel", fiction, "300.00", 5),
            ("T1", "Board Game", toys, "1200.00", 1),
        ]:
            p = Product(seller_id=seller.id, category_id=category.id, sku=sku, name=name, slug=sku.lower(), base_price=Decimal(price))
            s.add(p)
            await s.flush()
            v = ProductVariant(product_id=p.id, sku=f"{sku}-1", name="Standard", attributes={})
            s.add(v)
            await s.flush()
            await adjust_stock(s, v.id, stock, ChangeType.RESTOCK, ReferenceType.SYSTEM)
            ids[sku] = v.id
        now = utc_now()
        s.add_all([
            Coupon(code="BOOKS20", discount_type=DiscountType.PERCENTAGE, discount_value=Decimal(20), applicable_categories=[books.id]),
            Coupon(code="ONCE", discount_type=DiscountType.FIXED, discount_value=Decimal(50), per_user_limit=1),
            Coupon(code="LAST", discount_type=DiscountType.FIXED, discount_value=Decimal(10), usage_limit=1),
            Coupon(code="BIG", discount_type=DiscountType.FIXED, discount_value=Decimal(100), min_order_amount=Decimal(999)),
            Coupon(code="OLD", discount_type=DiscountType.FIXED, discount_value=Decimal(10), valid_until=now - timedelta(days=1)),
        ])
        await s.commit()
        return ids


@pytest.fixture
def shop(client):
    return run(client, _seed)


def sign_up(client, email="buyer@example.com"):
    r = client.post(f"{API}/auth/register", json={"email": email, "password": "long-password-1", "first_name": "B", "last_name": "U"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def add(client, variant_id, quantity=1, headers=None):
    return client.post(f"{API}/cart/items", json={"variant_id": variant_id, "quantity": quantity}, headers=headers or {})


def address(client, headers):
    return client.post(f"{API}/me/addresses", json=ADDRESS, headers=headers).json()["id"]


def checkout(client, headers, address_id, method="cod", total=None, key=None, **extra):
    total = total or client.get(f"{API}/cart", headers=headers).json()["totals"]["total"]
    body = {"shipping_address_id": address_id, "payment_method": method, "expected_total": total, **extra}
    return client.post(f"{API}/orders", json=body, headers=headers | {"Idempotency-Key": key or f"key-{next(keys):08d}"})


def stock(client, variant_id):
    async def read():
        async with SessionLocal() as s:
            return (await s.get(ProductVariant, variant_id)).stock_quantity
    return run(client, read)


# ---------- cart ----------


def test_guest_cart_lives_in_a_cookie(client, shop):
    cart = add(client, shop["B1"], 2).json()
    assert cart["item_count"] == 2 and cart["totals"]["subtotal"] == "600.00"
    assert "cart_session" in client.cookies
    assert client.get(f"{API}/cart").json()["item_count"] == 2
    other = TestClient(app)  # another browser has its own (empty) cart
    assert other.get(f"{API}/cart").json()["item_count"] == 0


def test_stock_and_quantity_limits(client, shop):
    assert add(client, shop["T1"], 2).status_code == 409
    assert add(client, shop["T1"], 1).status_code == 201
    response = add(client, shop["T1"], 1)
    assert response.status_code == 409 and response.json()["available"] == 0
    item = client.get(f"{API}/cart").json()["items"][0]
    assert client.patch(f"{API}/cart/items/{item['id']}", json={"quantity": 11}).status_code == 422
    assert add(client, 999999).status_code == 404


def test_update_and_remove(client, shop):
    item = add(client, shop["B1"]).json()["items"][0]
    assert client.patch(f"{API}/cart/items/{item['id']}", json={"quantity": 3}).json()["item_count"] == 3
    assert client.delete(f"{API}/cart/items/{item['id']}").json()["item_count"] == 0
    assert client.delete(f"{API}/cart/items/{item['id']}").status_code == 404


def test_guest_cart_merges_into_account_at_login(client, shop):
    headers = sign_up(client)
    add(client, shop["B1"], 4, headers)  # account cart: 4 novels
    client.cookies.clear()
    add(client, shop["B1"], 3)  # guest cart: 3 more (only 5 exist)
    add(client, shop["T1"], 1)
    merged = client.get(f"{API}/cart", headers=headers).json()
    assert {i["product_name"]: i["quantity"] for i in merged["items"]} == {"Novel": 5, "Board Game": 1}
    assert "cart_session" not in client.cookies

    async def statuses():
        async with SessionLocal() as s:
            return sorted((await s.scalars(select(Cart.status))).all())
    assert run(client, statuses) == [CartStatus.ACTIVE, CartStatus.MERGED]


def test_cart_flags_items_that_went_out_of_stock(client, shop):
    add(client, shop["B1"], 3)

    async def sell_out():
        async with SessionLocal() as s:
            await adjust_stock(s, shop["B1"], -4, ChangeType.ADJUSTMENT, ReferenceType.MANUAL)
            await s.commit()
    run(client, sell_out)
    cart = client.get(f"{API}/cart").json()
    assert "Only 1 left" in cart["items"][0]["problem"] and cart["can_checkout"] is False


# ---------- coupons ----------


def test_category_coupon(client, shop):
    add(client, shop["B1"], 2)
    add(client, shop["T1"], 1)
    cart = client.post(f"{API}/cart/apply-coupon", json={"code": "books20"}).json()
    assert cart["coupon_code"] == "BOOKS20"
    assert cart["totals"]["discount"] == "120.00"  # 20% of the books only
    assert cart["totals"]["total"] == "1680.00"
    assert client.delete(f"{API}/cart/remove-coupon").json()["totals"]["discount"] == "0.00"


@pytest.mark.parametrize("code,status,message", [
    ("NOPE", 404, "does not exist"),
    ("OLD", 422, "expired"),
    ("BIG", 422, "more to use"),
])
def test_bad_coupons_are_refused(client, shop, code, status, message):
    add(client, shop["B1"])
    response = client.post(f"{API}/cart/apply-coupon", json={"code": code})
    assert response.status_code == status and message in response.json()["detail"]
    assert client.get(f"{API}/cart").json()["coupon_code"] is None


def test_per_user_and_global_coupon_limits(client, shop):
    headers = sign_up(client)
    home = address(client, headers)
    for code in ("ONCE", "LAST"):
        add(client, shop["B1"], 1, headers)
        client.post(f"{API}/cart/apply-coupon", json={"code": code}, headers=headers)
        assert checkout(client, headers, home).status_code == 201
        add(client, shop["B1"], 1, headers)
        refused = client.post(f"{API}/cart/apply-coupon", json={"code": code}, headers=headers)
        assert refused.status_code == 422, code
        client.delete(f"{API}/cart/items/{client.get(f'{API}/cart', headers=headers).json()['items'][0]['id']}", headers=headers)


# ---------- checkout ----------


def test_cash_on_delivery_order(client, shop):
    headers = sign_up(client)
    home = address(client, headers)
    add(client, shop["B1"], 2, headers)
    client.post(f"{API}/cart/apply-coupon", json={"code": "BOOKS20"}, headers=headers)
    response = checkout(client, headers, home)
    assert response.status_code == 201
    order = response.json()
    assert order["order_number"].startswith("RH-") and order["order_number"].endswith("-0001")
    assert (order["status"], order["payment_status"]) == ("confirmed", "pending")
    # ₹480 after the coupon is under ₹499, so shipping is charged
    assert (order["subtotal"], order["discount_amount"], order["shipping_amount"], order["total_amount"]) == ("600.00", "120.00", "49.00", "529.00")
    assert order["items"][0]["line_total"] == "480.00" and order["coupon_code"] == "BOOKS20"
    assert [(h["from_status"], h["to_status"]) for h in order["history"]] == [(None, "pending"), ("pending", "confirmed")]
    assert order["shipping_address"]["phone"] == "9876543210"
    assert stock(client, shop["B1"]) == 3
    assert client.get(f"{API}/cart", headers=headers).json()["item_count"] == 0

    async def logs():
        async with SessionLocal() as s:
            return (await s.scalars(select(InventoryLog).where(InventoryLog.change_type == ChangeType.SALE))).all()
    (log,) = run(client, logs)
    assert (log.quantity_change, log.reference_id) == (-2, order["order_number"])

    listed = client.get(f"{API}/orders", headers=headers).json()
    assert listed["total"] == 1 and listed["items"][0]["item_count"] == 2


def test_card_declined_gives_everything_back(client, shop):
    headers = sign_up(client)
    home = address(client, headers)
    add(client, shop["B1"], 2, headers)
    client.post(f"{API}/cart/apply-coupon", json={"code": "BOOKS20"}, headers=headers)
    order = checkout(client, headers, home, "card_mock", card_number="4000 0000 0000 0002").json()
    assert (order["status"], order["payment_status"], order["cancel_reason"]) == ("cancelled", "failed", "payment failed")
    assert stock(client, shop["B1"]) == 5
    cart = client.get(f"{API}/cart", headers=headers).json()
    assert cart["item_count"] == 2 and cart["coupon_code"] == "BOOKS20"

    async def used():
        async with SessionLocal() as s:
            return await s.scalar(select(Coupon.used_count).where(Coupon.code == "BOOKS20"))
    assert run(client, used) == 0
    paid = checkout(client, headers, home, "card_mock", card_number="4111-1111-1111-1111").json()
    assert (paid["status"], paid["payment_status"]) == ("confirmed", "paid")


def test_invalid_card_number_is_rejected_before_anything_happens(client, shop):
    headers = sign_up(client)
    home = address(client, headers)
    add(client, shop["B1"], 1, headers)
    assert checkout(client, headers, home, "card_mock", card_number="1234").status_code == 422
    assert stock(client, shop["B1"]) == 5


def test_upi_payment(client, shop):
    headers = sign_up(client)
    home = address(client, headers)
    add(client, shop["T1"], 1, headers)
    order = checkout(client, headers, home, "upi").json()
    assert (order["status"], order["payment_status"]) == ("confirmed", "paid")
    assert order["history"][-1]["notes"] == "UPI payment approved"


def test_wallet_payment(client, shop):
    headers = sign_up(client)
    home = address(client, headers)
    add(client, shop["T1"], 1, headers)
    short = checkout(client, headers, home, "wallet_mock")
    assert short.status_code == 402 and short.json()["balance"] == "0.00"
    assert stock(client, shop["T1"]) == 1

    async def top_up():
        async with SessionLocal() as s:
            user_id = await s.scalar(select(User.id).where(User.email == "buyer@example.com"))
            s.add(Wallet(user_id=user_id, balance=Decimal("1500.00")))
            await s.commit()
    run(client, top_up)
    order = checkout(client, headers, home, "wallet_mock").json()
    assert order["payment_status"] == "paid"
    assert client.get(f"{API}/me/wallet", headers=headers).json()["balance"] == "300.00"


def test_changed_total_stops_checkout(client, shop):
    headers = sign_up(client)
    home = address(client, headers)
    add(client, shop["B1"], 1, headers)
    response = checkout(client, headers, home, total="1.00")
    assert response.status_code == 409 and response.json()["total"] == "349.00"
    assert stock(client, shop["B1"]) == 5


def test_same_idempotency_key_makes_one_order(client, shop):
    headers = sign_up(client)
    home = address(client, headers)
    add(client, shop["B1"], 1, headers)
    first = checkout(client, headers, home, key="same-key-123")
    again = checkout(client, headers, home, total=first.json()["total_amount"], key="same-key-123")
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["order_number"] == again.json()["order_number"]
    assert stock(client, shop["B1"]) == 4


def test_orders_and_addresses_are_private(client, shop):
    alice = sign_up(client, "alice@example.com")
    alice_home = address(client, alice)
    add(client, shop["B1"], 1, alice)
    number = checkout(client, alice, alice_home).json()["order_number"]
    client.cookies.clear()
    bob = sign_up(client, "bob@example.com")
    add(client, shop["B1"], 1, bob)
    assert checkout(client, bob, alice_home).status_code == 404
    assert client.get(f"{API}/orders/{number}", headers=bob).status_code == 404
    assert client.patch(f"{API}/me/addresses/{alice_home}", json=ADDRESS, headers=bob).status_code == 404
    assert client.post(f"{API}/orders", json={}, headers=bob).status_code == 422  # no Idempotency-Key, no body
    assert client.get(f"{API}/orders").status_code == 401


def test_editing_an_address_keeps_the_old_one_for_past_orders(client, shop):
    headers = sign_up(client)
    home = address(client, headers)
    add(client, shop["B1"], 1, headers)
    number = checkout(client, headers, home).json()["order_number"]
    new = client.patch(f"{API}/me/addresses/{home}", json=ADDRESS | {"city": "Mysuru"}, headers=headers).json()
    assert new["id"] != home and new["is_default"] is True
    assert [a["city"] for a in client.get(f"{API}/me/addresses", headers=headers).json()] == ["Mysuru"]
    assert client.get(f"{API}/orders/{number}", headers=headers).json()["shipping_address"]["city"] == "Bengaluru"
    assert client.post(f"{API}/me/addresses", json=ADDRESS | {"pincode": "012345"}, headers=headers).status_code == 422
    assert client.post(f"{API}/me/addresses", json=ADDRESS | {"phone": "12345"}, headers=headers).status_code == 422


def test_two_buyers_race_for_the_last_unit(client, shop):
    buyers = []
    for email in ("one@example.com", "two@example.com"):
        client.cookies.clear()
        headers = sign_up(client, email)
        add(client, shop["T1"], 1, headers)
        buyers.append((email, address(client, headers)))

    async def race():
        async def buy(email, address_id):
            async with SessionLocal() as s:
                user = await s.scalar(select(User).where(User.email == email))
                request = CheckoutRequest(address_id, None, PaymentMethod.COD, None, None, Decimal("1200.00"), f"race-{email}")
                try:
                    await place_order(s, user, request)
                    return "ok"
                except CheckoutError as error:
                    return error.message
        return await asyncio.gather(*(buy(e, a) for e, a in buyers))

    results = run(client, race)
    assert sorted(results) == ["Sorry, only 0 of Board Game (Standard) left.", "ok"]
    assert stock(client, shop["T1"]) == 0

    async def order_count():
        async with SessionLocal() as s:
            return await s.scalar(select(func.count()).select_from(Order).where(Order.status != OrderStatus.CANCELLED))
    assert run(client, order_count) == 1


def test_order_numbers_count_up(client, shop):
    headers = sign_up(client)
    home = address(client, headers)
    numbers = []
    for _ in range(3):
        add(client, shop["B1"], 1, headers)
        numbers.append(checkout(client, headers, home).json()["order_number"])
    assert [n[-4:] for n in numbers] == ["0001", "0002", "0003"]


