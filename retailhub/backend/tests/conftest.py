"""Tests run against a separate MySQL database and Redis db 15."""

import os

# Must happen before anything imports app.config
if not os.environ.get("MYSQL_DATABASE", "").endswith("_test"):
    os.environ["MYSQL_DATABASE"] = os.environ.get("MYSQL_DATABASE", "retailhub") + "_test"
os.environ["REDIS_URL"] = os.environ.get("REDIS_URL", "redis://localhost:6379/0").rsplit("/", 1)[0] + "/15"
os.environ.setdefault("JWT_SECRET", "test-only-secret-that-is-long-enough-123")
os.environ["COOKIE_SECURE"] = "false"
os.environ["DEV_MODE"] = "true"
os.environ["MEILI_INDEX"] = "products_test"
os.environ["UPI_DELAY_SECONDS"] = "0"
os.environ["ABANDONED_CART_SWEEP"] = "false"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database import SessionLocal, engine
from app.main import app
from app.models import Base
from app.redis_client import redis_client


@pytest.fixture(scope="session")
def client():
    assert engine.url.database.endswith("_test"), "refusing to wipe a non-test database"
    command.upgrade(Config("alembic.ini"), "head")
    # One client for the whole run = one event loop for the DB and Redis pools
    with TestClient(app) as test_client:
        yield test_client
        test_client.portal.call(engine.dispose)


async def _wipe():
    async with SessionLocal() as session:
        await session.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table in Base.metadata.sorted_tables:
            await session.execute(table.delete())
        await session.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        await session.commit()
    await redis_client.flushdb()


def run(client, async_fn, *args):
    """Run database code on the test client's event loop."""
    return client.portal.call(async_fn, *args)


@pytest.fixture(autouse=True)
def clean_state(client):
    client.portal.call(_wipe)
    client.cookies.clear()
