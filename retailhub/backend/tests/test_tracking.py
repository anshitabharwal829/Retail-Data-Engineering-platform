"""Page views, search logs, abandoned carts and search analytics (phase A7)."""

from datetime import timedelta

from sqlalchemy import select, update

from app.database import SessionLocal
from app.models import Cart, CartItem, CartStatus, DeviceType, PageView, SearchLog
from app.services import abandoned_carts, search
from app.services.pricing import utc_now
from tests.conftest import run
from tests.test_checkout import add, sign_up
from tests.test_engagement import admin
from tests.test_order_flow import buy, shop  # noqa: F401 (fixture)

API = "/api/v1"
SID = "session-abc12345"
PHONE = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"


def rows(client, model, *where):
    async def go():
        async with SessionLocal() as s:
            return list(await s.scalars(select(model).where(*where).order_by(model.id)))
    return run(client, go)


async def _reindex():
    async with SessionLocal() as s:
        return await search.reindex(s)


# ---------- page views ----------


def test_page_view_with_device_utm_and_duration(client, shop):
    body = {"session_id": SID, "page_type": "product", "page_identifier": "b1", "referrer_url": "https://www.google.com/",
            "utm_source": "google", "utm_medium": "cpc", "utm_campaign": "winter"}
    r = client.post(f"{API}/events/pageview", json=body, headers={"User-Agent": PHONE})
    assert r.status_code == 201
    view_id = r.json()["id"]
    view = rows(client, PageView)[0]
    assert (view.device_type, view.browser, view.user_id, view.duration_seconds) == (DeviceType.MOBILE, "Chrome", None, None)

    # The duration comes later, from the same session only, and only once
    assert client.post(f"{API}/events/pageview/{view_id}/duration", json={"session_id": "someone-elses-id", "duration_seconds": 5}).status_code == 204
    client.post(f"{API}/events/pageview/{view_id}/duration", json={"session_id": SID, "duration_seconds": 42})
    client.post(f"{API}/events/pageview/{view_id}/duration", json={"session_id": SID, "duration_seconds": 99})
    assert rows(client, PageView)[0].duration_seconds == 42

    # Signed in: the view is tied to the account
    customer = sign_up(client)
    client.post(f"{API}/events/pageview", json={"session_id": SID, "page_type": "home"}, headers=customer)
    assert rows(client, PageView)[-1].user_id is not None
    assert client.post(f"{API}/events/pageview", json={"session_id": "bad id!", "page_type": "home"}).status_code == 422


def test_recently_viewed_by_session_and_account(client, shop):
    for slug in ("t1", "b1", "t1"):
        client.post(f"{API}/events/pageview", json={"session_id": SID, "page_type": "product", "page_identifier": slug})
    seen = client.get(f"{API}/recently-viewed", headers={"X-Session-Id": SID}).json()
    assert [p["slug"] for p in seen] == ["t1", "b1"]  # most recent first, no repeats
    assert client.get(f"{API}/recently-viewed", headers={"X-Session-Id": "another-session-1"}).json() == []


# ---------- search logs ----------


def test_every_search_is_logged_with_filters_and_clicks(client, shop):
    run(client, _reindex)
    headers = {"X-Session-Id": SID}
    found = client.get(f"{API}/search", params={"q": "Novel", "in_stock": True}, headers=headers).json()
    assert found["total"] == 1 and found["search_id"]
    client.get(f"{API}/search", params={"q": "zzqx unknown"}, headers=headers)
    client.get(f"{API}/search", params={"q": "nov", "suggest": True}, headers=headers)  # type-ahead: not logged
    client.get(f"{API}/search", params={"q": "Novel", "offset": 24}, headers=headers)  # page 2: same search

    logs = rows(client, SearchLog)
    assert [(e.query_text, e.results_count, e.filters_applied) for e in logs] == [
        ("Novel", 1, {"in_stock": True}), ("zzqx unknown", 0, None),
    ]
    product_id = found["items"][0]["id"]
    click = {"session_id": SID, "search_id": found["search_id"], "product_id": product_id}
    assert client.post(f"{API}/events/search-click", json=click | {"session_id": "other-session-9"}).status_code == 204
    assert rows(client, SearchLog)[0].clicked_product_id is None  # wrong session: ignored
    client.post(f"{API}/events/search-click", json=click)
    assert rows(client, SearchLog)[0].clicked_product_id == product_id


def test_search_analytics(client, shop):
    run(client, _reindex)
    customer = sign_up(client)
    headers = customer | {"X-Session-Id": SID}
    hit = client.get(f"{API}/search", params={"q": "novel"}, headers=headers).json()
    client.post(f"{API}/events/search-click", json={"session_id": SID, "search_id": hit["search_id"], "product_id": hit["items"][0]["id"]})
    client.get(f"{API}/search", params={"q": " Novel "}, headers=headers)
    client.get(f"{API}/search", params={"q": "unicorn lamp"}, headers=headers)
    client.get(f"{API}/search", params={"q": "Unicorn Lamp"}, headers=headers)
    buy(client, shop, customer, qty=1)  # bought what was clicked

    report = client.get(f"{API}/admin/analytics/search", headers=admin(client)).json()
    assert (report["searches"], report["zero_results"], report["purchased"]) == (4, 2, 1)
    assert report["zero_result_rate"] == 50.0 and report["click_through_rate"] == 50.0
    assert report["search_to_purchase_rate"] == 25.0
    assert report["top_queries"][0] | {"avg_results": 0} == {"query": "novel", "searches": 2, "avg_results": 0, "clicks": 1, "click_through_rate": 50.0}
    assert [(q["query"], q["searches"]) for q in report["zero_result_queries"]] == [("unicorn lamp", 2)]


# ---------- abandoned carts ----------


def age_carts(client, minutes):
    async def go():
        async with SessionLocal() as s:
            then = utc_now() - timedelta(minutes=minutes)
            await s.execute(update(Cart).values(updated_at=then))
            await s.execute(update(CartItem).values(updated_at=then))
            await s.commit()
    run(client, go)


def sweep(client):
    async def go():
        async with SessionLocal() as s:
            count = await abandoned_carts.mark_abandoned(s)
            await s.commit()
            return count
    return run(client, go)


def test_idle_carts_are_abandoned_after_30_minutes_and_come_back(client, shop):
    customer = sign_up(client)
    add(client, shop["B1"], 2, customer)
    age_carts(client, 29)
    assert sweep(client) == 0  # not idle long enough
    age_carts(client, 31)
    assert sweep(client) == 1
    cart = rows(client, Cart)[0]
    assert cart.status == CartStatus.ABANDONED and cart.abandoned_at is not None

    # The shopper returns: the same cart, with its items, is active again
    body = client.get(f"{API}/cart", headers=customer).json()
    assert body["item_count"] == 2
    cart = rows(client, Cart)[0]
    assert cart.status == CartStatus.ACTIVE and cart.abandoned_at is not None and len(rows(client, Cart)) == 1

    # ...and if it becomes an order, it counts as recovered
    buy(client, shop, customer, qty=1)
    outcomes = client.get(f"{API}/admin/analytics/cart_outcomes", headers=admin(client)).json()
    assert (outcomes["converted"], outcomes["recovered"], outcomes["abandoned"]) == (1, 1, 0)


def test_the_sweep_ignores_empty_carts_and_recent_item_changes(client, shop):
    customer = sign_up(client)
    add(client, shop["B1"], 1, customer)
    item_id = client.get(f"{API}/cart", headers=customer).json()["items"][0]["id"]
    age_carts(client, 60)

    async def touch_item():  # an item changed 5 minutes ago keeps the cart alive
        async with SessionLocal() as s:
            await s.execute(update(CartItem).values(updated_at=utc_now() - timedelta(minutes=5)))
            await s.commit()
    run(client, touch_item)
    assert sweep(client) == 0

    client.delete(f"{API}/cart/items/{item_id}", headers=customer)
    age_carts(client, 60)
    assert sweep(client) == 0  # nothing in it: nothing abandoned
