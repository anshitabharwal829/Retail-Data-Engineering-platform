# Traffic simulator

```bash
docker compose exec backend python -m commands.simulate_traffic --days 90 --users 500 --orders-per-day 50-200
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--days` | 90 | How many days back from now to simulate (IST days, today up to now) |
| `--users` | 500 | Shoppers to create (plus about 3% duplicate sign-ups) |
| `--orders-per-day` | 50-200 | Order range for a normal weekday |
| `--products` | 210 | Add generated products until the catalog has this many |
| `--seed` | 42 | Same seed, same data |
| `--export-dir` | `/app/exports` | Where the legacy CSV goes (`backend/exports/` on your machine) |
| `--force` | off | Run again on top of an earlier run |

Run `seed_users` and `seed_catalog` first. A run takes about an hour at the default
sizes. Most of that time is real database work, because every order goes through
the real services.

## How it works

The simulator does not call the HTTP API, because a request cannot be dated in the
past. It calls the same service functions the API uses (carts, checkout, payments,
order status changes, stock, notifications, search) at a simulated "now":

- **Python's clock.** `app.utils.time.utc_now()` can be moved for a block of code
  (`clock_at`). Sale prices, coupon validity, return windows and order numbers all
  read it.
- **MySQL's clock.** `SET @@session.timestamp` moves `CURRENT_TIMESTAMP` for one
  connection, so `created_at`/`updated_at` defaults and `ON UPDATE` follow it. Each
  simulated action holds one connection for its whole transaction
  (`commands/simulator/clock.py`).

Because of this, the business rules hold in the simulated data just as in live
data:
- every stock change is in `inventory_logs`;
- every status change is in `order_status_history`;
- carts are abandoned by the same 30-minute rule;
- stock never goes negative.

Page views and search logs are written in bulk with explicit timestamps, since they
have no rules to enforce.

The day loop, for each IST day:

1. Choose the day's orders: a random number in the range, ×1.4 on Saturday and
   Sunday, ×3 from Dhanteras to the day after Diwali and around Holi.
2. Turn them into visits by shoppers. Frequent shoppers are chosen more often
   (log-normal weights), and a shopper never appears before they registered.
3. Add three more kinds of visit:
   - visits that fill a cart and leave (60% of them by guests);
   - visits by members who only browse;
   - guest visits.
4. Play the visits in time order, together with the queued events:
   - order status steps;
   - reviews;
   - an hourly abandoned-cart sweep;
   - a daily restock at 10:00 IST;
   - the Diwali sale, which starts a week before Diwali on about 25% of products and
     sends price-drop notices to wishlisters.

The number of abandoning visits is adjusted each day so that abandoned ÷ (abandoned +
converted) carts stays near 15%. The API's own sweep is paused (Redis key
`abandoned-carts:paused`) while the simulator runs, and the mock UPI wait is
skipped.

At the end the simulator:
- adds unverified reviews (imports from an old marketplace listing) and helpful votes;
- recomputes product ratings and rebuilds the search index;
- marks most older notifications read;
- sets `last_login_at`;
- writes the legacy CSV;
- records `simulator_last_run` in `site_settings`.

On the first run, seed data inserted today (categories, products, stock, coupons,
staff accounts) is re-dated to before the window, so no order is older than its
product.

## What it creates

| Area | Behaviour |
| --- | --- |
| Shoppers | Indian names (Faker `en_IN`), 39 cities with real PIN prefixes, weighted by population. 35% registered in the year before the window, the rest during it. 25% have a mock wallet. 1% are deactivated. Each has a usual device and browser. |
| Products | The seed catalog topped up to 210 products across every leaf category, with variants, opening stock (5% start sold out) and placeholder images. |
| Popularity | Power law (Zipf, exponent 1.1): a few products sell most units. |
| Orders | Payment mix COD 38%, UPI 35%, card 20%, wallet 7% for shoppers who have a wallet (about 1.5% of all orders, see below); shoppers without one split the same way over COD, UPI and card. 6% of card payments are declined, and 60% of those customers retry. 18% of carts try a coupon (including a coupon for each festival in the window, such as `DIWALI26`). |
| Lifecycle | Processing within 1–20 hours, shipped 10–40 hours later, delivered 1–5 days after that. Steps that would fall after now have not happened yet, so recent orders are still on their way. |
| Cancellations | About 5% of orders, counting the declined cards. COD orders are cancelled about 4x more often than prepaid ones. 65% are cancelled by the customer, the rest by the store, with a reason. |
| Returns | 2% of orders: a return is requested 1–6 days after delivery, the item comes back, then it is refunded. Another 0.7% of requests are rejected (back to delivered, with a note). |
| Refunds | About 3% of orders end with `payment_status = refunded`: the returns, plus prepaid orders that were cancelled. |
| Abandonment | About 15% of carts, by members and guests. A member who comes back within 30 days gets the old cart back, so some abandoned carts are later recovered. |
| Reviews | About 25% of delivered lines get a review 1–20 days later. Ratings are mostly 4–5 stars, with about 10% 1-star. Texts are built from sentence pieces, so ordinary reviews rarely match; 7% copy an earlier review with the same stars, word for word or with a sloppy "!!" ending. About 18% are unverified. |
| Page views | 10–50 per member visit, 3–20 per guest visit. Landing pages carry UTM tags (Google Ads, Facebook, Instagram, newsletter, WhatsApp) or an outside referrer. Durations are log-normal per page type, and half of the last pages have none (the tab was closed). 20% of member visits sign in only at the cart, so their first page views have no `user_id`. 15% of member visits use another device. |
| Searches | 2–5 per member visit, 0–3 per guest visit. Queries are as popular as the products they find (a word shared by many best-sellers is typed most). 20% are for things the shop does not sell, checked against the real index, so the result count is 0; these follow a power law too. Queries vary in case, with stray spaces and some typos. 45% of searches with results open one, mostly from near the top. About 35% of orders start from a search for the product. |
| Traffic shape | Evening peak (7–10 pm IST), quiet nights, more traffic at weekends and festivals. |

## Measured: the default run

Development database, 2026-09-23 to 2026-12-22 IST, seed 42, `--days 90 --users 500 --orders-per-day 50-200`.
It took 54 minutes.

| Measure | Target | Result |
| --- | --- | --- |
| Orders | 50–200 a weekday, ×1.4 weekends, ×3 festivals | 13,512. Average per day: 118 on weekdays, 176 at weekends (1.5×), 359 in the Diwali window (3.0×) |
| Cancelled | about 5% | 5.0% (including 1.2% declined card payments) |
| Returned | 2% | 1.8% (a few returns were still in progress) |
| Payment refunded | about 3% | 2.8% |
| Cart abandonment | 15% | 14.9%, and 1,256 recovered carts |
| Payment mix | COD about 40 / UPI 37 / card 21 / wallet 1.5 | COD 40.3 / UPI 37.0 / card 21.1 / wallet 1.5 |
| Popularity | power law | the best-selling product has 19.8% of all units |
| Page views | 10–50 per member visit | 1,050,659 in total, 31.5 per member visit |
| Searches | 20% with no results | 111,360 searches, 19.2% with no results, 48% click-through |
| Reviews | mostly 4–5 stars, some 1-star | 3,329 reviews: 75.9% are 4–5 stars, 9.9% are 1-star, 9.2% are unverified |
| Wrong phone format / no phone | 5% / 8% | 5.4% / 9.1% of customers |
| Email domain typos | 3% | 2.7% |
| Duplicate people | 3% | 14 pairs (same phone, respelled name) |
| No `address_line_2` | 10–15% | 12.7% |
| City not in Title Case | mixed | 27.2% |
| No description | some | 10.5% of all products (12.2% of generated ones) |

Notes on this run:
- **Wallet share.** The 7 in the mix only applies to the quarter of shoppers who have a wallet, so it comes to about
  1.75% of orders. Some of those wallets (₹500–15,000) are short of the order total, and those checkouts fall back to
  UPI, which brings it to about 1.5%. That is the intended rate: a mock wallet is a niche way to pay, and the target
  above is stated as the share of all orders. The shoppers without a wallet are why COD, UPI and card each sit a little
  above their weights.
- **Review texts.** The run used the first version of the review texts, a small fixed list, so 99% of texts repeated.
  They were rewritten afterwards with the current generator by `python -m commands.rewrite_review_texts --apply`
  (body and title only; ids, ratings, people, products and timestamps unchanged). 233 reviews (7.0%) are copies of an
  earlier review with the same stars: 135 word for word, 98 with a "!!" ending. Another 25 (0.75%) repeat an earlier
  text by chance.
- **Re-dated rows.** It also dated a few rows in the future: 3 duplicate sign-ups and 9 later addresses. These were
  re-dated by hand to times between the person's sign-up and the end of the run, and the simulator no longer does
  this. Its wrap-up step (product ratings and the last-run setting) was also dated by the wall clock, 54 minutes
  after the end of the window: those 207 rows were moved to the end of the window, and the wrap-up now runs "at" it.

## Deliberately messy data

These problems are there for the data pipeline (phase B) to find and clean:

| Problem | Where | Rate |
| --- | --- | --- |
| Phone in a wrong format (`+91 98765 43210`, `098765…`, `9876543210.0`, 9 or 11 digits) | `users.phone`, `addresses.phone` | 5% |
| No phone | `users.phone` | 8% |
| Email domain typo (`gmai.com`, `yaho.com`, `outlok.com`, …) | `users.email` | 3% |
| City in mixed case (`mumbai`, `MUMBAI`, `Mumbai`) | `addresses.city` | about 28% |
| Duplicate person: signed up again 3–60 days later with a slightly different spelling, same phone and home city | `users` | 3% |
| No `address_line_2` | `addresses` | 12% |
| No description / no short description | `products` | 15% / 5% of generated products |
| Copied review text | `reviews.body` | 7% |
| Mixed date formats (ISO UTC, ISO +05:30, IST without zone, `DD/MM/YYYY`, US `MM/DD/YYYY hh:mm AM`, `DD-Mon-YYYY`, Unix seconds) | `backend/exports/legacy_orders_*.csv` | every row picks one |

The simulator writes the shopper rows directly, the way an import from an older
system would. The API's own validation would reject most of these values. The
emails use real free-mail domains, but nothing is ever sent (password reset is a
mock that writes to the log).
