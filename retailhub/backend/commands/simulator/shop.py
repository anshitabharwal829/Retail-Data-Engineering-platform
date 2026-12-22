"""What shoppers and the store do, through the real services, at simulated times.

Order outcomes, chosen when the order is placed (rates from the brief):
- ~5% cancelled: card payments declined (~1%), customers changing their mind and the
  store cancelling. Cash-on-delivery orders are cancelled far more often than prepaid
  ones, as in Indian e-commerce.
- 2% returned: delivered, return requested within 7 days, received back, then refunded.
- ~3% refunded money overall: the returns plus prepaid orders that were cancelled.
- a few return requests are rejected (the order goes back to delivered, with a reason).
Everything else is processed, shipped and delivered over the next days. Steps that
would fall after "now" do not happen, so recent orders are still on their way.
"""

import heapq
import itertools
import random
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import cast

from sqlalchemy import Table, insert, select

from app.models import (
    ChangeType,
    Coupon,
    OrderItem,
    OrderStatus,
    PaymentMethod,
    Product,
    ProductVariant,
    ReferenceType,
    Review,
    ReviewHelpfulVote,
    User,
    Wallet,
)
from app.services import abandoned_carts, carts, notifications, order_flow, orders, payments, pricing, wishlist
from app.services.inventory import adjust_stock
from commands.simulator.clickstream import Item
from commands.simulator.clock import at
from commands.simulator.people import CITIES

S = OrderStatus
PAYMENT_MIX = {PaymentMethod.COD: 38, PaymentMethod.UPI: 35, PaymentMethod.CARD_MOCK: 20, PaymentMethod.WALLET_MOCK: 7}
CARD_DECLINE = 0.06
RETRY_AFTER_DECLINE = 0.6
CANCEL_COD, CANCEL_PREPAID = 0.07, 0.018
RETURNED, RETURN_REJECTED = 0.02, 0.007
COUPON_SHARE = 0.18
REVIEW_SHARE = 0.25
COPIED_REVIEW = 0.07
UNVERIFIED_SHARE = 0.18

# Reviews are put together from pieces (an opener, one or two details, maybe a closer), so
# ordinary reviews rarely match word for word; the 7% copied ones stand out as they would.
OPENERS = {
    5: ["Excellent product.", "Absolutely love it!", "Superb quality.", "Exceeded my expectations.", "Best purchase this month.",
        "Totally worth the price.", "Five stars, no doubt.", "Really happy with this.", "Fantastic buy.", "Could not be happier.",
        "Brilliant value for money.", "Top quality, as promised."],
    4: ["Good product overall.", "Nice quality for the price.", "Pretty good buy.", "Happy with it, mostly.", "Works well so far.",
        "Decent value for money.", "Good, with small issues.", "Satisfied with the purchase.", "Solid choice.", "Mostly as described."],
    3: ["It is okay.", "Average product.", "Mixed feelings.", "Does the job, nothing special.", "Neither good nor bad.",
        "Fine for occasional use."],
    2: ["Not great.", "Disappointed.", "Below expectations.", "Not worth the price.", "Could be much better."],
    1: ["Very poor quality.", "Waste of money.", "Do not buy.", "Terrible experience.", "Completely disappointed.",
        "Worst purchase this year."],
}
GOOD_DETAILS = [
    "The finish is neat and it feels sturdy.", "Delivery was quicker than promised.", "Packaging was secure and eco-friendly.",
    "Exactly like the photos.", "The colour is even better in person.", "My family uses it every day now.",
    "It arrived a day early.", "Size and fit are spot on.", "Material feels premium.", "Easy to set up and use.",
    "Got it at a great price during the sale.", "Gifted it to my mother and she loved it.", "Second time buying, still consistent.",
    "Customer care answered my question quickly.", "Much better than the one I bought locally.",
]
MIXED_DETAILS = [
    "Delivery took a day longer than promised.", "Slightly smaller than I expected.", "The colour is a bit different from the photo.",
    "Packaging could be better.", "Instructions were confusing.", "Quality is fine but not premium.", "Took some time to get used to.",
    "Good for the price, but don't expect more.",
]
BAD_DETAILS = [
    "Stopped working properly after two weeks.", "The material feels cheap.", "Received a damaged item.",
    "The replacement took ages.", "Looks nothing like the pictures.", "Stitching came apart after one wash.",
    "Box was open when it arrived.", "Customer care did not reply.", "Smells strongly of plastic.", "Missing parts in the box.",
]
RELATIVES = ["mother", "father", "wife", "husband", "sister", "brother", "son", "daughter", "grandmother", "friend", "office"]
CLOSERS = {
    "good": ["Highly recommended.", "Would buy again.", "Go for it.", "Thank you, RetailHub!", "Will order more for friends."],
    "mixed": ["Okay for the price.", "Might try another brand next time.", "Think before buying."],
    "bad": ["Returning it.", "Avoid.", "Not buying from this brand again.", "Asked for a refund."],
}
TITLES = {5: ["Loved it", "Excellent", "Worth every rupee"], 4: ["Good buy", "Nice", "Pretty good"],
          3: ["Okay", "Average"], 2: ["Disappointed", "Not great"], 1: ["Terrible", "Waste of money"]}
STORE_CANCEL_REASONS = ["Item not available at the warehouse", "Address not serviceable", "Suspected duplicate order"]
CUSTOMER_CANCEL_REASONS = ["Ordered by mistake", "Found a better price", "Delivery date too late", "changed my mind"]
RETURN_REASONS = ["Size does not fit", "Damaged in transit", "Not as described", "Quality not as expected"]


def compose_review(rng: random.Random, rating: int) -> str:
    """A review body that fits the stars: an opener, one or two details, maybe a word about the shopper and a closer."""
    mood = "good" if rating >= 4 else "mixed" if rating == 3 else "bad"
    if mood == "good":
        pool = GOOD_DETAILS if rating == 5 else GOOD_DETAILS[:10] + MIXED_DETAILS
    else:
        pool = MIXED_DETAILS if mood == "mixed" else BAD_DETAILS
    parts = [rng.choice(OPENERS[rating]), *rng.sample(pool, rng.choice([1, 2, 2]))]
    if rng.random() < 0.7:  # a word about the shopper: who it was for, how long, where
        parts.insert(rng.randint(1, len(parts)), rng.choice([
            f"Bought it for my {rng.choice(RELATIVES)}.",
            f"Using it for {rng.randint(2, 9)} {rng.choice(['days', 'weeks'])} now.",
            f"Delivered to {rng.choice(CITIES)[0]}.",
        ]))
    if rng.random() < 0.6:
        parts.append(rng.choice(CLOSERS[mood]))
    return " ".join(parts)


def review_title(rng: random.Random, rating: int) -> str | None:
    return rng.choice(TITLES[rating]) if rng.random() < 0.8 else None


def shout(body: str) -> str:
    """The sloppy copy: same text, last full stop swapped for "!!"."""
    return body.rstrip(".!") + "!!"


@dataclass(order=True)
class Event:
    at: datetime
    seq: int
    kind: str = field(compare=False)
    data: dict = field(compare=False, default_factory=dict)


@dataclass
class Stats:
    orders: int = 0
    failed_payments: int = 0
    abandoned_sessions: int = 0
    checkout_errors: int = 0
    reviews: int = 0
    restocks: int = 0
    by_outcome: dict = field(default_factory=dict)


class Shop:
    def __init__(self, rng: random.Random, admin_id: int, items: list[Item], weights: list[float], end: datetime):
        self.rng = rng
        self.admin_id = admin_id
        self.items = items
        self.weights = weights
        self.end = end  # the real "now": nothing is simulated after it
        self.queue: list[Event] = []
        self.seq = itertools.count()
        self.stats = Stats()
        self.delivered_lines: list[tuple[int, int, int, datetime]] = []  # user, product, order_item, delivered
        self.review_bodies: dict[int, list[tuple[str, str | None]]] = {}
        self.reviewed: set[tuple[int, int]] = set()

    # ---------- the event queue ----------

    def schedule(self, moment: datetime, kind: str, **data) -> None:
        if moment <= self.end:
            heapq.heappush(self.queue, Event(moment, next(self.seq), kind, data))

    def due(self, until: datetime):
        while self.queue and self.queue[0].at < until:
            yield heapq.heappop(self.queue)

    # ---------- carts and orders ----------

    async def _variant(self, session, item: Item) -> int | None:
        rows = (await session.execute(
            select(ProductVariant.id).where(ProductVariant.product_id == item.product_id, ProductVariant.is_active,
                                            ProductVariant.stock_quantity > 0)
        )).scalars().all()
        return self.rng.choice(rows) if rows else None

    async def fill_cart(self, moment: datetime, user_id: int | None, items: list[Item], coupon: bool) -> bool:
        """Put the items in the shopper's cart (a guest gets a new guest cart). False if nothing was in stock."""
        async with at(moment) as session:
            user = await session.get(User, user_id) if user_id else None
            resolved = await carts.resolve(session, user, None, create=True)
            assert resolved.cart is not None  # create=True always gives a cart
            added = 0
            for item in items:
                variant_id = await self._variant(session, item)
                if variant_id is None:
                    continue
                quantity = self.rng.choices([1, 2, 3], weights=[82, 14, 4])[0]
                try:
                    await carts.add_quantity(session, resolved.cart, variant_id, quantity, cap=True)
                    added += 1
                except carts.CartError:
                    continue
                if user and self.rng.random() < 0.05:  # saved it for later as well
                    await wishlist.add(session, user, variant_id)
            if added and coupon and user:
                await self._try_coupon(session, resolved.cart, user)
            await session.commit()
            return added > 0

    async def _try_coupon(self, session, cart, user) -> None:
        now = pricing.utc_now()
        codes = list(await session.scalars(select(Coupon).where(Coupon.is_active)))
        self.rng.shuffle(codes)
        for coupon in codes[:4]:
            if coupon.valid_until and coupon.valid_until < now or coupon.valid_from and coupon.valid_from > now:
                continue
            cart.coupon_id = coupon.id
            quote, _ = await carts.quote_cart(session, cart, user)
            if not quote.coupon_error:
                return
        cart.coupon_id = None

    def _method(self, has_wallet: bool) -> PaymentMethod:
        mix = {m: w for m, w in PAYMENT_MIX.items() if has_wallet or m != PaymentMethod.WALLET_MOCK}
        return self.rng.choices(list(mix), weights=list(mix.values()))[0]

    async def checkout(self, moment: datetime, user_id: int, address_id: int, has_wallet: bool,
                       method: PaymentMethod | None = None, retry: bool = False) -> str | None:
        """Place the order for what is in the cart. Returns the order number, or None."""
        method = method or self._method(has_wallet)
        async with at(moment) as session:
            user = await session.get(User, user_id)
            cart = await carts.find_active(session, user_id=user_id)
            if cart is None or not cart.items:
                return None
            quote, lines = await carts.quote_cart(session, cart, user)
            if lines.problems or quote.coupon_error:  # sold out meanwhile, or the coupon no longer applies
                for item in list(cart.items):
                    if item.id in lines.problems:
                        await carts.remove(session, cart, item.id)
                cart.coupon_id = None
                await session.flush()
                quote, lines = await carts.quote_cart(session, cart, user)
                if not cart.items:
                    await session.commit()
                    return None
            if method == PaymentMethod.WALLET_MOCK:
                wallet = await session.get(Wallet, user_id)
                if wallet is None or wallet.balance < quote.total:
                    method = PaymentMethod.UPI
            card = None
            if method == PaymentMethod.CARD_MOCK:
                card = payments.TEST_CARD_DECLINE if self.rng.random() < CARD_DECLINE else payments.TEST_CARD_SUCCESS
            request = orders.CheckoutRequest(
                shipping_address_id=address_id, billing_address_id=None, payment_method=method, card_number=card,
                notes=None, expected_total=quote.total, idempotency_key=secrets.token_hex(16),
            )
            await session.commit()
            assert user is not None  # simulated shoppers are real users
            try:
                order, _ = await orders.place_order(session, user, request)
            except orders.CheckoutError:
                self.stats.checkout_errors += 1
                return None
            number, status = order.order_number, order.status
        self.stats.orders += 1
        if status == S.CANCELLED:  # card declined: the items went back to the cart
            self.stats.failed_payments += 1
            self._count("payment_failed")
            if not retry and self.rng.random() < RETRY_AFTER_DECLINE:
                self.schedule(moment + timedelta(minutes=self.rng.uniform(2, 15)), "retry",
                              user_id=user_id, address_id=address_id, has_wallet=has_wallet)
            return number
        self._plan(number, moment, method)
        return number

    def _count(self, outcome: str) -> None:
        self.stats.by_outcome[outcome] = self.stats.by_outcome.get(outcome, 0) + 1

    def _plan(self, number: str, placed: datetime, method: PaymentMethod) -> None:
        """Decide what will happen to this order and queue the steps."""
        rng = self.rng
        h = lambda low, high: timedelta(hours=rng.uniform(low, high))  # noqa: E731
        processing = placed + h(1, 20)
        cancel = CANCEL_COD if method == PaymentMethod.COD else CANCEL_PREPAID
        roll = rng.random()
        if roll < cancel:
            if rng.random() < 0.65:
                self._count("cancelled_by_customer")
                when = placed + h(0.2, 18)
                if when > processing:
                    self.schedule(processing, "status", number=number, to=S.PROCESSING)
                self.schedule(when, "status", number=number, to=S.CANCELLED, customer=True, notes=rng.choice(CUSTOMER_CANCEL_REASONS))
            else:
                self._count("cancelled_by_store")
                self.schedule(processing, "status", number=number, to=S.PROCESSING)
                self.schedule(processing + h(1, 12), "status", number=number, to=S.CANCELLED, notes=rng.choice(STORE_CANCEL_REASONS))
            return
        shipped = processing + h(10, 40)
        delivered = shipped + h(24, 120)
        self.schedule(processing, "status", number=number, to=S.PROCESSING)
        self.schedule(shipped, "status", number=number, to=S.SHIPPED)
        self.schedule(delivered, "status", number=number, to=S.DELIVERED, review=True)
        roll = rng.random()
        if roll < RETURNED + RETURN_REJECTED:
            asked = delivered + h(20, 150)
            self.schedule(asked, "status", number=number, to=S.REFUND_REQUESTED, customer=True, notes=rng.choice(RETURN_REASONS))
            if roll < RETURNED:
                self._count("returned")
                back = asked + h(48, 120)
                self.schedule(back, "status", number=number, to=S.RETURNED)
                self.schedule(back + h(24, 72), "status", number=number, to=S.REFUNDED)
            else:
                self._count("return_rejected")
                self.schedule(asked + h(24, 72), "status", number=number, to=S.DELIVERED, notes="Return rejected: item was used")
        else:
            self._count("delivered")

    async def move(self, moment: datetime, number: str, to: OrderStatus, customer: bool = False,
                   notes: str | None = None, review: bool = False) -> None:
        async with at(moment) as session:
            order = await order_flow.lock_order(session, number)
            if order is None or (to not in order_flow.ADMIN_MOVES[order.status]):
                return  # e.g. a cancellation planned for an order that already moved on
            actor = await session.get(User, order.user_id if customer else self.admin_id)
            assert actor is not None  # the order's customer or the simulator's admin
            try:
                await order_flow.change_status(session, number, to, actor, notes, as_customer=customer)
            except order_flow.OrderFlowError:
                await session.rollback()
                return
            lines = [(order.user_id, item.id, item.variant_id) for item in order.items]
            await session.commit()
        if review and to == S.DELIVERED:
            for user_id, item_id, variant_id in lines:
                if self.rng.random() < REVIEW_SHARE:
                    self.schedule(moment + timedelta(days=self.rng.uniform(1, 20)), "review",
                                  user_id=user_id, item_id=item_id, variant_id=variant_id)

    async def abandon(self, moment: datetime, user_id: int | None, items: list[Item]) -> None:
        if await self.fill_cart(moment, user_id, items, coupon=False):
            self.stats.abandoned_sessions += 1

    async def sweep(self, moment: datetime) -> None:
        async with at(moment) as session:
            await abandoned_carts.mark_abandoned(session, moment)
            await session.commit()

    # ---------- the warehouse and the price list ----------

    async def restock(self, moment: datetime) -> None:
        """The daily delivery: about half the low-stock variants are refilled (the rest wait),
        which also tells wishlisters an item is back."""
        async with at(moment) as session:
            low = (await session.execute(
                select(ProductVariant.id).where(ProductVariant.is_active,
                                                ProductVariant.stock_quantity <= ProductVariant.low_stock_threshold)
            )).scalars().all()
            for variant_id in sorted(v for v in low if self.rng.random() < 0.5):
                await adjust_stock(session, variant_id, self.rng.randint(30, 150), ChangeType.RESTOCK,
                                   ReferenceType.SYSTEM, notes="supplier delivery")
                self.stats.restocks += 1
            await session.commit()

    async def start_sale(self, moment: datetime, product_ids: list[int], ends: datetime) -> None:
        """A festival sale on products without one; wishlisters get a price-drop notice."""
        async with at(moment) as session:
            for product_id in product_ids:
                product = await session.get(Product, product_id)
                if product is None or product.sale_price is not None:
                    continue
                variants = list(await session.scalars(select(ProductVariant).where(ProductVariant.product_id == product_id)))
                before = {v.id: pricing.current_price(product, v, moment) for v in variants}
                cut = Decimal(str(self.rng.choice([0.75, 0.8, 0.85, 0.9])))
                product.sale_price = (product.base_price * cut).quantize(Decimal("1")) - Decimal("1")
                product.sale_start, product.sale_end = moment, ends
                after = {v.id: pricing.current_price(product, v, moment) for v in variants}
                await notifications.price_drops(session, product, before, after)
            await session.commit()

    # ---------- reviews ----------

    def _review_text(self, rating: int) -> tuple[str, str | None]:
        earlier = self.review_bodies.setdefault(rating, [])
        if earlier and self.rng.random() < COPIED_REVIEW:  # copied from an earlier review with the same stars
            body, title = self.rng.choice(earlier)
            return (body if self.rng.random() < 0.6 else shout(body)), title
        body, title = compose_review(self.rng, rating), review_title(self.rng, rating)
        earlier.append((body, title))
        return body, title

    def _rating(self) -> int:
        return self.rng.choices([5, 4, 3, 2, 1], weights=[46, 30, 9, 5, 10])[0]

    async def review(self, moment: datetime, user_id: int, item_id: int | None, variant_id: int | None,
                     product_id: int | None = None) -> None:
        async with at(moment) as session:
            if product_id is None:
                product_id = await session.scalar(select(ProductVariant.product_id).where(ProductVariant.id == variant_id))
                assert product_id is not None  # the variant was just bought
            if (user_id, product_id) in self.reviewed:
                return
            existing = await session.scalar(select(Review.id).where(Review.user_id == user_id, Review.product_id == product_id))
            if existing:
                return
            rating = self._rating()
            body, title = self._review_text(rating)
            await session.execute(insert(Review).values(
                user_id=user_id, product_id=product_id, order_item_id=item_id, rating=rating, title=title, body=body,
                is_verified_purchase=item_id is not None, created_at=moment, updated_at=moment,
            ))
            await session.commit()
        self.reviewed.add((user_id, product_id))
        self.stats.reviews += 1

    async def helpful_votes(self, user_ids: list[int]) -> int:
        """Other shoppers mark some reviews helpful, after they were written."""
        votes = 0
        async with at(self.end) as session:
            reviews = (await session.execute(select(Review.id, Review.user_id, Review.created_at))).all()
            for review_id, author, written in reviews:
                count = min(int(self.rng.paretovariate(1.6)) - 1, 25)
                voters = {v for v in self.rng.sample(user_ids, min(len(user_ids), count + 3)) if v != author}
                rows = []
                for voter in list(voters)[:count]:
                    when = min(self.end, written + timedelta(days=self.rng.uniform(0.1, 30)))
                    rows.append({"review_id": review_id, "user_id": voter, "created_at": when})
                if rows:
                    await session.execute(insert(ReviewHelpfulVote), rows)
                    await session.execute(
                        cast(Table, Review.__table__).update().where(Review.id == review_id).values(helpful_count=len(rows))
                    )
                    votes += len(rows)
            await session.commit()
        return votes

    async def order_item_product(self, session, item_id: int) -> int | None:
        return await session.scalar(
            select(ProductVariant.product_id).join(OrderItem, OrderItem.variant_id == ProductVariant.id).where(OrderItem.id == item_id)
        )
