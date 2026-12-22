# RetailHub database

MySQL 8, managed with Alembic migrations in `backend/alembic/versions/`.
This file grows with each phase.

## Rules every table follows

- **Timestamps are UTC**, stored as `DATETIME(6)`. The site shows them in IST.
- **`created_at` and `updated_at` are set by MySQL**, so they are correct even
  after a raw SQL update. `updated_at` is indexed for incremental extracts.
  Append-only tables (`inventory_logs`) have only `created_at`.
- **Rows are never deleted.** Hide them with `is_active = false`.
- **Money is `DECIMAL(10,2)`** and `Decimal` in Python, never a float. The API
  sends prices as strings (`"1299.00"`).

## Tables so far

| Table | Purpose |
| --- | --- |
| `users` | Accounts. `role` is `customer`, `seller` or `admin`. Sign-ups are always customers. |
| `categories` | Two-level tree through `parent_id` (for example Electronics > Audio). |
| `products` | One row per product. Belongs to a category and a seller. |
| `product_images` | One to three pictures per product. One has `is_primary = true`. |
| `product_variants` | What is actually bought, such as "Blue / 256 GB". Holds the stock. |
| `inventory_logs` | Every stock movement, with the quantity before and after. |
| `addresses` | A user's saved addresses. Never edited in place (see below). |
| `wallets` | Mock prepaid balance, one row per user. Not in the original list; needed for wallet payments. |
| `carts`, `cart_items` | Guest carts (cookie token in `session_id`) and user carts. |
| `coupons`, `coupon_usage` | Discount codes, and one usage row per order that used one. |
| `orders` | One row per order, with the money summary. |
| `order_items` | **Order-line grain**: one row per variant in an order. |
| `order_status_history` | Every status change, including the first. |
| `order_sequences` | Daily counter behind order numbers such as `RH-20261222-0001`. |
| `reviews` | One review per customer per product, linked to the delivered order line that proves the purchase. |
| `review_helpful_votes` | Who found which review helpful; one vote per person per review. Not in the original list. |
| `wishlists` | Saved variants. Removing stamps `removed_at` (and `removed_reason`), so add/remove history stays. |
| `notifications` | In-app messages: order updates and back-in-stock alerts. `reference_type`/`reference_id` say what it is about. |
| `page_views` | One row per page shown in the storefront: session, page type and identifier, referrer, UTM tags (landing page only), device, browser, seconds on the page. |
| `search_logs` | One row per search (not type-ahead suggestions, not page 2): query as typed, filters (JSON), result count, the product opened from the results. |
| `site_settings` | Shop-wide key/value settings, such as `cart_abandon_minutes` (30). |

Additions to the original column lists: `carts.coupon_id`, `addresses.is_active`,
`orders.idempotency_key`, `products.rating_average` / `products.rating_count`,
`wishlists.removed_at` / `removed_reason` / `updated_at`, and `updated_at` on
`notifications`, `page_views` and `search_logs` (the duration and the clicked product
arrive after the row is written).

## Price rule

- A variant's **regular price** is its `price_override`, or else the product's `base_price`.
- A **sale runs** when `sale_price` is set and the time is inside
  `[sale_start, sale_end)`. A missing start or end means no limit on that side.
- During a sale, every variant gets the **same percentage off** as the product
  (`sale_price / base_price`), rounded to the paisa.
- Lists filter and sort on the product-level price. A variant with an override
  may cost more than that "from" price.

The code is in `backend/app/services/pricing.py`.

## Stock rule

Stock changes only through `services.inventory.adjust_stock`. It locks the variant
row (`SELECT ... FOR UPDATE`), updates `stock_quantity` and writes an
`inventory_logs` row in the same transaction. A `CHECK` constraint stops
`stock_quantity` from ever going below zero, even through raw SQL.

So for every variant, `stock_quantity` equals the sum of its
`inventory_logs.quantity_change`. That is a useful data-quality check later.

## Cart rules

- **One active cart per owner, enforced by MySQL.** `carts.active_key` is a generated
  column: 1 when `status = 'active'`, otherwise NULL. Unique indexes on
  `(user_id, active_key)` and `(session_id, active_key)` allow any number of old
  carts but only one active one.
- **Guest carts merge at login.** Quantities are added and capped at the stock
  available. The guest cart becomes `merged`.
- `cart_items.unit_price_snapshot` is the price when the item was added. The cart
  always charges the current price and shows the old one if it changed.
- Cart lines are working state, so removing one deletes the row. Everything else is
  kept (carts become `merged`, `converted` or `abandoned`).
- **Abandoned after 30 minutes.** A background task in the API runs every minute and
  marks a cart `abandoned` (with `abandoned_at`) when it is active, has items, and
  neither the cart nor an item changed for `site_settings.cart_abandon_minutes`.
- **Recovered carts.** When the owner of an abandoned cart comes back within 30 days,
  that cart becomes active again and `abandoned_at` stays set. A `converted` cart
  with `abandoned_at` is a recovered cart.

## Money rules for an order

- `subtotal` = sum of current price × quantity.
- `discount_amount` comes from the coupon. It is spread over the lines that qualify,
  in proportion to their value, and the last line takes the rounding remainder.
- **`order_items.line_total` is exact** and is the figure to use for revenue:
  `SUM(line_total) = subtotal - discount_amount` for every order.
  `discount_per_unit` and `tax_per_unit` are rounded to the paisa, for display.
- Prices include 18% GST. `tax_amount` is the GST contained in the total, not
  added on top.
- `shipping_amount` is ₹49 when the order is under ₹499 after discount, else 0.
- `total_amount = subtotal - discount_amount + shipping_amount`.
- Code: `backend/app/services/quote.py`. The cart page and checkout both use it.

## Checkout

1. **One transaction** locks the coupon, the wallet and the stock rows (always in
   that order, so two checkouts never deadlock), numbers the order, creates it with
   its lines and its first history row, deducts stock through `adjust_stock`,
   records the coupon use and closes the cart.
2. **Then the payment runs**, outside the transaction, so the 2-second UPI wait
   holds no locks. If it fails, the order is cancelled, stock and the coupon use
   are given back (with `inventory_logs` rows of type `restock`), and the items
   return to the cart.

| Method | `status` after checkout | `payment_status` |
| --- | --- | --- |
| `cod` | `confirmed` | `pending` |
| `wallet_mock` | `confirmed` | `paid` |
| `upi`, `card_mock` (approved) | `confirmed` | `paid` |
| `card_mock` (declined) | `cancelled` | `failed` |

Every status change goes through `orders.set_status`, which writes
`order_status_history`. A checkout that is retried with the same
`Idempotency-Key` header returns the same order; the unique
`(user_id, idempotency_key)` index makes that safe even for parallel requests.

The client sends the total it showed the shopper (`expected_total`). If prices or
the coupon changed, checkout stops with 409 and the new total.

`coupons.used_count` counts orders that are not cancelled. Coupon usage rows stay
after a cancellation, so per-user limits ignore cancelled orders.

**Data-quality checks this design guarantees** (useful for the pipeline):

- For every variant, `stock_quantity = SUM(inventory_logs.quantity_change)`.
- For every order, `SUM(order_items.line_total) = subtotal - discount_amount`.
- Every order has at least one `order_status_history` row, and the last row's
  `to_status` equals `orders.status`.

## Order lifecycle

Every change goes through `services/order_flow.change_status`, which locks the order
row, checks the move is allowed, writes `order_status_history` and applies the side
effects in one transaction.

| From | Allowed next (admin) | Side effects |
| --- | --- | --- |
| `pending` | `cancelled` | (payment still running; only a stuck order is cancelled by hand) |
| `confirmed` | `processing`, `cancelled` | |
| `processing` | `shipped`, `cancelled` | `shipped_at` set on shipping |
| `shipped` | `delivered` | `delivered_at` set; a COD order becomes `paid` |
| `delivered` | `refund_requested` | |
| `refund_requested` | `returned`, `delivered` (return rejected, note required) | |
| `returned` | `refunded` | stock comes back as `inventory_logs` type `return` |
| `cancelled`, `refunded` | none | |

**Cancelling** gives stock back (`inventory_logs` type `restock`), releases the coupon
use and refunds a paid order (wallet money goes back to the wallet; UPI and card are
mock refunds). A cancelled COD order that was never paid keeps `payment_status = pending`.
**Refunding** a returned order sets `payment_status = refunded` for the full total.

Customers may cancel while an order is `confirmed` or `processing`, and ask for a
return (`refund_requested`) within 7 days of `delivered_at`.

Cancellation locks rows in the same order as checkout (order, coupon, wallet, stock),
so a checkout and a cancellation never deadlock each other.

## Search

Meilisearch holds a copy of active products for ranking and typo tolerance.
It returns ids only. Prices and stock always come from MySQL. Rebuild it with
`python -m commands.reindex_search`. A rebuild swaps in a new index, so search
keeps working while it runs.

## Reviews, wishlists and notifications

- **Who can review:** only a customer with an order line for the product whose order
  reached them (delivered, or later returned/refunded). The review stores that
  `order_item_id` and `is_verified_purchase = true`. One review per product per
  customer (unique key); it can be edited, never deleted. Moderation hides a review
  with `is_visible = false`.
- **Stored rating:** `products.rating_average` and `rating_count` are recomputed from
  visible reviews in the same transaction as every review change, so product lists
  can sort and filter by rating without a join. Search gets the new rating right
  after the commit; if Meilisearch is down, `commands.reindex_search` repairs it.
- **Wishlists:** like carts, a computed `active_key` (1 while on the list, NULL once
  removed) allows each variant on a list once while keeping removed rows.
  `removed_reason` is `removed` or `moved_to_cart`.
- **Notifications** are written in the same transaction as the change they describe:
  - every order status change (`orders.set_status`) except the first "pending" one;
  - stock going from 0 to more than 0 (`inventory.adjust_stock`) for everyone with
    that variant on their wishlist, skipped if they already have an unread notice
    for that product.

## Admin rules (phase A6)

- **Products** are never deleted: hide one with `is_active = false`, and stop
  selling a variant with `product_variants.is_active = false`. The slug is fixed at
  creation, so links keep working after a rename. A lower price notifies everyone
  with that product on their wishlist (`price_drop`).
- **Stock** changes from the admin go through `adjust_stock` with change type
  `restock` or `adjustment`, `reference_type = manual`, and the admin's id in
  `created_by`. A CSV import treats the `stock` column as the new total and logs the
  difference as an `adjustment`.
- **CSV import** checks every row before writing anything; one bad row means no
  changes. The columns match `seed/products.csv` (one row per variant).
- **Deactivating a customer** sets `users.is_active = false` and revokes all their
  refresh tokens. Their orders, reviews and other rows stay.
- **Coupons** keep their code for life (past orders refer to it). `usage_limit`
  cannot be set below `used_count`.
- **Analytics** is computed from the live tables at request time. IST days are
  `DATE(created_at + INTERVAL 330 MINUTE)`. Revenue = `orders.total_amount` for
  orders not cancelled or refunded. Cart abandonment uses the stored status (see
  Cart rules).
- **Table export** (`GET /api/v1/admin/export/{table}`) streams rows as CSV with UTC
  times ending in `Z`. `date_from`/`date_to` are IST days, both included, applied to
  `created_at` or `updated_at`. `users.password_hash` is never exported, and the
  Alembic and order-number bookkeeping tables are left out.

## Event tracking (phase A7)

- **Sessions.** The browser keeps a session id (`web-…`) in localStorage and starts a
  new one after 30 minutes without activity. Every API call sends it as
  `X-Session-Id`, so the page views and searches of one visit share it. `user_id` is
  set only while signed in, so one session can start anonymous and end signed in.
- **Page views** are posted on every storefront route change
  (`POST /api/v1/events/pageview`). Admin and seller pages are not tracked. Device and
  browser come from the User-Agent. The time on the page is sent when the shopper
  leaves it (`navigator.sendBeacon`); it is accepted once, only with the same session
  id, and capped at 4 hours.
- **Search logs** are written by `GET /api/v1/search` itself. Type-ahead suggestions
  (`suggest=true`) and later result pages are not logged. Opening a result records
  `clicked_product_id` once (`POST /api/v1/events/search-click`).
- **Search analytics:** queries are grouped ignoring case and surrounding spaces.
  Click-through = searches with a result opened ÷ searches that found something.
  Search to purchase = searches whose opened product the same signed-in shopper
  ordered within 24 hours ÷ all searches.
- Data written by the traffic simulator is described in [SIMULATOR.md](SIMULATOR.md).
