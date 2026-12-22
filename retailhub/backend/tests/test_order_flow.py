import asyncio
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from app.database import SessionLocal
from app.models import ChangeType, Coupon, InventoryLog, Order, OrderStatus, User, UserRole, Wallet
from app.services.order_flow import OrderFlowError, change_status
from app.services.pricing import utc_now
from tests.conftest import run
from tests.test_checkout import _seed, add, address, checkout, sign_up, stock

API = "/api/v1"


@pytest.fixture
def shop(client):
    return run(client, _seed)


def make_admin(client):
    client.cookies.clear()
    headers = sign_up(client, "admin@example.com")

    async def promote():
        async with SessionLocal() as s:
            await s.execute(update(User).where(User.email == "admin@example.com").values(role=UserRole.ADMIN))
            await s.commit()
    run(client, promote)
    return headers


def give_wallet(client, email, amount):
    async def go():
        async with SessionLocal() as s:
            user_id = await s.scalar(select(User.id).where(User.email == email))
            s.add(Wallet(user_id=user_id, balance=Decimal(amount)))
            await s.commit()
    run(client, go)


def buy(client, shop, headers, method="cod", sku="B1", qty=2, coupon=None):
    home = address(client, headers)
    add(client, shop[sku], qty, headers)
    if coupon:
        client.post(f"{API}/cart/apply-coupon", json={"code": coupon}, headers=headers)
    response = checkout(client, headers, home, method)
    assert response.status_code == 201, response.text
    return response.json()["order_number"]


def move(client, admin, number, status, notes=None):
    return client.patch(f"{API}/admin/orders/{number}/status", json={"status": status, "notes": notes}, headers=admin)


def wallet(client, headers):
    return client.get(f"{API}/me/wallet", headers=headers).json()["balance"]


def test_full_cod_journey(client, shop):
    customer = sign_up(client)
    number = buy(client, shop, customer)
    admin = make_admin(client)
    for status in ("processing", "shipped", "delivered"):
        response = move(client, admin, number, status)
        assert response.status_code == 200, response.text
    body = response.json()
    assert body["payment_status"] == "paid"  # cash collected at delivery
    assert body["allowed_next"] == ["refund_requested"]
    assert [h["to_status"] for h in body["history"]] == ["pending", "confirmed", "processing", "shipped", "delivered"]

    detail = client.get(f"{API}/orders/{number}", headers=customer).json()
    assert detail["can_return"] is True and detail["can_cancel"] is False


@pytest.mark.parametrize("path", [["delivered"], ["shipped"], ["processing", "refunded"], ["confirmed"]])
def test_moves_that_skip_steps_are_refused(client, shop, path):
    number = buy(client, shop, sign_up(client))
    admin = make_admin(client)
    *steps, last = path
    for status in steps:
        assert move(client, admin, number, status).status_code == 200
    response = move(client, admin, number, last)
    assert response.status_code == 409 and "cannot become" in response.json()["detail"]


def test_customer_cancels_a_wallet_order_and_gets_everything_back(client, shop):
    customer = sign_up(client)
    give_wallet(client, "buyer@example.com", "1000.00")
    number = buy(client, shop, customer, "wallet_mock", coupon="BOOKS20")
    assert wallet(client, customer) == "471.00"  # 1000 - (600 - 120 + 49)
    assert stock(client, shop["B1"]) == 3

    body = client.post(f"{API}/orders/{number}/cancel", json={"reason": "changed my mind"}, headers=customer).json()
    assert (body["status"], body["payment_status"], body["cancel_reason"]) == ("cancelled", "refunded", "changed my mind")
    assert body["history"][-1]["notes"] == "changed my mind"
    assert wallet(client, customer) == "1000.00"
    assert stock(client, shop["B1"]) == 5

    async def used():
        async with SessionLocal() as s:
            return await s.scalar(select(Coupon.used_count).where(Coupon.code == "BOOKS20"))
    assert run(client, used) == 0
    again = client.post(f"{API}/orders/{number}/cancel", json={}, headers=customer)
    assert again.status_code == 409


def test_customer_cannot_cancel_after_shipping_or_touch_others(client, shop):
    customer = sign_up(client)
    number = buy(client, shop, customer)
    admin = make_admin(client)
    move(client, admin, number, "processing")
    move(client, admin, number, "shipped")
    assert client.post(f"{API}/orders/{number}/cancel", json={}, headers=customer).status_code == 409
    client.cookies.clear()
    stranger = sign_up(client, "stranger@example.com")
    assert client.post(f"{API}/orders/{number}/cancel", json={}, headers=stranger).status_code == 404
    assert move(client, customer, number, "delivered").status_code == 403
    assert client.get(f"{API}/admin/orders", headers=customer).status_code == 403


def deliver(client, admin, number):
    for status in ("processing", "shipped", "delivered"):
        assert move(client, admin, number, status).status_code == 200


def test_return_and_refund(client, shop):
    customer = sign_up(client)
    give_wallet(client, "buyer@example.com", "2000.00")
    number = buy(client, shop, customer, "wallet_mock", sku="T1", qty=1)
    admin = make_admin(client)
    deliver(client, admin, number)
    assert stock(client, shop["T1"]) == 0

    short = client.post(f"{API}/orders/{number}/return", json={"reason": ""}, headers=customer)
    assert short.status_code == 422
    asked = client.post(f"{API}/orders/{number}/return", json={"reason": "box was damaged"}, headers=customer).json()
    assert asked["status"] == "refund_requested"
    assert move(client, admin, number, "returned").status_code == 200
    assert stock(client, shop["T1"]) == 1
    refunded = move(client, admin, number, "refunded").json()
    assert (refunded["status"], refunded["payment_status"], refunded["allowed_next"]) == ("refunded", "refunded", [])
    assert wallet(client, customer) == "2000.00"

    async def return_logs():
        async with SessionLocal() as s:
            return (await s.scalars(select(InventoryLog).where(InventoryLog.change_type == ChangeType.RETURN))).all()
    (log,) = run(client, return_logs)
    assert (log.quantity_change, log.reference_id) == (1, number)


def test_rejected_return_needs_a_reason(client, shop):
    customer = sign_up(client)
    number = buy(client, shop, customer)
    admin = make_admin(client)
    deliver(client, admin, number)
    client.post(f"{API}/orders/{number}/return", json={"reason": "not as described"}, headers=customer)
    assert move(client, admin, number, "delivered").status_code == 422
    assert move(client, admin, number, "delivered", "item was used").json()["status"] == "delivered"


def test_return_window_closes_after_seven_days(client, shop):
    customer = sign_up(client)
    number = buy(client, shop, customer)
    admin = make_admin(client)
    deliver(client, admin, number)

    async def age():
        async with SessionLocal() as s:
            await s.execute(update(Order).values(delivered_at=utc_now() - timedelta(days=8)))
            await s.commit()
    run(client, age)
    assert client.get(f"{API}/orders/{number}", headers=customer).json()["can_return"] is False
    assert client.post(f"{API}/orders/{number}/return", json={"reason": "too late"}, headers=customer).status_code == 409


def test_bulk_update_reports_each_order(client, shop):
    customer = sign_up(client)
    first = buy(client, shop, customer, qty=1)
    second = buy(client, shop, customer, qty=1)
    admin = make_admin(client)
    move(client, admin, second, "cancelled")
    body = client.post(
        f"{API}/admin/orders/bulk-status",
        json={"order_numbers": [first, second, "RH-00000000-9999", first], "status": "processing"},
        headers=admin,
    ).json()
    assert [(r["order_number"], r["ok"]) for r in body["results"]] == [(first, True), (second, False), ("RH-00000000-9999", False)]
    assert client.get(f"{API}/admin/orders/{first}", headers=admin).json()["status"] == "processing"


def test_admin_filters(client, shop):
    customer = sign_up(client)
    cod = buy(client, shop, customer, qty=1)
    upi = buy(client, shop, customer, "upi", qty=1)
    admin = make_admin(client)
    move(client, admin, cod, "processing")

    def numbers(query):
        body = client.get(f"{API}/admin/orders?{query}", headers=admin).json()
        return [row["order_number"] for row in body["items"]], body

    assert numbers("")[0] == [upi, cod]
    found, body = numbers("status=processing")
    assert found == [cod] and body["status_counts"] == {"processing": 1, "confirmed": 1}
    assert numbers("payment_method=upi")[0] == [upi]
    assert numbers("q=buyer@")[0] == [upi, cod] and numbers(f"q={cod[-4:]}")[0] == [cod]
    assert numbers("q=%25")[0] == []  # a % is searched as text, not as a wildcard
    today = (utc_now() + timedelta(hours=5, minutes=30)).date()
    assert len(numbers(f"date_from={today}&date_to={today}")[0]) == 2
    assert numbers(f"date_to={today - timedelta(days=1)}")[0] == []
    assert numbers("limit=1&offset=1")[0] == [cod]


def test_two_admins_cancel_at_once(client, shop):
    number = buy(client, shop, sign_up(client), qty=2)
    make_admin(client)

    async def race():
        async def cancel():
            async with SessionLocal() as s:
                admin = await s.scalar(select(User).where(User.email == "admin@example.com"))
                try:
                    await change_status(s, number, OrderStatus.CANCELLED, admin, "duplicate")
                    await s.commit()
                    return "ok"
                except OrderFlowError as error:
                    return error.status
        return await asyncio.gather(cancel(), cancel())

    assert sorted(run(client, race), key=str) == [409, "ok"]
    assert stock(client, shop["B1"]) == 5  # given back once, not twice
