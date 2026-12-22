import logging

import pytest
from sqlalchemy import update

from app.database import SessionLocal
from app.models import User, UserRole

ACCOUNT = {
    "email": "Test@Example.com",
    "password": "correct-horse-1",
    "first_name": "Test",
    "last_name": "User",
}


def register(client, **overrides):
    return client.post("/api/v1/auth/register", json=ACCOUNT | overrides)


def login(client, password=ACCOUNT["password"]):
    return client.post(
        "/api/v1/auth/login", json={"email": "test@example.com", "password": password}
    )


def bearer(response):
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def set_user(client, **values):
    async def run():
        async with SessionLocal() as session:
            await session.execute(update(User).values(**values))
            await session.commit()

    client.portal.call(run)


def test_register_login_me(client):
    created = register(client)
    assert created.status_code == 201
    assert created.json()["user"]["email"] == "test@example.com"
    assert "password_hash" not in created.json()["user"]
    assert "HttpOnly" in created.headers["set-cookie"]

    logged_in = login(client)
    assert logged_in.status_code == 200
    me = client.get("/api/v1/me", headers=bearer(logged_in))
    assert me.json()["role"] == "customer"


def test_register_cannot_choose_role(client):
    assert register(client, role="admin").json()["user"]["role"] == "customer"


def test_duplicate_email_rejected(client):
    register(client)
    assert register(client, email="test@example.com").status_code == 409


@pytest.mark.parametrize(
    "bad", [{"email": "not-an-email"}, {"password": "short"}, {"password": "x" * 73}]
)
def test_invalid_registration(client, bad):
    assert register(client, **bad).status_code == 422


def test_wrong_password_and_unknown_email_look_the_same(client):
    register(client)
    wrong = login(client, "wrong-password")
    unknown = client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "whatever-1"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_refresh_token_is_single_use(client):
    register(client)
    old = client.cookies["refresh_token"]
    assert client.post("/api/v1/auth/refresh").status_code == 200
    client.cookies.clear()
    client.cookies.set("refresh_token", old)
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_logout_revokes_refresh_token(client):
    register(client)
    token = client.cookies["refresh_token"]
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.set("refresh_token", token)
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_bad_or_missing_token(client):
    assert client.get("/api/v1/me").status_code == 401
    bad = {"Authorization": "Bearer nonsense"}
    assert client.get("/api/v1/me", headers=bad).status_code == 401


def test_deactivated_user_is_locked_out(client):
    headers = bearer(register(client))
    set_user(client, is_active=False)
    assert client.get("/api/v1/me", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert login(client).status_code == 401


@pytest.mark.parametrize(
    "role,admin_status,seller_status",
    [(UserRole.CUSTOMER, 403, 403), (UserRole.SELLER, 403, 200), (UserRole.ADMIN, 200, 200)],
)
def test_roles(client, role, admin_status, seller_status):
    headers = bearer(register(client))
    set_user(client, role=role)
    assert client.get("/api/v1/admin/ping", headers=headers).status_code == admin_status
    assert client.get("/api/v1/seller/ping", headers=headers).status_code == seller_status


def test_password_reset(client, caplog):
    register(client)
    old_refresh = client.cookies["refresh_token"]
    logging.getLogger("uvicorn.error").addHandler(caplog.handler)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        client.post("/api/v1/auth/forgot-password", json={"email": "test@example.com"})
    logging.getLogger("uvicorn.error").removeHandler(caplog.handler)
    token = caplog.records[-1].getMessage().split("token=")[1]

    body = {"token": token, "password": "a-new-password-2"}
    assert client.post("/api/v1/auth/reset-password", json=body).status_code == 200
    assert client.post("/api/v1/auth/reset-password", json=body).status_code == 400
    assert login(client).status_code == 401
    assert login(client, "a-new-password-2").status_code == 200
    client.cookies.clear()
    client.cookies.set("refresh_token", old_refresh)
    assert client.post("/api/v1/auth/refresh").status_code == 401
