"""A short simulator run: the data must be realistic, consistent and messy in the planned ways."""

import argparse
import csv
import random
import re
from collections import Counter
from datetime import datetime

import pytest
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal
from app.redis_client import redis_client
from app.services import abandoned_carts
from commands.seed_catalog import seed_catalog
from commands.simulate_traffic import SimulatorError, parser, simulate
from commands.simulator.shop import OPENERS, TITLES, Shop
from tests.conftest import run

VALID_STATUSES = {"pending", "confirmed", "processing", "shipped", "delivered", "cancelled",
                  "refund_requested", "returned", "refunded"}


def args(tmp_path, *extra) -> argparse.Namespace:
    return parser().parse_args([
        "--days", "5", "--users", "250", "--orders-per-day", "6-10", "--products", "80",
        "--export-dir", str(tmp_path), *extra,
    ])


async def scalar(sql: str):
    async with SessionLocal() as session:
        return await session.scalar(text(sql))


@pytest.fixture
def simulated(client, tmp_path, monkeypatch):
    if len(settings.seed_password) < 8:
        monkeypatch.setattr(settings, "seed_password", "simulated-pass-123")

    async def go():
        await seed_catalog()
        return await simulate(args(tmp_path))

    return run(client, go)


def q(client, sql):
    return run(client, scalar, sql)


def test_a_short_simulation(client, simulated, tmp_path):
    consistent(client, simulated)
    events_and_carts(client)
    messy(client, tmp_path)
    with pytest.raises(SimulatorError, match="--force"):  # a second run must be asked for
        run(client, simulate, args(tmp_path))


def consistent(client, simulated):
    assert simulated["orders"] > 20
    assert set(simulated["statuses"]) <= VALID_STATUSES
    assert q(client, "SELECT COUNT(*) FROM product_variants WHERE stock_quantity < 0") == 0
    # every stock level is explained by its inventory log
    assert q(client, """SELECT COUNT(*) FROM product_variants v WHERE stock_quantity <>
                        (SELECT COALESCE(SUM(quantity_change), 0) FROM inventory_logs l WHERE l.variant_id = v.id)""") == 0
    # times line up: no order before its customer or product, no history before its order, nothing in the future
    assert q(client, "SELECT COUNT(*) FROM orders o JOIN users u ON u.id = o.user_id WHERE o.created_at < u.created_at") == 0
    assert q(client, """SELECT COUNT(*) FROM order_items i JOIN product_variants v ON v.id = i.variant_id
                        JOIN products p ON p.id = v.product_id JOIN orders o ON o.id = i.order_id
                        WHERE o.created_at < p.created_at""") == 0
    assert q(client, """SELECT COUNT(*) FROM order_status_history h JOIN orders o ON o.id = h.order_id
                        WHERE h.created_at < o.created_at""") == 0
    assert not later_than_the_run(client, simulated["end"])
    # the API's sweep is running again
    assert not run(client, redis_client.exists, abandoned_carts.PAUSE_KEY)


# Dates that are plans rather than events, so they may lie ahead: coupon and sale windows, the order-number day (IST)
SCHEDULES = {("coupons", "valid_from"), ("coupons", "valid_until"), ("products", "sale_start"), ("products", "sale_end"),
             ("order_sequences", "day")}


def later_than_the_run(client, end) -> list[str]:
    """Every event time in every table, compared with the end of the simulated window."""
    async def go():
        async with SessionLocal() as session:
            columns = (await session.execute(text(
                "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = DATABASE() "
                "AND data_type IN ('datetime', 'timestamp', 'date') ORDER BY table_name, column_name"))).all()
            assert len(columns) > 40
            late = []
            for table, column in columns:
                if (table, column) in SCHEDULES:
                    continue
                n = await session.scalar(text(f"SELECT COUNT(*) FROM `{table}` WHERE `{column}` > :end"), {"end": end})
                if n:
                    late.append(f"{table}.{column}: {n}")
            return late

    return run(client, go)


def events_and_carts(client):
    assert q(client, "SELECT COUNT(*) FROM page_views") > 1000
    assert q(client, "SELECT COUNT(*) FROM page_views WHERE utm_source IS NOT NULL") > 0
    assert q(client, "SELECT COUNT(*) FROM page_views WHERE user_id IS NULL") > 0  # guests
    searches = q(client, "SELECT COUNT(*) FROM search_logs")
    zero = q(client, "SELECT COUNT(*) FROM search_logs WHERE results_count = 0")
    assert searches > 100 and 0.1 < zero / searches < 0.3
    assert q(client, "SELECT COUNT(*) FROM search_logs WHERE clicked_product_id IS NOT NULL") > 0
    # popular queries find things: the most frequent query is not one the shop cannot answer
    assert q(client, """SELECT MAX(results_count) FROM search_logs GROUP BY LOWER(TRIM(query_text))
                        ORDER BY COUNT(*) DESC LIMIT 1""") > 0
    assert q(client, "SELECT COUNT(*) FROM carts WHERE status = 'abandoned'") > 0


def messy(client, tmp_path):
    assert q(client, "SELECT COUNT(*) FROM users WHERE phone IS NOT NULL AND phone NOT REGEXP '^[6-9][0-9]{9}$'") > 0
    assert q(client, "SELECT COUNT(*) FROM users WHERE email REGEXP '@(gmai|gmial|yaho|yahooo|outlok|hotmial)\\\\.'") > 0
    assert q(client, "SELECT COUNT(*) FROM addresses WHERE BINARY city = LOWER(city) OR BINARY city = UPPER(city)") > 0
    assert q(client, "SELECT COUNT(*) FROM addresses WHERE address_line_2 IS NULL") > 0
    assert q(client, "SELECT COUNT(*) FROM products WHERE description IS NULL") > 0
    # the same person twice, spelled differently, with the same phone number
    assert q(client, """SELECT COUNT(*) FROM users a JOIN users b ON a.phone = b.phone AND a.id < b.id
                        WHERE a.role = 'customer'""") > 0

    [path] = tmp_path.glob("legacy_orders_*.csv")
    with path.open() as file:
        dates = [row["order_date"] for row in csv.DictReader(file)]
    shapes = {re.sub(r"\d", "9", d.replace("AM", "PM")) for d in dates}
    assert len(shapes) >= 4


def test_review_texts_are_mostly_unique_and_some_are_copied():
    shop = Shop(random.Random(7), admin_id=1, items=[], weights=[], end=datetime(2026, 12, 22))
    bodies = [shop._review_text(shop._rating())[0] for _ in range(3000)]
    counts = Counter(bodies)
    repeated = sum(n for n in counts.values() if n > 1) / len(bodies)
    # about 7% copy an earlier review on purpose; chance repeats add only a little on top
    assert 0.05 < repeated < 0.15


def test_every_review_text_fits_its_stars_even_when_copied():
    shop = Shop(random.Random(11), admin_id=1, items=[], weights=[], end=datetime(2026, 12, 22))
    for _ in range(2000):
        rating = shop._rating()
        body, title = shop._review_text(rating)
        assert title is None or title in TITLES[rating], (rating, title)
        assert any(body.startswith(opener.rstrip(".!")) for opener in OPENERS[rating]), (rating, body)
