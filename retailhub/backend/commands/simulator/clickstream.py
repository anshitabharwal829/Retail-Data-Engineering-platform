"""Page views and searches for simulated visits, written in bulk.

One visit = one browser session: a landing page (with UTM tags and an outside
referrer when it came from an ad, a social post or an email), browsing, searches,
and for shoppers the product pages, cart and checkout. Only the landing page view
carries utm_* (as in real tracking, where the tags are on the first URL only), so
attributing a whole session is left to the pipeline. 20% of visits by members start
signed out and sign in at the cart: the first page views have no user_id.

Search result counts and the products clicked come from the real search index.
"""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import insert

from app.database import SessionLocal
from app.models import DeviceType, PageType, PageView, SearchLog
from app.services import search

ZERO_RESULT_SHARE = 0.20
CLICK_SHARE = 0.45
LATE_LOGIN = 0.20
# Things people look for that this shop does not sell (checked against the index)
NOT_SOLD = [
    "iphone 15", "nike air max", "ps5", "samsung galaxy s24", "air fryer", "rolex", "lego technic", "macbook",
    "kindle", "dyson", "gaming chair", "4k tv", "puma shoes", "adidas", "boat earbuds", "redmi note 13", "oneplus",
    "xbox", "hp printer", "philips trimmer", "bajaj mixer", "tupperware", "parker", "smartwatch", "refrigerator",
    "washing machine", "ac 1.5 ton", "geyser", "school bag", "diapers", "baby food", "dog food", "car charger",
    "helmet isi", "saree blouse readymade", "jeans 32", "gold chain", "silver coin", "tv remote", "pressure cooker 5l",
]
UTM = [  # (weight, source, medium, campaigns, referrer)
    (38, None, None, None, None),
    (24, None, None, None, "https://www.google.com/"),
    (14, "google", "cpc", ["brand_search", "always_on", "festive_offers"], "https://www.google.com/"),
    (7, "facebook", "social", ["festive_offers", "new_arrivals"], "https://m.facebook.com/"),
    (5, "instagram", "social", ["reels_promo", "new_arrivals"], "https://l.instagram.com/"),
    (8, "newsletter", "email", ["weekly_deals", "cart_reminder"], None),
    (4, "whatsapp", "referral", ["share"], None),
]
MEDIAN_SECONDS = {"home": 12, "category": 20, "product": 40, "search": 10, "cart": 25, "checkout": 45, "other": 15}


@dataclass
class Item:
    product_id: int
    slug: str
    name: str
    category_slug: str
    top_slug: str
    brand: str | None


@dataclass
class Visit:
    add_at: datetime | None  # items went into the cart
    order_at: datetime | None  # "Place order" was pressed
    end: datetime


def typed(rng: random.Random, text: str) -> str:
    """How people type: mostly lower case, sometimes Title or CAPS, a stray space, a typo."""
    roll = rng.random()
    out = text.lower() if roll < 0.7 else text.title() if roll < 0.9 else text.upper()
    words = out.split()
    if words and rng.random() < 0.12 and len(words[-1]) >= 6:  # one typo (the index forgives one)
        w = words[-1]
        i = rng.randrange(1, len(w) - 1)
        words[-1] = w[:i] + w[i + 1:]
    out = " ".join(words)
    return out + " " if rng.random() < 0.05 else out


class Searches:
    """Real counts and hits from the search index, cached per (query, filters).

    Queries are as popular as what they find: a word shared by many popular products
    ("kurta") is typed far more often than one rare brand, so the top queries look like
    a real shop's. Queries for things the shop does not sell follow a power law too
    (many people want an iPhone, few want a geyser)."""

    def __init__(self, rng: random.Random, items: list[Item], weights: list[float] | None = None):
        self.rng = rng
        self.cache: dict[tuple, tuple[int, list[int]]] = {}
        order = list(NOT_SOLD)
        rng.shuffle(order)
        self.zero_pool = {text: 1 / rank for rank, text in enumerate(order, 1)}
        words: dict[str, float] = {}
        for item, weight in zip(items, weights or [1.0] * len(items), strict=True):
            parts = item.name.replace(":", "").split()
            candidates = [parts[-1], " ".join(parts[-2:])]
            if item.brand:
                candidates += [item.brand, f"{item.brand} {parts[-1]}"]
            for word in candidates:
                words[word] = words.get(word, 0.0) + weight / len(candidates)
        self.found_pool = words

    async def run(self, query: str, filters: dict) -> tuple[int, list[int]]:
        key = (query.strip().lower(), tuple(sorted(filters.items())))
        if key not in self.cache:
            try:
                ids, total, _ = await search.search(
                    q=query.strip(), category_slug=filters.get("category"), brands=[], min_price=None, max_price=None,
                    in_stock=bool(filters.get("in_stock")), sort=filters.get("sort"), limit=24, offset=0,
                )
            except search.SearchUnavailable:
                ids, total = [], 0
            self.cache[key] = (total, ids)
        return self.cache[key]

    async def pick(self, want_results: bool) -> tuple[str, dict, int, list[int]]:
        """A query (as typed), its filters, the result count and the hits."""
        for _ in range(30):
            if want_results:
                text = self.rng.choices(list(self.found_pool), weights=list(self.found_pool.values()))[0]
                roll = self.rng.random()
                filters = {} if roll < 0.75 else {"in_stock": True} if roll < 0.88 else {"sort": "price_asc"}
            else:
                text, filters = self.rng.choices(list(self.zero_pool), weights=list(self.zero_pool.values()))[0], {}
            query = typed(self.rng, text)
            total, ids = await self.run(query, filters)
            if (total > 0) == want_results:
                return query, filters, total, ids
            if not want_results:  # the index found something after all: never use it as a zero query
                self.zero_pool.pop(text, None)
        return query, filters, total, ids


class Clickstream:
    def __init__(self, rng: random.Random, items: list[Item], weights: list[float], searches: Searches):
        self.rng = rng
        self.items = items
        self.weights = weights
        self.by_id = {i.product_id: i for i in items}
        self.searches = searches
        self.views: list[dict] = []
        self.logs: list[dict] = []
        self.counts = {"page_views": 0, "searches": 0, "zero_results": 0}

    def popular(self) -> Item:
        return self.rng.choices(self.items, weights=self.weights)[0]

    def _seconds(self, kind: str) -> int:
        return max(2, int(self.rng.lognormvariate(0, 0.8) * MEDIAN_SECONDS[kind]))

    async def visit(
        self,
        *,
        user_id: int | None,
        start: datetime,
        device: str,
        browser: str,
        pages: int,
        searches: int,
        targets: list[Item] | None = None,
        find_by_search: Item | None = None,
        checkout: bool = False,
    ) -> Visit:
        rng = self.rng
        session_id = f"sim-{rng.getrandbits(64):016x}"
        _, source, medium, campaigns, referrer = rng.choices(UTM, weights=[u[0] for u in UTM])[0]
        campaign = rng.choice(campaigns) if campaigns else None
        signed_in_from: int | None = 0
        if user_id is not None and targets and rng.random() < LATE_LOGIN:
            signed_in_from = None  # set when the cart opens

        steps: list[tuple] = []  # (kind, identifier, search)
        landing = rng.choices(["home", "category", "product"], weights=[50, 25, 25])[0]
        first = self.popular()
        steps.append(("home", None, None) if landing == "home" else ("category", first.category_slug, None)
                     if landing == "category" else ("product", first.slug, None))

        targets = targets or []
        fixed = len(targets) + (1 if targets else 0) + (3 if checkout else 0)
        browse: list[tuple] = []
        for _ in range(max(0, pages - 1 - fixed - searches)):
            kind = rng.choices(["product", "category", "home", "other"], weights=[55, 28, 5, 12])[0]
            item = self.popular()
            browse.append((kind, item.slug if kind == "product" else item.category_slug if kind == "category"
                           else None if kind == "home" else rng.choice(["account", "wishlist", "orders", "help"]), None))
        for _ in range(searches - (1 if find_by_search else 0)):
            want = rng.random() >= ZERO_RESULT_SHARE
            query, filters, total, ids = await self.searches.pick(want)
            clicked = None
            if ids and rng.random() < CLICK_SHARE:
                clicked = rng.choices(ids[:8], weights=[1 / (n + 1) for n in range(len(ids[:8]))])[0]
            position = rng.randint(0, len(browse))
            block: list[tuple] = [("search", query, (query, filters, total, clicked))]
            if clicked and clicked in self.by_id:
                block.append(("product", self.by_id[clicked].slug, None))
            browse[position:position] = block
        steps += browse

        for item in targets:
            if item is find_by_search:
                last_word = item.name.replace(":", "").split()[-1]
                text = last_word if rng.random() < 0.5 else f"{item.brand or ''} {item.name.split()[-1]}".strip()
                query = typed(rng, text)
                total, ids = await self.searches.run(query, {})
                clicked = item.product_id if item.product_id in ids else None
                steps.append(("search", query, (query, {}, total, clicked)))
            elif rng.random() < 0.5:
                steps.append(("category", item.category_slug, None))
            steps.append(("product", item.slug, "target"))
        if targets:
            steps.append(("cart", None, "cart"))
        if checkout:
            steps += [("checkout", "address", None), ("checkout", "payment", "pay"), ("other", "order-confirmation", None)]

        now = start
        previous = None
        visit = Visit(None, None, start)
        for n, (kind, identifier, extra) in enumerate(steps):
            if extra == "cart" and signed_in_from is None:
                signed_in_from = n
            seconds = self._seconds(kind)
            last = n == len(steps) - 1
            row_user = user_id if signed_in_from is not None and n >= signed_in_from else None
            self.views.append({
                "user_id": row_user, "session_id": session_id, "page_type": PageType(kind), "page_identifier": identifier,
                "referrer_url": referrer if n == 0 else previous,
                "utm_source": source if n == 0 else None, "utm_medium": medium if n == 0 else None,
                "utm_campaign": campaign if n == 0 else None,
                "device_type": DeviceType(device), "browser": browser,
                "duration_seconds": None if last and rng.random() < 0.5 else seconds,
                "created_at": now, "updated_at": now + timedelta(seconds=seconds),
            })
            if kind == "search":
                query, filters, total, clicked = extra
                self.logs.append({
                    "user_id": row_user, "session_id": session_id, "query_text": query[:200],
                    "filters_applied": filters or None, "results_count": total, "clicked_product_id": clicked,
                    "created_at": now, "updated_at": now + timedelta(seconds=seconds if clicked else 0),
                })
                self.counts["searches"] += 1
                self.counts["zero_results"] += total == 0
            if extra == "target":
                visit.add_at = now + timedelta(seconds=seconds * 0.8)
            if extra == "pay":
                visit.order_at = now + timedelta(seconds=seconds)
            previous = {"home": "/", "category": f"/category/{identifier}", "product": f"/product/{identifier}",
                        "search": f"/search?q={identifier}", "cart": "/cart", "checkout": "/checkout"}.get(kind, f"/{identifier or ''}")
            now += timedelta(seconds=seconds + rng.uniform(1, 4))
        self.counts["page_views"] += len(steps)
        visit.end = now
        return visit

    async def flush(self, force: bool = False) -> None:
        if not force and len(self.views) < 5000:
            return
        async with SessionLocal() as session:
            for start in range(0, len(self.views), 5000):
                await session.execute(insert(PageView), self.views[start:start + 5000])
            for start in range(0, len(self.logs), 5000):
                await session.execute(insert(SearchLog), self.logs[start:start + 5000])
            await session.commit()
        self.views.clear()
        self.logs.clear()
