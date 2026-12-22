"""Fill the shop with months of realistic (and realistically messy) traffic.

    python -m commands.simulate_traffic --days 90 --users 500 --orders-per-day 50-200

Run it after seed_users and seed_catalog. Everything goes through the real
services at simulated times (see commands/simulator/clock.py), so orders, stock,
status history, notifications and carts obey the same rules as the live shop.
What it writes, and the mess it adds on purpose, is described in docs/SIMULATOR.md.

The day loop, in short: for each IST day, pick how many orders the day gets
(the range above, x1.4 at weekends, x3 around Diwali and Holi), turn them into
visits (page views and searches) by weighted shoppers, add visits that fill a cart
and leave, visits that only browse and guest visits, then play everything in time
order together with the queued events: order status steps, reviews, an hourly
abandoned-cart sweep, the daily restock and the festival sale.
"""

import argparse
import asyncio
import random
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, insert, select, text, update

from app.config import settings
from app.database import SessionLocal, engine
from app.models import Cart, CartStatus, Category, Coupon, DiscountType, Notification, Order, Product, User, UserRole
from app.redis_client import redis_client
from app.services import abandoned_carts, reviews, search, site_settings
from app.services.security import hash_password
from app.utils.time import IST, utc_now
from commands.simulator import calendar, legacy
from commands.simulator.clickstream import Clickstream, Item, Searches
from commands.simulator.clock import at
from commands.simulator.people import People, Shopper
from commands.simulator.products import top_up
from commands.simulator.shop import UNVERIFIED_SHARE, Shop

LAST_RUN = "simulator_last_run"
ABANDON_TARGET = 0.15  # abandoned / (abandoned + converted)
SEARCH_FIRST = 0.35  # share of orders whose product was found through the search box
REGISTERED_BEFORE = 0.35  # share of shoppers who signed up before the simulated window
PAUSE_SECONDS = 900
# A visit lasts minutes; today's visits start this long before now so none ends in the future
VISIT_ROOM = timedelta(hours=2)
# Seed rows (categories, products, staff accounts) are dated this long before the window
CATALOG_AGE = timedelta(days=200)


class SimulatorError(Exception):
    """The run cannot start (missing seed data, already ran, no password)."""


def parse_range(value: str) -> tuple[int, int]:
    low, _, high = value.partition("-")
    low_n, high_n = int(low), int(high or low)
    if not 0 < low_n <= high_n:
        raise argparse.ArgumentTypeError("use a range such as 50-200")
    return low_n, high_n


def zipf_weights(rng: random.Random, n: int, exponent: float = 1.1) -> list[float]:
    """Power-law popularity: the most popular product sells ~2x the second, ~10x the tenth.
    Which product gets which rank is random (but fixed by the seed)."""
    ranks = list(range(1, n + 1))
    rng.shuffle(ranks)
    return [1 / r**exponent for r in ranks]


async def backdate_catalog(window_start: datetime, started: datetime) -> None:
    """Seed data was inserted today; move it before the window so orders never predate their products."""
    when = window_start - CATALOG_AGE
    async with SessionLocal() as session:
        for table in ("categories", "products", "product_variants", "product_images", "inventory_logs", "coupons", "users"):
            columns = {row[0] for row in await session.execute(text(f"SHOW COLUMNS FROM {table}"))}
            sets = "created_at = :when" + (", updated_at = :when" if "updated_at" in columns else "")
            await session.execute(
                text(f"UPDATE {table} SET {sets} WHERE created_at > :window AND created_at <= :started"),
                {"when": when, "window": window_start, "started": started},
            )
        await session.commit()


async def load_items(session) -> list[Item]:
    categories = {c.id: c for c in await session.scalars(select(Category))}

    def top(category: Category) -> Category:
        while category.parent_id and category.parent_id in categories:
            category = categories[category.parent_id]
        return category

    products = await session.execute(
        select(Product.id, Product.slug, Product.name, Product.category_id, Product.brand).where(Product.is_active).order_by(Product.id)
    )
    return [
        Item(pid, slug, name, categories[cid].slug, top(categories[cid]).slug, brand)
        for pid, slug, name, cid, brand in products
    ]


async def festival_coupons(window_start: datetime, end: datetime) -> list[str]:
    """A coupon for every festival in the window, live from a week before to two days after."""
    codes = []
    async with SessionLocal() as session:
        for day, name in calendar.FESTIVALS.items():
            opens = calendar.ist_midnight_utc(day - timedelta(days=7))
            closes = calendar.ist_midnight_utc(day + timedelta(days=3))
            if closes < window_start or opens > end:
                continue
            code = f"{name.upper()}{day:%y}"
            if await session.scalar(select(Coupon.id).where(Coupon.code == code)):
                continue
            await session.execute(insert(Coupon).values(
                code=code, description=f"{name} sale: 15% off orders over ₹999 (up to ₹750)",
                discount_type=DiscountType.PERCENTAGE, discount_value=15, min_order_amount=999,
                max_discount_amount=750, per_user_limit=2, valid_from=opens, valid_until=closes, is_active=True,
                created_at=opens - timedelta(days=3), updated_at=opens - timedelta(days=3),
            ))
            codes.append(code)
        await session.commit()
    return codes


async def cart_ratio(since: datetime) -> float | None:
    async with SessionLocal() as session:
        rows = dict((await session.execute(
            select(Cart.status, func.count()).where(Cart.created_at >= since).group_by(Cart.status)
        )).all())
    abandoned, converted = rows.get(CartStatus.ABANDONED, 0), rows.get(CartStatus.CONVERTED, 0)
    return abandoned / (abandoned + converted) if abandoned + converted else None


class Simulation:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.rng = random.Random(args.seed)
        self.end = utc_now()
        today = (self.end + IST).date()
        self.first_day = today - timedelta(days=args.days)
        self.window_start = calendar.ist_midnight_utc(self.first_day)
        self.abandon_factor = 1.0

    # ---------- setup ----------

    async def prepare(self) -> None:
        async with SessionLocal() as session:
            staff = dict((await session.execute(select(User.role, func.min(User.id)).where(
                User.role.in_([UserRole.ADMIN, UserRole.SELLER])).group_by(User.role))).all())
            products = await session.scalar(select(func.count()).select_from(Product))
            last = await session.scalar(text("SELECT value FROM site_settings WHERE `key` = :k"), {"k": LAST_RUN})
        if UserRole.ADMIN not in staff or UserRole.SELLER not in staff or not products:
            raise SimulatorError("Run commands.seed_users and commands.seed_catalog first.")
        if last and not self.args.force:
            raise SimulatorError(f"The simulator already ran ({last}). Pass --force to add another run on top.")
        if len(settings.seed_password) < 8:
            raise SimulatorError("Set SEED_PASSWORD (8+ characters) in .env: simulated shoppers log in with it.")
        self.admin_id, self.seller_id = staff[UserRole.ADMIN], staff[UserRole.SELLER]
        self.first_run = not last

    def registration_times(self, count: int) -> list[datetime]:
        """35% joined in the year before the window, the rest during it (slightly more towards the end)."""
        times = []
        span = (self.end - self.window_start).total_seconds()
        for _ in range(count):
            if self.rng.random() < REGISTERED_BEFORE:
                times.append(self.window_start - timedelta(days=self.rng.uniform(1, 365)))
            else:
                times.append(self.window_start + timedelta(seconds=span * self.rng.random() ** 0.85 * 0.97))
        return sorted(times)

    # ---------- one day ----------

    def pick_shopper(self, day_end: datetime) -> Shopper | None:
        pool = [s for s in self.shoppers if s.is_active and s.registered_at < day_end - timedelta(hours=1)]
        return self.rng.choices(pool, weights=[s.weight for s in pool])[0] if pool else None

    def targets(self) -> list[Item]:
        count = self.rng.choices([1, 2, 3], weights=[70, 22, 8])[0]
        picked: list[Item] = []
        while len(picked) < count:
            item = self.stream.popular()
            if item not in picked:
                picked.append(item)
        return picked

    def plan_day(self, day: date) -> list[tuple[datetime, str, Shopper | None]]:
        rng = self.rng
        low, high = self.args.orders_per_day
        day_start, day_end = calendar.ist_midnight_utc(day), calendar.ist_midnight_utc(day + timedelta(days=1))
        share = 1.0
        if day_end > self.end:  # today: only the hours so far
            share = max(0.0, (self.end - day_start) / (day_end - day_start))
        orders = round(rng.randint(low, high) * calendar.multiplier(day) * share)
        abandons = round(orders * ABANDON_TARGET / (1 - ABANDON_TARGET) * self.abandon_factor)
        plans: list[tuple[datetime, str, Shopper | None]] = []
        for kind, count in (("order", orders), ("abandon", abandons), ("browse", round(orders * 0.8)),
                            ("guest", round(orders * 1.2))):
            for _ in range(count):
                shopper = None
                if kind == "order" or kind == "browse" or (kind == "abandon" and rng.random() >= 0.6):
                    shopper = self.pick_shopper(day_end)
                    if shopper is None:
                        continue
                kind_here = "guest_abandon" if kind == "abandon" and shopper is None else kind
                not_before = shopper.registered_at if shopper else None
                moment = calendar.random_moment(rng, day, not_before)
                if moment < self.end - VISIT_ROOM:
                    plans.append((moment, kind_here, shopper))
        plans.sort(key=lambda p: p[0])
        return plans

    async def play_events(self, until: datetime) -> None:
        shop = self.shop
        for event in shop.due(until):
            data = event.data
            if event.kind == "status":
                await shop.move(event.at, data["number"], data["to"], data.get("customer", False),
                                data.get("notes"), data.get("review", False))
            elif event.kind == "retry":
                await shop.checkout(event.at, data["user_id"], data["address_id"], data["has_wallet"], retry=True)
            elif event.kind == "review":
                await shop.review(event.at, data["user_id"], data["item_id"], data["variant_id"])
            elif event.kind == "sweep":
                await shop.sweep(event.at)
            elif event.kind == "restock":
                await shop.restock(event.at)
            elif event.kind == "sale":
                await shop.start_sale(event.at, data["product_ids"], data["ends"])

    async def visit(self, moment: datetime, kind: str, shopper: Shopper | None) -> None:
        rng, stream, shop = self.rng, self.stream, self.shop
        if shopper:
            device, browser = shopper.device, shopper.browser
            if rng.random() < 0.15:  # the same person on another device
                device, browser = rng.choice([("desktop", "Chrome"), ("mobile", "Chrome"), ("mobile", "Safari")])
            pages, searches = rng.randint(10, 50), rng.randint(2, 5)
        else:
            device, browser = rng.choice([("mobile", "Chrome"), ("mobile", "Chrome"), ("desktop", "Chrome"),
                                          ("mobile", "Safari"), ("desktop", "Edge"), ("tablet", "Safari")])
            pages, searches = rng.randint(3, 20), rng.choices([0, 1, 2, 3], weights=[35, 35, 20, 10])[0]
        targets = self.targets() if kind in ("order", "abandon", "guest_abandon") else None
        by_search = targets[0] if targets and kind == "order" and rng.random() < SEARCH_FIRST else None
        result = await stream.visit(
            user_id=shopper.id if shopper else None, start=moment, device=device, browser=browser,
            pages=pages, searches=searches, targets=targets, find_by_search=by_search, checkout=kind == "order",
        )
        if shopper:
            shopper.last_seen = max(shopper.last_seen or result.end, result.end)
        if result.end > self.end:  # cannot happen with VISIT_ROOM, but never write the future
            return
        if kind == "order" and result.add_at and result.order_at:
            assert shopper is not None and targets is not None  # orders are only planned for registered shoppers
            coupon = rng.random() < 0.18
            if await shop.fill_cart(result.add_at, shopper.id, targets, coupon=coupon):
                await shop.checkout(result.order_at, shopper.id, rng.choice(shopper.address_ids), shopper.has_wallet)
        elif kind in ("abandon", "guest_abandon") and result.add_at:
            assert targets is not None  # every abandon visit picks targets
            await shop.abandon(result.add_at, shopper.id if shopper else None, targets)

    # ---------- the run ----------

    async def run(self) -> dict:
        args, rng = self.args, self.rng
        started = time.monotonic()
        await self.prepare()
        print(f"Simulating {self.first_day} to {(self.end + IST).date()} (IST), seed {args.seed}")
        if self.first_run:
            await backdate_catalog(self.window_start, self.end)

        added = await top_up(rng, args.products, self.seller_id, self.window_start)
        async with SessionLocal() as session:
            await search.reindex(session)
            items = await load_items(session)
        print(f"  products: {len(items)} active ({added} added)")

        people = People(rng, args.seed, hash_password(settings.seed_password))
        async with at(self.window_start) as session:
            await people.load_taken(session)
            self.shoppers = await people.create(session, args.users, self.registration_times(args.users), not_after=self.end)
            await session.commit()
        print(f"  shoppers: {len(self.shoppers)} (including duplicate sign-ups)")
        codes = await festival_coupons(self.window_start, self.end)
        if codes:
            print(f"  festival coupons: {', '.join(codes)}")

        weights = zipf_weights(rng, len(items))
        self.stream = Clickstream(rng, items, weights, Searches(rng, items, weights))
        self.shop = shop = Shop(rng, self.admin_id, items, weights, self.end)

        moment = self.window_start + timedelta(minutes=5)
        while moment < self.end:
            shop.schedule(moment, "sweep")
            moment += timedelta(hours=1)
        day = self.first_day
        while day <= (self.end + IST).date():
            shop.schedule(calendar.ist_midnight_utc(day) + timedelta(hours=10), "restock")
            day += timedelta(days=1)
        for when, name in calendar.FESTIVALS.items():
            sale_from = calendar.ist_midnight_utc(when - timedelta(days=7))
            if name == "Diwali" and self.window_start <= sale_from < self.end:
                ids = [i.product_id for i in items if rng.random() < 0.25]
                shop.schedule(sale_from, "sale", product_ids=ids, ends=calendar.ist_midnight_utc(when + timedelta(days=3)))

        day = self.first_day
        while day <= (self.end + IST).date():
            await redis_client.set(abandoned_carts.PAUSE_KEY, "simulator", ex=PAUSE_SECONDS)
            plans = self.plan_day(day)
            for moment, kind, shopper in plans:
                await self.play_events(moment)
                await self.visit(moment, kind, shopper)
                await self.stream.flush()
            await self.play_events(min(self.end, calendar.ist_midnight_utc(day + timedelta(days=1))))
            ratio = await cart_ratio(self.window_start)
            if ratio:  # steer the abandonment rate towards the target
                self.abandon_factor = min(3.0, max(0.3, self.abandon_factor * (ABANDON_TARGET / ratio) ** 0.5))
            label = calendar.festival(day) or ("weekend" if day.weekday() >= 5 else "")
            print(f"  {day} {label:8} visits {len(plans):4}  orders so far {shop.stats.orders:6}  "
                  f"page views {self.stream.counts['page_views']:8}")
            day += timedelta(days=1)
        await self.play_events(self.end)
        await self.stream.flush(force=True)

        await self.finish(people)
        summary = await self.summary(started)
        return summary

    async def finish(self, people: People) -> None:
        rng, shop = self.rng, self.shop
        # Unverified reviews: imported from the old marketplace listing, no order behind them
        members = [s for s in self.shoppers if s.is_active]
        for _ in range(round(shop.stats.reviews * UNVERIFIED_SHARE / (1 - UNVERIFIED_SHARE))):
            shopper = rng.choice(members)
            item = self.stream.popular()
            when = max(shopper.registered_at, self.window_start) + timedelta(days=rng.uniform(0, self.args.days))
            if when < self.end:
                await shop.review(when, shopper.id, None, None, product_id=item.product_id)
        votes = await shop.helpful_votes([s.id for s in members])

        # The wrap-up happens "at" the end of the window too, or it would be dated by the wall clock,
        # up to an hour after the run's end (ratings touch products.updated_at, LAST_RUN its setting row)
        async with at(self.end) as session:
            for (product_id,) in (await session.execute(select(Product.id))).all():
                await reviews.refresh_rating(session, product_id)
            await session.commit()
            # People read most of their notifications a few hours to days later
            await session.execute(text(
                "UPDATE notifications SET is_read = 1, "
                "read_at = LEAST(created_at + INTERVAL FLOOR(1 + RAND(:seed) * 4000) MINUTE, :end), updated_at = read_at "
                "WHERE is_read = 0 AND created_at < :cutoff AND RAND() < 0.7"
            ), {"seed": self.args.seed, "end": self.end, "cutoff": self.end - timedelta(days=3)})
            for shopper in self.shoppers:
                if shopper.last_seen:
                    await session.execute(update(User).where(User.id == shopper.id).values(
                        last_login_at=shopper.last_seen, updated_at=func.greatest(User.updated_at, shopper.last_seen)))
            await site_settings.put(session, LAST_RUN, self.end.isoformat(timespec="seconds") + "Z",
                                    "When commands.simulate_traffic last finished (UTC)", self.admin_id)
            await session.commit()
            await search.reindex(session)
        self.votes = votes

        path = Path(self.args.export_dir) / f"legacy_orders_{(self.end + IST):%Y%m%d}.csv"
        async with SessionLocal() as session:
            self.legacy_rows = await legacy.write_orders(session, rng, path, self.window_start)
        self.legacy_path = path

    async def summary(self, started: float) -> dict:
        shop, counts = self.shop, self.stream.counts
        async with SessionLocal() as session:
            statuses = dict((await session.execute(
                select(Order.status, func.count()).where(Order.created_at >= self.window_start).group_by(Order.status)
            )).all())
            notifications = await session.scalar(select(func.count()).select_from(Notification))
        ratio = await cart_ratio(self.window_start)
        total = sum(statuses.values()) or 1
        result: dict[str, Any] = {
            "end": self.end,
            "orders": sum(statuses.values()), "statuses": {str(k): v for k, v in statuses.items()},
            "page_views": counts["page_views"], "searches": counts["searches"],
            "zero_result_share": round(counts["zero_results"] / max(counts["searches"], 1) * 100, 1),
            "abandonment_rate": round((ratio or 0) * 100, 1), "reviews": shop.stats.reviews, "helpful_votes": self.votes,
            "restocks": shop.stats.restocks, "failed_payments": shop.stats.failed_payments,
            "checkout_errors": shop.stats.checkout_errors, "notifications": notifications,
            "legacy_csv": str(self.legacy_path), "seconds": round(time.monotonic() - started),
        }
        print("\nDone in", result["seconds"], "s")
        print(f"  orders {result['orders']}: " + ", ".join(
            f"{k} {v} ({v / total * 100:.1f}%)" for k, v in sorted(result["statuses"].items(), key=lambda kv: -kv[1])))
        print(f"  carts abandoned {result['abandonment_rate']}% (target 15%), payments declined {shop.stats.failed_payments}")
        print(f"  page views {counts['page_views']}, searches {counts['searches']} ({result['zero_result_share']}% with no results)")
        print(f"  reviews {shop.stats.reviews}, helpful votes {self.votes}, restocks {shop.stats.restocks}")
        print(f"  legacy CSV: {self.legacy_path} ({self.legacy_rows} rows)")
        return result


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--days", type=int, default=90, help="how many days back to simulate (default 90)")
    p.add_argument("--users", type=int, default=500, help="shoppers to create (default 500)")
    p.add_argument("--orders-per-day", type=parse_range, default=(50, 200), help="weekday order range (default 50-200)")
    p.add_argument("--products", type=int, default=210, help="top the catalog up to this many products (default 210)")
    p.add_argument("--seed", type=int, default=42, help="random seed: same seed, same data (default 42)")
    p.add_argument("--export-dir", default="/app/exports", help="where the legacy CSV goes (default /app/exports)")
    p.add_argument("--force", action="store_true", help="run again on top of an earlier run")
    return p


async def simulate(args: argparse.Namespace) -> dict:
    saved_delay = settings.upi_delay_seconds
    settings.upi_delay_seconds = 0  # the mock UPI wait would only slow the run down
    try:
        return await Simulation(args).run()
    finally:
        settings.upi_delay_seconds = saved_delay
        await redis_client.delete(abandoned_carts.PAUSE_KEY)


async def main() -> None:
    args = parser().parse_args()
    try:
        await simulate(args)
    except SimulatorError as error:
        raise SystemExit(str(error)) from None
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
