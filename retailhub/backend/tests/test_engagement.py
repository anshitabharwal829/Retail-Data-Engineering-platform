"""Reviews, wishlists and notifications (phase A5)."""

from sqlalchemy import select

from app.database import SessionLocal
from app.models import ChangeType, Notification, Product, ReferenceType, WishlistItem
from app.services.inventory import adjust_stock
from tests.conftest import run
from tests.test_checkout import add, sign_up, stock
from tests.test_order_flow import buy, make_admin, move, shop  # noqa: F401 (fixture)

API = "/api/v1"


def admin(client):
    """The store admin: created on first use, logged in after that."""
    login = client.post(f"{API}/auth/login", json={"email": "admin@example.com", "password": "long-password-1"})
    if login.status_code == 200:
        return {"Authorization": f"Bearer {login.json()['access_token']}"}
    return make_admin(client)


def deliver(client, shop, customer, sku="B1", qty=1):
    """Buy with COD and have the store deliver it. Returns the order number."""
    number = buy(client, shop, customer, sku=sku, qty=qty)
    store = admin(client)
    for status in ("processing", "shipped", "delivered"):
        assert move(client, store, number, status).status_code == 200
    return number


def review(client, headers, slug="b1", rating=5, body="Lovely book, read it in one go.", title=None):
    return client.post(f"{API}/me/reviews", json={"product_slug": slug, "rating": rating, "title": title, "body": body}, headers=headers)


def reviews_of(client, slug="b1", headers=None, **params):
    return client.get(f"{API}/products/{slug}/reviews", params=params, headers=headers or {}).json()


# ---------- reviews ----------


def test_only_customers_who_received_the_product_can_review(client, shop):
    customer = sign_up(client)
    assert review(client, customer).status_code == 403
    assert reviews_of(client, headers=customer)["viewer"] == {
        "can_review": False, "reason": "Only customers who received this product can review it.", "my_review": None,
    }

    # Bought but not yet delivered: still no
    buy(client, shop, customer)
    assert review(client, customer).status_code == 403

    client.cookies.clear()
    other = sign_up(client, "reader@example.com")
    deliver(client, shop, other)
    assert reviews_of(client, headers=other)["viewer"]["can_review"] is True
    response = review(client, other, title="  Great  ")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["is_verified_purchase"] is True and body["author"] == "B U." and body["title"] == "Great"

    # One review per product
    assert review(client, other).status_code == 409


def test_rating_summary_distribution_and_product_cards(client, shop):
    for i, stars in enumerate([5, 4, 4]):
        client.cookies.clear()
        reader = sign_up(client, f"r{i}@example.com")
        deliver(client, shop, reader)
        assert review(client, reader, rating=stars).status_code == 201

    page = reviews_of(client)
    assert page["summary"] == {"average": "4.33", "count": 3, "distribution": {"5": 1, "4": 2, "3": 0, "2": 0, "1": 0}}
    assert page["viewer"] is None  # logged out
    assert [r["rating"] for r in reviews_of(client, sort="highest")["items"]] == [5, 4, 4]
    only_fours = reviews_of(client, rating=4)
    assert only_fours["total"] == 2 and {r["rating"] for r in only_fours["items"]} == {4}

    card = next(p for p in client.get(f"{API}/products").json()["items"] if p["slug"] == "b1")
    assert card["rating_average"] == "4.33" and card["rating_count"] == 3
    assert client.get(f"{API}/products", params={"sort": "rating"}).json()["items"][0]["slug"] == "b1"
    assert [p["slug"] for p in client.get(f"{API}/products", params={"min_rating": 4}).json()["items"]] == ["b1"]


def test_editing_a_review_updates_the_product_rating(client, shop):
    customer = sign_up(client)
    deliver(client, shop, customer)
    review_id = review(client, customer, rating=2).json()["id"]
    response = client.patch(f"{API}/me/reviews/{review_id}", json={"rating": 5}, headers=customer)
    assert response.status_code == 200 and response.json()["rating"] == 5
    assert reviews_of(client)["summary"]["average"] == "5.00"
    assert client.get(f"{API}/me/reviews", headers=customer).json()[0]["product_name"] == "Novel"

    client.cookies.clear()
    stranger = sign_up(client, "stranger@example.com")
    assert client.patch(f"{API}/me/reviews/{review_id}", json={"rating": 1}, headers=stranger).status_code == 404


def test_helpful_votes_count_once_and_not_for_yourself(client, shop):
    author = sign_up(client)
    deliver(client, shop, author)
    review_id = review(client, author).json()["id"]
    assert client.post(f"{API}/reviews/{review_id}/helpful", headers=author).status_code == 403

    client.cookies.clear()
    reader = sign_up(client, "reader@example.com")
    for _ in range(2):
        response = client.post(f"{API}/reviews/{review_id}/helpful", headers=reader)
        assert response.status_code == 200
    assert response.json()["helpful_count"] == 1
    assert reviews_of(client, headers=reader)["items"][0]["voted_helpful"] is True


def test_review_text_is_validated(client, shop):
    customer = sign_up(client)
    deliver(client, shop, customer)
    assert review(client, customer, body="   too short   ").status_code == 422
    assert review(client, customer, rating=6).status_code == 422


# ---------- wishlist ----------


def test_wishlist_add_remove_and_history(client, shop):
    customer = sign_up(client)
    response = client.post(f"{API}/me/wishlist", json={"variant_id": shop["B1"]}, headers=customer)
    assert response.status_code == 201
    assert client.post(f"{API}/me/wishlist", json={"variant_id": shop["B1"]}, headers=customer).status_code == 200
    items = client.get(f"{API}/me/wishlist", headers=customer).json()
    assert len(items) == 1 and items[0]["product_name"] == "Novel" and items[0]["price"] == "300.00"

    assert client.delete(f"{API}/me/wishlist/{items[0]['id']}", headers=customer).json() == []
    assert client.delete(f"{API}/me/wishlist/{items[0]['id']}", headers=customer).status_code == 404
    # Adding it again makes a new row; the removed one stays as history
    client.post(f"{API}/me/wishlist", json={"variant_id": shop["B1"]}, headers=customer)

    async def rows():
        async with SessionLocal() as s:
            return [(w.removed_reason, w.removed_at is None) for w in await s.scalars(select(WishlistItem).order_by(WishlistItem.id))]
    assert run(client, rows) == [("removed", False), (None, True)]

    assert client.get(f"{API}/me/wishlist").status_code == 401
    assert client.post(f"{API}/me/wishlist", json={"variant_id": 999999}, headers=customer).status_code == 404


def test_move_to_cart_and_save_for_later(client, shop):
    customer = sign_up(client)
    item_id = client.post(f"{API}/me/wishlist", json={"variant_id": shop["B1"]}, headers=customer).json()[0]["id"]
    cart = client.post(f"{API}/me/wishlist/{item_id}/move-to-cart", headers=customer).json()
    assert [i["quantity"] for i in cart["items"]] == [1]
    assert client.get(f"{API}/me/wishlist", headers=customer).json() == []

    line = cart["items"][0]["id"]
    cart = client.post(f"{API}/cart/items/{line}/save-for-later", headers=customer).json()
    assert cart["items"] == []
    assert [w["product_name"] for w in client.get(f"{API}/me/wishlist", headers=customer).json()] == ["Novel"]

    # Guests have no wishlist
    client.cookies.clear()
    add(client, shop["B1"])
    guest_line = client.get(f"{API}/cart").json()["items"][0]["id"]
    assert client.post(f"{API}/cart/items/{guest_line}/save-for-later").status_code == 401


def test_moving_an_out_of_stock_item_keeps_it_on_the_wishlist(client, shop):
    customer = sign_up(client)
    buy(client, shop, customer, sku="T1", qty=1)  # the last board game
    item_id = client.post(f"{API}/me/wishlist", json={"variant_id": shop["T1"]}, headers=customer).json()[0]["id"]
    response = client.post(f"{API}/me/wishlist/{item_id}/move-to-cart", headers=customer)
    assert response.status_code == 409
    wished = client.get(f"{API}/me/wishlist", headers=customer).json()
    assert wished[0]["stock_status"] == "out_of_stock"


# ---------- notifications ----------


def notes(client, headers, **params):
    return client.get(f"{API}/me/notifications", params=params, headers=headers).json()


def test_every_order_update_becomes_a_notification(client, shop):
    customer = sign_up(client)
    number = deliver(client, shop, customer)
    page = notes(client, customer)
    assert [n["title"] for n in page["items"]] == ["Order delivered", "Order shipped", "Packing your order", "Order confirmed"]
    assert page["unread_count"] == 4
    assert all(n["link"] == f"/orders/{number}" for n in page["items"])

    # Read one, then all
    first = page["items"][0]["id"]
    assert client.post(f"{API}/me/notifications/{first}/read", headers=customer).json()["is_read"] is True
    assert client.get(f"{API}/me/notifications/unread-count", headers=customer).json() == {"unread_count": 3}
    client.post(f"{API}/me/notifications/read-all", headers=customer)
    assert notes(client, customer, unread_only=True)["items"] == []

    # Paging, newest first
    one = notes(client, customer, limit=3)
    assert len(one["items"]) == 3 and one["next_cursor"] == one["items"][-1]["id"]
    two = notes(client, customer, limit=3, before=one["next_cursor"])
    assert [n["title"] for n in two["items"]] == ["Order confirmed"] and two["next_cursor"] is None


def test_notifications_are_private(client, shop):
    customer = sign_up(client)
    buy(client, shop, customer)
    mine = notes(client, customer)["items"][0]["id"]
    client.cookies.clear()
    other = sign_up(client, "other@example.com")
    assert notes(client, other)["items"] == []
    assert client.post(f"{API}/me/notifications/{mine}/read", headers=other).status_code == 404


def test_failed_payment_and_rejected_return_are_explained(client, shop):
    customer = sign_up(client)
    from tests.test_checkout import address, checkout
    home = address(client, customer)
    add(client, shop["B1"], 1, customer)
    checkout(client, customer, home, "card_mock", card_number="4000000000000002")
    assert notes(client, customer)["items"][0]["title"] == "Payment failed"

    number = deliver(client, shop, customer)
    client.post(f"{API}/orders/{number}/return", json={"reason": "pages missing"}, headers=customer)
    move(client, admin(client), number, "delivered", notes="item was used")
    latest = notes(client, customer)["items"][0]
    assert latest["title"] == "Return not accepted" and "item was used" in latest["message"]


def test_back_in_stock_tells_wishlisters_once(client, shop):
    customer = sign_up(client)
    buy(client, shop, customer, sku="T1", qty=1)  # sells out
    client.post(f"{API}/me/wishlist", json={"variant_id": shop["T1"]}, headers=customer)

    async def restock():
        async with SessionLocal() as s:
            await adjust_stock(s, shop["T1"], 3, ChangeType.RESTOCK, ReferenceType.MANUAL)
            await s.commit()
            await adjust_stock(s, shop["T1"], -3, ChangeType.ADJUSTMENT, ReferenceType.MANUAL)
            await s.commit()
            await adjust_stock(s, shop["T1"], 2, ChangeType.RESTOCK, ReferenceType.MANUAL)
            await s.commit()
    run(client, restock)

    async def count():
        async with SessionLocal() as s:
            return len(list(await s.scalars(select(Notification).where(Notification.type == "back_in_stock"))))
    assert run(client, count) == 1  # the second restock did not repeat an unread notice
    latest = notes(client, customer)["items"][0]
    assert latest["title"] == "Back in stock" and latest["link"] == "/product/t1"
    assert stock(client, shop["T1"]) == 2


def test_product_rating_column_starts_empty(client, shop):
    async def product():
        async with SessionLocal() as s:
            return await s.scalar(select(Product).where(Product.slug == "b1"))
    p = run(client, product)
    assert p.rating_average is None and p.rating_count == 0
