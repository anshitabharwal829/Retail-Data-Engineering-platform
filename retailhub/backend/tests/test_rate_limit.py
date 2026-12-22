"""Brute-force protection on login, register, forgot-password and checkout."""

from starlette.requests import Request

from app.config import settings
from app.database import SessionLocal
from app.models import ChangeType, ReferenceType
from app.services import rate_limit
from app.services.inventory import adjust_stock
from tests.conftest import run
from tests.test_auth import ACCOUNT, login, register
from tests.test_checkout import add, address, checkout, shop, sign_up  # noqa: F401 (fixture)

API = "/api/v1"


def test_login_locks_an_email_after_10_failures_and_a_success_resets(client):
    register(client)
    for _ in range(9):
        assert login(client, password="wrong-password").status_code == 401
    assert login(client).status_code == 200  # the 10th try is right: the counter starts again
    for _ in range(10):
        assert login(client, password="wrong-password").status_code == 401
    blocked = login(client)  # even the right password is refused now
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["Retry-After"]) <= 15 * 60
    assert "Too many attempts" in blocked.json()["detail"]
    # other accounts are not affected
    other = client.post(f"{API}/auth/login", json={"email": "someone@example.com", "password": "x-password-1"})
    assert other.status_code == 401


def test_login_attempts_per_ip(client):
    for n in range(30):
        email = f"guess{n}@example.com"
        assert client.post(f"{API}/auth/login", json={"email": email, "password": "x-password-1"}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "new@example.com", "password": "x-password-1"}).status_code == 429


def test_register_five_accounts_per_ip_per_hour(client):
    for n in range(5):
        assert register(client, email=f"user{n}@example.com").status_code == 201
    assert register(client, email="user6@example.com").status_code == 429


def test_forgot_password_per_ip(client):
    for _ in range(5):
        assert client.post(f"{API}/auth/forgot-password", json={"email": ACCOUNT["email"]}).status_code == 200
    assert client.post(f"{API}/auth/forgot-password", json={"email": ACCOUNT["email"]}).status_code == 429


def test_checkout_ten_orders_a_minute(client, shop):
    async def restock():
        async with SessionLocal() as session:
            await adjust_stock(session, shop["B1"], 50, ChangeType.RESTOCK, ReferenceType.SYSTEM)
            await session.commit()

    run(client, restock)
    headers = sign_up(client)
    address_id = address(client, headers)
    for _ in range(10):
        add(client, shop["B1"], headers=headers)
        assert checkout(client, headers, address_id).status_code == 201
    add(client, shop["B1"], headers=headers)
    assert checkout(client, headers, address_id).status_code == 429


def request_from(peer: str, forwarded: str | None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "headers": headers, "client": (peer, 1234)})


def test_client_ip_trusts_only_the_configured_proxies(monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy_hops", 0)
    assert rate_limit.client_ip(request_from("10.0.0.2", "1.2.3.4")) == "10.0.0.2"  # header ignored
    monkeypatch.setattr(settings, "trusted_proxy_hops", 1)
    # a client can write anything on the left; the proxy appends the real address
    assert rate_limit.client_ip(request_from("10.0.0.2", "6.6.6.6, 1.2.3.4")) == "1.2.3.4"
    assert rate_limit.client_ip(request_from("10.0.0.2", None)) == "10.0.0.2"
